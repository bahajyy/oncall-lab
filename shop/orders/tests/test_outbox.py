import asyncio

import pytest
from aio_pika.exceptions import QueueEmpty
from sqlalchemy import func, select

from oncall_contracts.messages import OrderCreated
from orders.models import OutboxMessage
from orders.outbox import OutboxRelay
from orders.repository import create_order


class BrokenPublisher:
    async def publish(self, msg: OrderCreated) -> None:
        raise ConnectionError("queue down")


class HangingPublisher:
    async def publish(self, msg: OrderCreated) -> None:
        await asyncio.Event().wait()


class RecordingPublisher:
    """Slow on purpose, so two relays overlap."""

    def __init__(self):
        self.sent = []

    async def publish(self, msg: OrderCreated) -> None:
        await asyncio.sleep(0.05)
        self.sent.append(msg.order_id)


@pytest.fixture
def waiting(session_factory):
    async def count() -> int:
        async with session_factory() as s:
            return (await s.execute(select(func.count()).select_from(OutboxMessage))).scalar_one()

    return count


async def test_order_and_its_message_are_saved_together(order, waiting):
    assert await waiting() == 1


async def test_failed_order_leaves_no_message(session, products, waiting, count_orders):
    ghost = products[0].model_copy(update={"id": 999999})  # breaks the foreign key of order_items
    with pytest.raises(Exception, match="foreign key"):
        await create_order(session, "c1", [(ghost, 1)])
    await session.rollback()
    assert await count_orders() == 0
    assert await waiting() == 0


async def test_relay_publishes_the_message_and_removes_it(order, session_factory, publisher, queue, waiting):
    assert await OutboxRelay(session_factory, publisher).drain_once() == 1
    got = await queue.get(timeout=5)
    sent = OrderCreated.model_validate_json(got.body)
    assert (sent.order_id, sent.total_cents) == (order.id, order.total_cents)
    assert await waiting() == 0


async def test_failed_publish_keeps_the_message(order, session_factory, queue, waiting):
    with pytest.raises(ConnectionError):
        await OutboxRelay(session_factory, BrokenPublisher()).drain_once()
    assert await waiting() == 1
    with pytest.raises(QueueEmpty):
        await queue.get(timeout=1)


async def test_hanging_publish_times_out_and_keeps_the_message(order, session_factory, waiting):
    with pytest.raises(TimeoutError):
        await OutboxRelay(session_factory, HangingPublisher(), publish_timeout_s=0.1).drain_once()
    assert await waiting() == 1


async def test_two_relays_do_not_send_the_same_message(order, session_factory, waiting):
    publisher = RecordingPublisher()
    counts = await asyncio.gather(*(OutboxRelay(session_factory, publisher).drain_once() for _ in range(2)))
    assert sorted(counts) == [0, 1]
    assert publisher.sent == [order.id]


async def test_running_relay_recovers_after_a_failure(order, session_factory, waiting):
    class FlakyPublisher(RecordingPublisher):
        failures = 1

        async def publish(self, msg: OrderCreated) -> None:
            if self.failures:
                self.failures -= 1
                raise ConnectionError("queue down")
            await super().publish(msg)

    publisher = FlakyPublisher()
    running = asyncio.create_task(OutboxRelay(session_factory, publisher, poll_s=0.05).run())
    async with asyncio.timeout(5):
        while await waiting():
            await asyncio.sleep(0.02)
    running.cancel()
    assert publisher.sent == [order.id]
