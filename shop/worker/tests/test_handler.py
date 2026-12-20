from uuid import uuid4

from oncall_contracts.messages import OrderCreated
from worker.handler import handle

from .fakes import FakeOrders, FakePayments


def _msg() -> OrderCreated:
    return OrderCreated(order_id=uuid4(), total_cents=500, currency="EUR")


async def test_approved_sets_paid():
    msg, orders = _msg(), FakeOrders()
    assert await handle(msg, FakePayments("approved"), orders) == "paid"
    assert orders.calls == [(msg.order_id, "paid")]


async def test_declined_sets_failed():
    msg, orders = _msg(), FakeOrders()
    assert await handle(msg, FakePayments("declined"), orders) == "failed"
    assert orders.calls == [(msg.order_id, "failed")]


async def test_payments_unavailable_sets_failed():
    msg, orders = _msg(), FakeOrders()
    assert await handle(msg, FakePayments(unavailable=True), orders) == "failed"
    assert orders.calls == [(msg.order_id, "failed")]
