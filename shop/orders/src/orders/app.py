import asyncio
import logging
from collections import Counter
from contextlib import asynccontextmanager
from uuid import UUID

import aio_pika
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import text

from oncall_contracts.messages import OrderCreated
from orders import repository
from orders.cache import ProductCache
from orders.config import Settings
from orders.db import make_engine, make_session_factory
from orders.models import Order
from orders.publisher import Publisher, declare_queue
from orders.schemas import NewOrder, OrderOut, Product, StatusChange

log = logging.getLogger("orders")
READY_CHECK_TIMEOUT_S = 2.0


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
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = make_engine(settings)
        redis = Redis.from_url(settings.redis_url)
        connection = await aio_pika.connect_robust(settings.rabbitmq_url)
        channel = await connection.channel()
        await declare_queue(channel)
        app.state.engine = engine
        app.state.sessions = make_session_factory(engine)
        app.state.redis = redis
        app.state.channel = channel
        app.state.cache = ProductCache(redis, app.state.sessions, settings.product_cache_ttl_s)
        app.state.publisher = Publisher(channel)
        yield
        await connection.close()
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
        # Published after commit: a crash in between leaves a pending order with no message (accepted in this lab).
        await app.state.publisher.publish(
            OrderCreated(order_id=order.id, total_cents=order.total_cents, currency="EUR")
        )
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
        async def check() -> None:
            async with app.state.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            await app.state.redis.ping()
            if app.state.channel.is_closed:
                raise RuntimeError("rabbitmq channel closed")

        try:
            await asyncio.wait_for(check(), READY_CHECK_TIMEOUT_S)
        except Exception as e:
            log.warning("not ready: %r", e)
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return {"status": "ok"}

    return app


def main_app() -> FastAPI:
    return create_app(Settings())
