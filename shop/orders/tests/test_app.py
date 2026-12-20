import httpx
import pytest
from aio_pika.exceptions import QueueEmpty

from oncall_contracts.messages import OrderCreated
from oncall_contracts.openapi import validate_response
from orders.app import create_app


async def _client(settings):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://orders") as c:
            yield c


@pytest.fixture
async def client(settings):
    async for c in _client(settings):
        yield c


@pytest.fixture
async def client_with_bad_db_url(settings):
    bad = settings.model_copy(update={"database_url": "postgresql+asyncpg://x:y@127.0.0.1:1/none"})
    async for c in _client(bad):
        yield c


@pytest.fixture
async def created_order(client) -> str:
    r = await client.post("/orders", json={"customer_id": "c1", "items": [{"product_id": 1, "quantity": 1}]})
    return r.json()["order_id"]


async def test_create_order_201_matches_contract_and_publishes(client, queue):
    body = {"customer_id": "c1", "items": [{"product_id": 1, "quantity": 2}]}
    r = await client.post("/orders", json=body)
    assert r.status_code == 201
    validate_response("orders", "POST", "/orders", 201, r.json())
    got = await queue.get(timeout=5)
    assert str(OrderCreated.model_validate_json(got.body).order_id) == r.json()["order_id"]


async def test_unknown_product_422_creates_nothing(client, queue, count_orders):
    r = await client.post(
        "/orders", json={"customer_id": "c1", "items": [{"product_id": 999999, "quantity": 1}]}
    )
    assert r.status_code == 422
    assert r.json() == {"detail": "unknown product 999999"}
    assert await count_orders() == 0
    with pytest.raises(QueueEmpty):
        await queue.get(timeout=1)


async def test_duplicate_product_lines_are_merged(client):
    items = [{"product_id": 1, "quantity": 1}, {"product_id": 1, "quantity": 2}]
    single = await client.post(
        "/orders", json={"customer_id": "c1", "items": [{"product_id": 1, "quantity": 1}]}
    )
    r = await client.post("/orders", json={"customer_id": "c1", "items": items})
    assert r.status_code == 201
    assert r.json()["total_cents"] == single.json()["total_cents"] * 3


async def test_patch_same_status_twice_returns_200(client, created_order):
    for _ in range(2):
        r = await client.patch(f"/orders/{created_order}", json={"status": "paid"})
        assert r.status_code == 200
        validate_response("orders", "PATCH", f"/orders/{created_order}", 200, r.json())


async def test_patch_paid_to_failed_409(client, created_order):
    await client.patch(f"/orders/{created_order}", json={"status": "paid"})
    r = await client.patch(f"/orders/{created_order}", json={"status": "failed"})
    assert r.status_code == 409


async def test_readyz_503_when_postgres_down(client_with_bad_db_url):
    r = await client_with_bad_db_url.get("/readyz")
    assert r.status_code == 503 and r.json() == {"status": "unavailable"}
