from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ORDERS_")

    database_url: str
    redis_url: str
    rabbitmq_url: str
    pool_size: int = 10
    max_overflow: int = 0
    pool_timeout_s: float = 5.0
    product_cache_ttl_s: int = 300
    startup_retry_s: float = 1.0
