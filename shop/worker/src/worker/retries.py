"""What happens to a message that could not be handled: retry it later, or set it aside.

    order.created  --fails-->  order.created.retry.<delay>ms  --delay passes-->  order.created
                   --out of retries, or unreadable-->  order.created.dead

A retry queue has no consumer. RabbitMQ holds each message for the queue's delay, then moves it back.
So a waiting message takes no place in the worker, and the delays grow to give a sick service time.
"""

import logging

from aio_pika import DeliveryMode, Message
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage
from pydantic import ValidationError

from oncall_contracts.messages import ORDER_CREATED_QUEUE

log = logging.getLogger("worker")

DEAD_LETTER_QUEUE = f"{ORDER_CREATED_QUEUE}.dead"
ATTEMPT_HEADER = "x-attempt"
ERROR_HEADER = "x-error"


class RetryPolicy:
    def __init__(self, channel: AbstractChannel, delays_ms: tuple[int, ...]):
        self._channel = channel
        self._delays_ms = delays_ms

    async def declare_queues(self) -> None:
        await self._channel.declare_queue(DEAD_LETTER_QUEUE, durable=True)
        for delay_ms in self._delays_ms:
            await self._channel.declare_queue(
                self._retry_queue(delay_ms),
                durable=True,
                arguments={
                    "x-message-ttl": delay_ms,
                    "x-dead-letter-exchange": "",
                    "x-dead-letter-routing-key": ORDER_CREATED_QUEUE,
                },
            )

    async def move(self, message: AbstractIncomingMessage, error: Exception) -> None:
        """Copy the message to a retry queue or the dead-letter queue, then ack the original.

        In this order a crash in between duplicates the message instead of losing it.
        """
        failures = int(message.headers.get(ATTEMPT_HEADER, 0)) + 1
        # An unreadable message stays unreadable, so retrying it is pointless.
        retry = failures <= len(self._delays_ms) and not isinstance(error, ValidationError)
        target = self._retry_queue(self._delays_ms[failures - 1]) if retry else DEAD_LETTER_QUEUE
        copy = Message(
            message.body,
            delivery_mode=DeliveryMode.PERSISTENT,
            content_type=message.content_type,
            headers={ATTEMPT_HEADER: failures, ERROR_HEADER: repr(error)[:500]},
        )
        await self._channel.default_exchange.publish(copy, routing_key=target)
        await message.ack()
        log.log(logging.WARNING if retry else logging.ERROR, "message moved to %s: %r", target, error)

    @staticmethod
    def _retry_queue(delay_ms: int) -> str:
        return f"{ORDER_CREATED_QUEUE}.retry.{delay_ms}ms"
