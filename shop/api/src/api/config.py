from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="API_")

    orders_url: str = "http://orders:8080"
    http_timeout_s: float = 5.0
