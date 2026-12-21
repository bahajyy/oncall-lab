import asyncio
import logging
from collections import Counter
from contextlib import asynccontextmanager
from uuid import UUID

import aio_pika
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import select

from orders import repository
from orders.cache import ProductCache
from orders.config import Settings
from orders.db import make_engine, make_session_factory
from orders.models import Order, OutboxMessage
from orders.outbox import OutboxRelay
from orders.publisher import Publisher, declare_queue
from orders.schemas import NewOrder, OrderOut, Product, StatusChange

log = logging.getLogger("orders")


def _out(o: Order) -> OrderOut:
    return OrderOut(
        order_id=o.id,
        customer_id=o.customer_id,
        status=o.status,
        total_cents=o.total_cents,
        created_at=o.created_at,
        paid_at=o.paid_at,
    )


def create_app(settings: Settings) -> FastAPI:
    async def wait_for_schema(app: FastAPI) -> None:
        """Keep trying until the newest table exists: a new pod can start before the migration Job ends."""
        while True:
            try:
                async with app.state.sessions() as s:
                    await s.execute(select(OutboxMessage.id).limit(1))
                return
            except Exception as e:
                log.warning("database not ready yet: %r", e)
                await asyncio.sleep(settings.startup_retry_s)

    async def connect_rabbit(app: FastAPI) -> Publisher:
        """Keep trying until RabbitMQ answers. Orders are accepted meanwhile and wait in the outbox."""
        while True:
            try:
                app.state.connection = await aio_pika.connect_robust(settings.rabbitmq_url)
                # on_return_raises: a message no queue accepted must fail, so it stays in the outbox.
                channel = await app.state.connection.channel(on_return_raises=True)
                await declare_queue(channel)
                return Publisher(channel)
            except Exception as e:
                log.warning("rabbitmq not reachable yet: %r", e)
                if app.state.connection is not None:
                    await app.state.connection.close()
                    app.state.connection = None
                await asyncio.sleep(settings.startup_retry_s)

    async def send_outbox(app: FastAPI) -> None:
        await wait_for_schema(app)
        app.state.ready = True
        app.state.relay = OutboxRelay(app.state.sessions, await connect_rabbit(app))
        await app.state.relay.run()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = make_engine(settings)
        redis = Redis.from_url(settings.redis_url)
        app.state.engine = engine
        app.state.sessions = make_session_factory(engine)
        app.state.redis = redis
        app.state.cache = ProductCache(redis, app.state.sessions, settings.product_cache_ttl_s)
        app.state.connection = app.state.relay = None
        app.state.ready = False
        sending = asyncio.create_task(send_outbox(app))
        yield
        sending.cancel()
        await asyncio.wait([sending])  # let it roll back before its connections close
        if app.state.connection is not None:
            await app.state.connection.close()
        await redis.aclose()
        await engine.dispose()

    app = FastAPI(title="orders", lifespan=lifespan)

    @app.get("/products")
    async def list_products() -> list[Product]:
        async with app.state.sessions() as s:
            return await repository.list_products(s)

    @app.get("/products/{product_id}")
    async def get_product(product_id: int) -> Product:
        product = await app.state.cache.get(product_id)
        if product is None:
            raise HTTPException(404, "no such product")
        return product

    @app.post("/orders", status_code=201)
    async def create_order(body: NewOrder) -> OrderOut:
        quantities = Counter()
        for line in body.items:
            quantities[line.product_id] += line.quantity
        lines = []
        for product_id, quantity in quantities.items():
            product = await app.state.cache.get(product_id)
            if product is None:
                return JSONResponse({"detail": f"unknown product {product_id}"}, status_code=422)
            lines.append((product, quantity))
        async with app.state.sessions() as s:
            order = await repository.create_order(s, body.customer_id, lines)
        if app.state.relay is not None:
            app.state.relay.wake()
        return _out(order)

    @app.get("/orders/{order_id}")
    async def get_order(order_id: UUID) -> OrderOut:
        async with app.state.sessions() as s:
            order = await repository.get_order(s, order_id)
        if order is None:
            raise HTTPException(404, "no such order")
        return _out(order)

    @app.patch("/orders/{order_id}")
    async def change_status(order_id: UUID, body: StatusChange) -> OrderOut:
        async with app.state.sessions() as s:
            try:
                return _out(await repository.set_status(s, order_id, body.status))
            except repository.OrderNotFound:
                raise HTTPException(404, "no such order") from None
            except repository.InvalidTransition as e:
                raise HTTPException(409, str(e)) from None

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz():
        # Ready once the schema has been seen, then for good. No call here: when the pool is full
        # (failures 1, 2, 7) orders must stay in the Service and show the slowness, not disappear.
        # RabbitMQ is not needed either: orders wait in the outbox until it is back.
        if not app.state.ready:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return {"status": "ok"}

    return app


def main_app() -> FastAPI:
    return create_app(Settings())
