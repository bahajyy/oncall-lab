from aio_pika import DeliveryMode, Message
from aio_pika.abc import AbstractChannel, AbstractQueue

from oncall_contracts.messages import ORDER_CREATED_QUEUE, OrderCreated


async def declare_queue(channel: AbstractChannel) -> AbstractQueue:
    return await channel.declare_queue(ORDER_CREATED_QUEUE, durable=True)


class Publisher:
    def __init__(self, channel: AbstractChannel):
        self._channel = channel

    async def publish(self, msg: OrderCreated) -> None:
        body = msg.model_dump_json().encode()
        message = Message(body, delivery_mode=DeliveryMode.PERSISTENT, content_type="application/json")
        await self._channel.default_exchange.publish(message, routing_key=ORDER_CREATED_QUEUE)
