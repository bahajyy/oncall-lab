import asyncio
from uuid import uuid4

import aio_pika
import httpx
import pytest
from testcontainers.community.rabbitmq import RabbitMqContainer

from oncall_contracts.messages import ORDER_CREATED_QUEUE, OrderCreated
from worker.config import Settings
from worker.main import Worker, create_health_app

from .fakes import FakeOrders, FakePayments


@pytest.fixture(scope="session")
def rabbit_url():
    with RabbitMqContainer("rabbitmq:4.1-alpine") as mq:
        p = mq.get_connection_params()
        yield f"amqp://guest:guest@{p.host}:{p.port}/"


@pytest.fixture
def settings(rabbit_url) -> Settings:
    return Settings(rabbitmq_url=rabbit_url, retry_delay_s=0.1)


async def _publish(url: str, msg: OrderCreated) -> None:
    conn = await aio_pika.connect(url)
    async with conn:
        ch = await conn.channel()
        await ch.declare_queue(ORDER_CREATED_QUEUE, durable=True)
        await ch.default_exchange.publish(
            aio_pika.Message(msg.model_dump_json().encode()), ORDER_CREATED_QUEUE
        )


async def _ready_count(url: str) -> int:
    conn = await aio_pika.connect(url)
    async with conn:
        ch = await conn.channel()
        q = await ch.declare_queue(ORDER_CREATED_QUEUE, durable=True)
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


async def test_readyz_503_without_rabbit(settings):
    worker = Worker(settings, FakePayments(), FakeOrders())
    app = create_health_app(worker)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://worker") as c:
        r = await c.get("/readyz")
    assert r.status_code == 503 and r.json() == {"status": "unavailable"}


async def test_start_retries_until_rabbit_answers():
    worker = Worker(
        Settings(rabbitmq_url="amqp://guest:guest@127.0.0.1:1/", retry_delay_s=0.05),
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
