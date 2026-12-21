"""Send dead-lettered messages back to the main queue, once their cause is fixed.

Usage: python -m worker.redrive (uses WORKER_RABBITMQ_URL)
"""

import asyncio

import aio_pika

from oncall_contracts.messages import ORDER_CREATED_QUEUE
from worker.config import Settings
from worker.retries import DEAD_LETTER_QUEUE


async def redrive(rabbitmq_url: str) -> int:
    connection = await aio_pika.connect(rabbitmq_url)
    async with connection:
        channel = await connection.channel(on_return_raises=True)
        dead = await channel.declare_queue(DEAD_LETTER_QUEUE, durable=True)
        # Only what is there now: a message that fails again must not loop through here.
        count = dead.declaration_result.message_count
        moved = 0
        for _ in range(count):
            message = await dead.get(fail=False)
            if message is None:
                break
            # No attempt header, so the message gets all its retries again.
            copy = aio_pika.Message(
                message.body,
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                content_type=message.content_type,
            )
            await channel.default_exchange.publish(copy, routing_key=ORDER_CREATED_QUEUE)
            await message.ack()
            moved += 1
        return moved


if __name__ == "__main__":
    print(f"redriven: {asyncio.run(redrive(Settings().rabbitmq_url))}")
