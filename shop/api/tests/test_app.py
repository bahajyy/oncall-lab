import json
from uuid import UUID

import httpx
import pytest

from api.app import create_app
from api.config import Settings
from oncall_contracts.openapi import validate_request, validate_response

ORDER = {
    "order_id": str(UUID(int=1)),
    "customer_id": "c1",
    "status": "pending",
    "total_cents": 200,
    "created_at": "2026-01-01T00:00:00Z",
    "paid_at": None,
}
CHECKOUT = {"customer_id": "c1", "items": [{"product_id": 1, "quantity": 2}]}


@pytest.fixture
async def client():
    app = create_app(Settings())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://api") as c:
            yield c


async def test_checkout_forwards_and_matches_both_contracts(client, respx_mock):
    route = respx_mock.post("http://orders:8080/orders").respond(201, json=ORDER)
    r = await client.post("/checkout", json=CHECKOUT)
    assert r.status_code == 201
    validate_response("api", "POST", "/checkout", 201, r.json())
    validate_request("orders", "POST", "/orders", json.loads(route.calls[0].request.content))


async def test_quantity_zero_is_422_and_orders_not_called(client, respx_mock):
    route = respx_mock.post("http://orders:8080/orders").respond(201, json=ORDER)
    r = await client.post(
        "/checkout", json={"customer_id": "c1", "items": [{"product_id": 1, "quantity": 0}]}
    )
    assert r.status_code == 422
    assert not route.called


async def test_unknown_product_422_from_orders_passes_through(client, respx_mock):
    respx_mock.post("http://orders:8080/orders").respond(422, json={"detail": "unknown product 999"})
    r = await client.post("/checkout", json=CHECKOUT)
    assert r.status_code == 422 and r.json() == {"detail": "unknown product 999"}


async def test_orders_timeout_is_503(client, respx_mock):
    respx_mock.post("http://orders:8080/orders").mock(side_effect=httpx.ReadTimeout("slow"))
    r = await client.post("/checkout", json=CHECKOUT)
    assert r.status_code == 503 and r.json() == {"detail": "orders unavailable"}


async def test_orders_500_is_503(client, respx_mock):
    respx_mock.get("http://orders:8080/products").respond(500)
    r = await client.get("/products")
    assert r.status_code == 503


async def test_unknown_order_404_passes_through(client, respx_mock):
    respx_mock.get(f"http://orders:8080/orders/{UUID(int=9)}").respond(404, json={"detail": "no such order"})
    r = await client.get(f"/orders/{UUID(int=9)}")
    assert r.status_code == 404


async def test_products_forwarded_and_match_contract(client, respx_mock):
    respx_mock.get("http://orders:8080/products").respond(
        200, json=[{"id": 1, "name": "P", "price_cents": 107}]
    )
    r = await client.get("/products")
    assert r.status_code == 200
    validate_response("api", "GET", "/products", 200, r.json())


async def test_readyz_does_not_depend_on_orders(client, respx_mock):
    route = respx_mock.get("http://orders:8080/readyz").respond(503, json={"status": "unavailable"})
    r = await client.get("/readyz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert not route.called
