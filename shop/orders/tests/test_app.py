import asyncio

import httpx
import pytest
from aio_pika.exceptions import QueueEmpty

from oncall_contracts.messages import OrderCreated
from oncall_contracts.openapi import validate_response
from orders.app import create_app


async def _wait_ready(c: httpx.AsyncClient) -> None:
    async with asyncio.timeout(10):
        while (await c.get("/readyz")).status_code != 200:
            await asyncio.sleep(0.05)


async def _client(settings, wait_ready: bool = True):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://orders") as c:
            if wait_ready:
                await _wait_ready(c)
            yield c


@pytest.fixture
async def client(settings):
    async for c in _client(settings):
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
    async with asyncio.timeout(0.9):  # sooner than the next poll: creating an order wakes the relay
        while (got := await queue.get(fail=False)) is None:
            await asyncio.sleep(0.02)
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


async def test_accepts_orders_while_rabbitmq_is_down(settings, count_orders):
    bad = settings.model_copy(
        update={"rabbitmq_url": "amqp://guest:guest@127.0.0.1:1/", "startup_retry_s": 0.05}
    )
    async for c in _client(bad):
        body = {"customer_id": "c1", "items": [{"product_id": 1, "quantity": 1}]}
        assert (await c.post("/orders", json=body)).status_code == 201
    assert await count_orders() == 1


async def test_unready_until_the_schema_is_migrated(settings):
    # The "postgres" database exists in the same server and has none of our tables.
    unmigrated = settings.model_copy(
        update={
            "database_url": settings.database_url.rsplit("/", 1)[0] + "/postgres",
            "startup_retry_s": 0.05,
        }
    )
    async for c in _client(unmigrated, wait_ready=False):
        await asyncio.sleep(0.3)
        r = await c.get("/readyz")
        assert r.status_code == 503 and r.json() == {"status": "unavailable"}
        assert (await c.get("/healthz")).status_code == 200


async def test_readyz_stays_ready_when_db_pool_is_exhausted(settings):
    # Failures 1, 2 and 7 fill the pool; readiness must not pull orders out of the Service for that.
    small = settings.model_copy(update={"pool_size": 1, "max_overflow": 0, "pool_timeout_s": 5})
    app = create_app(small)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://orders") as c:
            await _wait_ready(c)
            async with app.state.engine.connect():
                async with asyncio.timeout(1):
                    r = await c.get("/readyz")
            assert r.status_code == 200
