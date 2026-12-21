from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WORKER_")

    rabbitmq_url: str
    payments_url: str = "http://payments:8080"
    orders_url: str = "http://orders:8080"
    http_timeout_s: float = 5.0
    prefetch: int = 10
    connect_retry_s: float = 1.0
    # Waits before each retry of a failed message. The last ones outlast a restart or a rollout.
    retry_delays_ms: tuple[int, ...] = (1_000, 5_000, 30_000, 120_000, 600_000)
