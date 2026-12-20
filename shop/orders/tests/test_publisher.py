from uuid import uuid4

from aio_pika import DeliveryMode

from oncall_contracts.messages import OrderCreated


async def test_published_message_is_order_created(publisher, queue):
    msg = OrderCreated(order_id=uuid4(), total_cents=100, currency="EUR")
    await publisher.publish(msg)
    got = await queue.get(timeout=5)
    assert OrderCreated.model_validate_json(got.body) == msg
    assert got.delivery_mode == DeliveryMode.PERSISTENT
