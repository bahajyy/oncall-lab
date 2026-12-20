"""Worker process: consumes order.created and serves /healthz and /readyz on port 8080."""

import asyncio
import logging

import aio_pika
import uvicorn
from aio_pika.abc import AbstractIncomingMessage, AbstractRobustConnection
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from oncall_contracts.messages import ORDER_CREATED_QUEUE, OrderCreated
from worker.clients import OrdersClient, PaymentsClient
from worker.config import Settings
from worker.handler import Orders, Payments, handle

log = logging.getLogger("worker")


class Worker:
    def __init__(self, settings: Settings, payments: Payments, orders: Orders):
        self._settings = settings
        self._payments = payments
        self._orders = orders
        self._connection: AbstractRobustConnection | None = None

    @property
    def ready(self) -> bool:
        return self._connection is not None and not self._connection.is_closed

    async def start(self) -> None:
        self._connection = await aio_pika.connect_robust(self._settings.rabbitmq_url)
        channel = await self._connection.channel()
        await channel.set_qos(prefetch_count=self._settings.prefetch)
        queue = await channel.declare_queue(ORDER_CREATED_QUEUE, durable=True)
        await queue.consume(self._on_message)

    async def start_with_retry(self) -> None:
        """Keep trying to connect, so the pod stays up (and not ready) while RabbitMQ starts."""
        while True:
            try:
                await self.start()
                return
            except Exception as e:
                log.warning("rabbitmq not reachable yet: %r", e)
                await self.stop()
                self._connection = None
                await asyncio.sleep(self._settings.retry_delay_s)

    async def stop(self) -> None:
        if self._connection is not None:
            await self._connection.close()

    async def _on_message(self, message: AbstractIncomingMessage) -> None:
        # Ack only after the order has its final status; on any error, wait and put the message back.
        try:
            await handle(OrderCreated.model_validate_json(message.body), self._payments, self._orders)
        except Exception:
            log.exception("handling failed, message requeued")
            # shortcut: fixed delay and endless requeue, no dead-letter queue; add one if poison messages show up.
            await asyncio.sleep(self._settings.retry_delay_s)
            await message.reject(requeue=True)
            return
        await message.ack()


def create_health_app(worker: Worker) -> FastAPI:
    app = FastAPI(title="worker")

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz():
        if not worker.ready:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return {"status": "ok"}

    return app


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings()
    payments, orders = PaymentsClient(settings), OrdersClient(settings)
    worker = Worker(settings, payments, orders)
    connecting = asyncio.create_task(worker.start_with_retry())
    server = uvicorn.Server(uvicorn.Config(create_health_app(worker), host="0.0.0.0", port=8080))
    try:
        await server.serve()
    finally:
        connecting.cancel()
        await worker.stop()
        await payments.aclose()
        await orders.aclose()


if __name__ == "__main__":
    asyncio.run(main())
