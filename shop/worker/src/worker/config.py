from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WORKER_")

    rabbitmq_url: str
    payments_url: str = "http://payments:8080"
    orders_url: str = "http://orders:8080"
    http_timeout_s: float = 5.0
    prefetch: int = 10
    retry_delay_s: float = 1.0
