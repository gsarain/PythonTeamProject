from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://subcancel:subcancel@localhost:5432/subcancel"
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expires_minutes: int = 60

    # Read by the Anthropic SDK directly from the environment; declared here only so a
    # missing key is visible in config. Never log or serialize it.
    anthropic_api_key: SecretStr | None = None
    planner_model: str = "claude-opus-5-5"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
