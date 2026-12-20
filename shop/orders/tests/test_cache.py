async def test_second_get_is_served_from_redis(cache, redis, products):
    await cache.get(products[0].id)
    assert await redis.exists(f"product:{products[0].id}") == 1
    assert await cache.get(products[0].id) == products[0]


async def test_unknown_product_returns_none_and_caches_nothing(cache, redis):
    assert await cache.get(999999) is None
    assert await redis.exists("product:999999") == 0
