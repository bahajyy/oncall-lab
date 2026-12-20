import json
from uuid import UUID

import httpx
import pytest

from oncall_contracts.openapi import validate_request, validate_response
from worker.clients import OrdersClient, PaymentsClient, PaymentsUnavailable
from worker.config import Settings

ORDER = UUID(int=1)
ORDER_BODY = {
    "order_id": str(ORDER),
    "customer_id": "c1",
    "status": "paid",
    "total_cents": 500,
    "created_at": "2026-01-01T00:00:00Z",
    "paid_at": "2026-01-01T00:00:01Z",
}


@pytest.fixture
def settings() -> Settings:
    return Settings(rabbitmq_url="amqp://unused")


async def test_charge_request_matches_payments_contract(respx_mock, settings):
    canned = {"status": "approved", "provider_ref": "ch_1"}
    validate_response("payments", "POST", "/charges", 200, canned)
    route = respx_mock.post("http://payments:8080/charges").respond(200, json=canned)
    assert await PaymentsClient(settings).charge(ORDER, 500) == "approved"
    validate_request("payments", "POST", "/charges", json.loads(route.calls[0].request.content))


async def test_payments_502_raises(respx_mock, settings):
    respx_mock.post("http://payments:8080/charges").respond(502, json={"error": "provider_unavailable"})
    with pytest.raises(PaymentsUnavailable):
        await PaymentsClient(settings).charge(ORDER, 500)


async def test_payments_timeout_raises(respx_mock, settings):
    respx_mock.post("http://payments:8080/charges").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(PaymentsUnavailable):
        await PaymentsClient(settings).charge(ORDER, 500)


async def test_set_status_request_matches_orders_contract(respx_mock, settings):
    validate_response("orders", "PATCH", f"/orders/{ORDER}", 200, ORDER_BODY)
    route = respx_mock.patch(f"http://orders:8080/orders/{ORDER}").respond(200, json=ORDER_BODY)
    await OrdersClient(settings).set_status(ORDER, "paid")
    validate_request("orders", "PATCH", f"/orders/{ORDER}", json.loads(route.calls[0].request.content))


async def test_set_status_409_is_treated_as_done(respx_mock, settings):
    respx_mock.patch(f"http://orders:8080/orders/{ORDER}").respond(409, json={"detail": "paid -> failed"})
    await OrdersClient(settings).set_status(ORDER, "failed")


async def test_set_status_500_raises(respx_mock, settings):
    respx_mock.patch(f"http://orders:8080/orders/{ORDER}").respond(500)
    with pytest.raises(httpx.HTTPStatusError):
        await OrdersClient(settings).set_status(ORDER, "paid")
