import logging
from typing import Literal, Protocol
from uuid import UUID

from oncall_contracts.messages import OrderCreated
from worker.clients import PaymentsUnavailable

log = logging.getLogger("worker")


class Payments(Protocol):
    async def charge(self, order_id: UUID, amount_cents: int) -> str: ...


class Orders(Protocol):
    async def set_status(self, order_id: UUID, status: str) -> None: ...


async def handle(msg: OrderCreated, payments: Payments, orders: Orders) -> Literal["paid", "failed"]:
    """Charge the order and record the result. Errors from orders propagate, so the message is retried."""
    try:
        approved = await payments.charge(msg.order_id, msg.total_cents) == "approved"
    except PaymentsUnavailable as e:
        log.warning("order %s payment unavailable: %s", msg.order_id, e)
        approved = False
    status = "paid" if approved else "failed"
    await orders.set_status(msg.order_id, status)
    log.info("order %s %s", msg.order_id, status)  # the customer notification
    return status
