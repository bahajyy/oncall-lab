import asyncio
from uuid import uuid4

import aio_pika
import httpx
import pytest
from testcontainers.community.rabbitmq import RabbitMqContainer

from oncall_contracts.messages import ORDER_CREATED_QUEUE, OrderCreated
from worker.config import Settings
from worker.main import Worker, create_health_app
from worker.redrive import redrive
from worker.retries import DEAD_LETTER_QUEUE, RetryPolicy

from .fakes import FakeOrders, FakePayments


@pytest.fixture(scope="session")
def rabbit_url():
    with RabbitMqContainer("rabbitmq:4.1-alpine") as mq:
        p = mq.get_connection_params()
        yield f"amqp://guest:guest@{p.host}:{p.port}/"


@pytest.fixture
async def settings(rabbit_url) -> Settings:
    conn = await aio_pika.connect(rabbit_url)
    async with conn:
        ch = await conn.channel()
        for name in (ORDER_CREATED_QUEUE, DEAD_LETTER_QUEUE):
            await (await ch.declare_queue(name, durable=True)).purge()
    return Settings(rabbitmq_url=rabbit_url, connect_retry_s=0.1, retry_delays_ms=(50, 100))


async def _publish_raw(url: str, body: bytes) -> None:
    conn = await aio_pika.connect(url)
    async with conn:
        ch = await conn.channel()
        await ch.declare_queue(ORDER_CREATED_QUEUE, durable=True)
        await ch.default_exchange.publish(aio_pika.Message(body), ORDER_CREATED_QUEUE)


async def _publish(url: str, msg: OrderCreated) -> None:
    await _publish_raw(url, msg.model_dump_json().encode())


async def _take_dead_letter(url: str, timeout_s: float = 10):
    conn = await aio_pika.connect(url)
    async with conn, asyncio.timeout(timeout_s):
        ch = await conn.channel()
        q = await ch.declare_queue(DEAD_LETTER_QUEUE, durable=True)
        while (message := await q.get(fail=False, no_ack=True)) is None:
            await asyncio.sleep(0.05)
        return message


async def _ready_count(url: str, queue: str = ORDER_CREATED_QUEUE) -> int:
    conn = await aio_pika.connect(url)
    async with conn:
        ch = await conn.channel()
        q = await ch.declare_queue(queue, durable=True)
        return q.declaration_result.message_count


async def _wait_for(cond, timeout_s: float = 10) -> None:
    async with asyncio.timeout(timeout_s):
        while not cond():
            await asyncio.sleep(0.05)


async def test_message_is_acked_after_handling(settings):
    payments, orders = FakePayments(), FakeOrders()
    worker = Worker(settings, payments, orders)
    await worker.start()
    msg = OrderCreated(order_id=uuid4(), total_cents=500, currency="EUR")
    await _publish(settings.rabbitmq_url, msg)
    await _wait_for(lambda: len(orders.calls) == 1)
    await worker.stop()
    assert orders.calls == [(msg.order_id, "paid")]
    assert await _ready_count(settings.rabbitmq_url) == 0


async def test_orders_failure_redelivers_then_succeeds(settings):
    payments, orders = FakePayments(), FakeOrders(failures_before_success=1)
    worker = Worker(settings, payments, orders)
    await worker.start()
    msg = OrderCreated(order_id=uuid4(), total_cents=500, currency="EUR")
    await _publish(settings.rabbitmq_url, msg)
    await _wait_for(lambda: len(orders.calls) == 1)
    await worker.stop()
    assert orders.attempts == 2
    assert orders.calls == [(msg.order_id, "paid")]
    assert await _ready_count(settings.rabbitmq_url) == 0


async def test_message_that_keeps_failing_is_dead_lettered(settings):
    orders = FakeOrders(failures_before_success=99)
    worker = Worker(settings, FakePayments(), orders)
    await worker.start()
    msg = OrderCreated(order_id=uuid4(), total_cents=500, currency="EUR")
    await _publish(settings.rabbitmq_url, msg)
    dead = await _take_dead_letter(settings.rabbitmq_url)
    await worker.stop()
    assert OrderCreated.model_validate_json(dead.body) == msg
    assert "orders unavailable" in dead.headers["x-error"]
    assert orders.attempts == 3  # the first try and one per retry delay
    assert await _ready_count(settings.rabbitmq_url) == 0


async def test_unreadable_message_is_dead_lettered_without_retries(settings):
    payments, orders = FakePayments(), FakeOrders()
    worker = Worker(settings.model_copy(update={"retry_delays_ms": (60_000,)}), payments, orders)
    await worker.start()
    await _publish_raw(settings.rabbitmq_url, b"not json")
    dead = await _take_dead_letter(settings.rabbitmq_url, timeout_s=5)
    good = OrderCreated(order_id=uuid4(), total_cents=500, currency="EUR")
    await _publish(settings.rabbitmq_url, good)
    await _wait_for(lambda: orders.calls == [(good.order_id, "paid")])
    await worker.stop()
    assert dead.body == b"not json"
    assert payments.calls == [(good.order_id, 500)]


async def test_message_that_cannot_be_moved_goes_back_to_the_queue(settings, monkeypatch):
    real_move, calls = RetryPolicy.move, []

    async def flaky_move(self, message, error):
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("retry queue gone")
        await real_move(self, message, error)

    monkeypatch.setattr(RetryPolicy, "move", flaky_move)
    orders = FakeOrders(failures_before_success=2)
    worker = Worker(settings, FakePayments(), orders)
    await worker.start()
    msg = OrderCreated(order_id=uuid4(), total_cents=500, currency="EUR")
    await _publish(settings.rabbitmq_url, msg)
    await _wait_for(lambda: orders.calls == [(msg.order_id, "paid")])
    await worker.stop()


async def test_message_waiting_for_a_retry_does_not_block_others(settings):
    # One message at a time: a worker that waits in place would never reach the second one.
    orders = FakeOrders(failures_before_success=1)
    one_at_a_time = settings.model_copy(update={"prefetch": 1, "retry_delays_ms": (1_000,)})
    worker = Worker(one_at_a_time, FakePayments(), orders)
    await worker.start()
    first, second = (OrderCreated(order_id=uuid4(), total_cents=500, currency="EUR") for _ in range(2))
    await _publish(settings.rabbitmq_url, first)
    await _publish(settings.rabbitmq_url, second)
    await _wait_for(lambda: len(orders.calls) == 2)
    await worker.stop()
    assert [order_id for order_id, _ in orders.calls] == [second.order_id, first.order_id]


async def test_redrive_sends_dead_letters_back_for_a_fresh_start(settings):
    broken = Worker(settings, FakePayments(), FakeOrders(failures_before_success=99))
    await broken.start()
    msg = OrderCreated(order_id=uuid4(), total_cents=500, currency="EUR")
    await _publish(settings.rabbitmq_url, msg)
    async with asyncio.timeout(10):
        while await _ready_count(settings.rabbitmq_url, DEAD_LETTER_QUEUE) == 0:
            await asyncio.sleep(0.05)
    await broken.stop()

    assert await redrive(settings.rabbitmq_url) == 1
    assert await _ready_count(settings.rabbitmq_url, DEAD_LETTER_QUEUE) == 0
    orders = FakeOrders(failures_before_success=2)  # needs both retries again
    fixed = Worker(settings, FakePayments(), orders)
    await fixed.start()
    await _wait_for(lambda: orders.calls == [(msg.order_id, "paid")])
    await fixed.stop()


async def test_readyz_503_without_rabbit(settings):
    worker = Worker(settings, FakePayments(), FakeOrders())
    app = create_health_app(worker)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://worker") as c:
        r = await c.get("/readyz")
    assert r.status_code == 503 and r.json() == {"status": "unavailable"}


async def test_start_retries_until_rabbit_answers():
    worker = Worker(
        Settings(rabbitmq_url="amqp://guest:guest@127.0.0.1:1/", connect_retry_s=0.05),
        FakePayments(),
        FakeOrders(),
    )
    task = asyncio.create_task(worker.start_with_retry())
    await asyncio.sleep(0.3)
    assert not task.done() and not worker.ready
    task.cancel()


async def test_start_with_retry_survives_unexpected_errors(settings, monkeypatch):
    worker = Worker(settings, FakePayments(), FakeOrders())
    real_start, calls = worker.start, []

    async def flaky_start():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("channel setup failed")
        await real_start()

    monkeypatch.setattr(worker, "start", flaky_start)
    async with asyncio.timeout(10):
        await worker.start_with_retry()
    assert worker.ready and len(calls) == 2
    await worker.stop()
