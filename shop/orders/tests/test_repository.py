import pytest

from orders.repository import InvalidTransition, create_order, set_status


async def test_create_order_totals_lines(session, products):
    o = await create_order(session, "c1", [(products[0], 2), (products[1], 1)])
    assert o.status == "pending"
    assert o.total_cents == products[0].price_cents * 2 + products[1].price_cents


async def test_pending_to_paid_sets_paid_at(session, order):
    o = await set_status(session, order.id, "paid")
    assert o.status == "paid" and o.paid_at is not None


async def test_same_status_twice_is_noop(session, order):
    first = await set_status(session, order.id, "paid")
    first_paid_at = first.paid_at
    second = await set_status(session, order.id, "paid")
    assert second.paid_at == first_paid_at


async def test_paid_to_failed_is_invalid(session, order):
    await set_status(session, order.id, "paid")
    with pytest.raises(InvalidTransition):
        await set_status(session, order.id, "failed")
