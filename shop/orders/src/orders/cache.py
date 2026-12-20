from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from orders.repository import get_product
from orders.schemas import Product


class ProductCache:
    """Cache-aside for products: Redis first, then Postgres. Unknown products are not cached."""

    def __init__(self, redis: Redis, session_factory: async_sessionmaker[AsyncSession], ttl_s: int):
        self._redis = redis
        self._sessions = session_factory
        self._ttl_s = ttl_s

    async def get(self, product_id: int) -> Product | None:
        key = f"product:{product_id}"
        cached = await self._redis.get(key)
        if cached is not None:
            return Product.model_validate_json(cached)
        async with self._sessions() as s:
            product = await get_product(s, product_id)
        if product is not None:
            await self._redis.set(key, product.model_dump_json(), ex=self._ttl_s)
        return product
