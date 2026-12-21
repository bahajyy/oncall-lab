import aio_pika
import pytest
from redis.asyncio import Redis
from sqlalchemy import func, select, text
from testcontainers.community.rabbitmq import RabbitMqContainer
from testcontainers.community.redis import RedisContainer
from testcontainers.postgres import PostgresContainer

from orders.cache import ProductCache
from orders.config import Settings
from orders.db import make_engine, make_session_factory
from orders.migrate import upgrade
from orders.models import Order
from orders.publisher import Publisher, declare_queue
from orders.repository import create_order
from orders.schemas import Product


@pytest.fixture(scope="session")
def containers():
    with (
        PostgresContainer("postgres:17-alpine", driver="asyncpg") as pg,
        RedisContainer("redis:7.4-alpine") as rd,
        RabbitMqContainer("rabbitmq:4.1-alpine") as mq,
    ):
        p = mq.get_connection_params()
        yield {
            "database_url": pg.get_connection_url(),
            "redis_url": f"redis://{rd.get_container_host_ip()}:{rd.get_exposed_port(6379)}/0",
            "rabbitmq_url": f"amqp://guest:guest@{p.host}:{p.port}/",
        }


@pytest.fixture(scope="session")
def settings(containers) -> Settings:
    s = Settings(**containers)
    upgrade(s.database_url)
    return s


@pytest.fixture(scope="session")
async def engine(settings):
    e = make_engine(settings)
    yield e
    await e.dispose()


@pytest.fixture(scope="session")
def session_factory(engine):
    return make_session_factory(engine)


@pytest.fixture
async def redis(settings):
    r = Redis.from_url(settings.redis_url)
    yield r
    await r.aclose()


@pytest.fixture
async def channel(settings):
    conn = await aio_pika.connect_robust(settings.rabbitmq_url)
    ch = await conn.channel()
    yield ch
    await conn.close()


@pytest.fixture
async def queue(channel):
    return await declare_queue(channel)


@pytest.fixture(autouse=True)
async def clean_state(engine, redis, queue):
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE order_items, orders, outbox"))
    await redis.flushdb()
    await queue.purge()


@pytest.fixture
async def session(session_factory):
    async with session_factory() as s:
        yield s


@pytest.fixture
async def products(session) -> list[Product]:
    rows = (
        await session.execute(text("SELECT id, name, price_cents FROM products ORDER BY id LIMIT 2"))
    ).all()
    return [Product(id=r.id, name=r.name, price_cents=r.price_cents) for r in rows]


@pytest.fixture
async def order(session, products):
    return await create_order(session, "c1", [(products[0], 1)])


@pytest.fixture
def cache(redis, session_factory, settings) -> ProductCache:
    return ProductCache(redis, session_factory, settings.product_cache_ttl_s)


@pytest.fixture
def publisher(channel) -> Publisher:
    return Publisher(channel)


@pytest.fixture
def count_orders(session_factory):
    async def count() -> int:
        async with session_factory() as s:
            return (await s.execute(select(func.count()).select_from(Order))).scalar_one()

    return count
