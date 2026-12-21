"""Transactional outbox: moves saved messages from Postgres to the queue.

An order and its message are committed together, so a crash can delay a message but never lose it.
A message can be sent twice (a crash after sending, before the delete), so consumers must be idempotent.
"""

import asyncio
import logging
from typing import Protocol

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from oncall_contracts.messages import OrderCreated
from orders.models import OutboxMessage

log = logging.getLogger("orders")


class MessagePublisher(Protocol):
    async def publish(self, msg: OrderCreated) -> None: ...


class OutboxRelay:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        publisher: MessagePublisher,
        poll_s: float = 1.0,
        batch_size: int = 50,
        publish_timeout_s: float = 5.0,
    ):
        self._sessions = sessions
        self._publisher = publisher
        self._poll_s = poll_s
        self._batch_size = batch_size
        self._publish_timeout_s = publish_timeout_s
        self._new_message = asyncio.Event()

    def wake(self) -> None:
        """Send now instead of at the next poll. Only a speed-up: polling alone finds every message."""
        self._new_message.set()

    async def drain_once(self) -> int:
        """Send one batch and return its size. On any error the whole batch stays in the outbox."""
        async with self._sessions() as s, s.begin():
            # SKIP LOCKED: during a rollout two pods run a relay, and each takes different rows.
            batch = (
                await s.execute(
                    select(OutboxMessage)
                    .order_by(OutboxMessage.id)
                    .limit(self._batch_size)
                    .with_for_update(skip_locked=True)
                )
            ).scalars()
            sent = []
            # The timeout bounds how long a stuck queue can hold this transaction and its connection.
            async with asyncio.timeout(self._publish_timeout_s):
                for row in batch:
                    await self._publisher.publish(OrderCreated.model_validate(row.payload))
                    sent.append(row.id)
            if sent:
                await s.execute(delete(OutboxMessage).where(OutboxMessage.id.in_(sent)))
        return len(sent)

    async def run(self) -> None:
        while True:
            self._new_message.clear()
            try:
                if await self.drain_once() == self._batch_size:
                    continue  # more may be waiting
            except Exception as e:
                log.warning("outbox not sent, will retry: %r", e)
                await asyncio.sleep(self._poll_s)
                continue
            try:
                async with asyncio.timeout(self._poll_s):
                    await self._new_message.wait()
            except TimeoutError:
                pass
