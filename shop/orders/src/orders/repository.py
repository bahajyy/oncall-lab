from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from oncall_contracts.messages import OrderCreated
from orders.models import Order, OrderItem, OutboxMessage, ProductRow
from orders.schemas import Product


class OrderNotFound(Exception):
    pass


class InvalidTransition(Exception):
    pass


async def list_products(session: AsyncSession) -> list[Product]:
    rows = (await session.execute(select(ProductRow).order_by(ProductRow.id))).scalars()
    return [Product(id=r.id, name=r.name, price_cents=r.price_cents) for r in rows]


async def get_product(session: AsyncSession, product_id: int) -> Product | None:
    r = await session.get(ProductRow, product_id)
    return None if r is None else Product(id=r.id, name=r.name, price_cents=r.price_cents)


async def create_order(session: AsyncSession, customer_id: str, lines: list[tuple[Product, int]]) -> Order:
    """Save a pending order, its items and its order.created message in one transaction.

    Lines must name distinct products.
    """
    order = Order(
        customer_id=customer_id, status="pending", total_cents=sum(p.price_cents * q for p, q in lines)
    )
    session.add(order)
    await session.flush()
    session.add_all(
        OrderItem(order_id=order.id, product_id=p.id, quantity=q, unit_price_cents=p.price_cents)
        for p, q in lines
    )
    message = OrderCreated(order_id=order.id, total_cents=order.total_cents, currency="EUR")
    session.add(OutboxMessage(payload=message.model_dump(mode="json")))
    await session.commit()
    await session.refresh(order)
    return order


async def get_order(session: AsyncSession, order_id: UUID) -> Order | None:
    return await session.get(Order, order_id)


async def set_status(session: AsyncSession, order_id: UUID, status: Literal["paid", "failed"]) -> Order:
    """Move a pending order to a final status. Repeating the same final status changes nothing."""
    order = (
        await session.execute(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    current = None if order is None else order.status
    if current is None or current == status or current != "pending":
        # Nothing to change. Commit (not rollback) ends the transaction without expiring loaded attributes.
        await session.commit()
        if current is None:
            raise OrderNotFound(order_id)
        if current != status:
            raise InvalidTransition(f"{current} -> {status}")
        return order
    now = datetime.now(UTC)
    order.status = status
    order.updated_at = now
    if status == "paid":
        order.paid_at = now
    await session.commit()
    return order
