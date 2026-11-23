from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = Field(validation_alias="DATABASE_URL")
    mongo_uri: str = Field(validation_alias=AliasChoices("MONGO_URI", "MONGODB_URL"))
    mongo_database: str = Field(default="aquaplants", validation_alias="MONGO_DATABASE")
    jwt_secret: str = Field(min_length=32)
    jwt_expire_minutes: int = Field(default=30, gt=0, le=1440)
    admin_email: str = ""
    admin_password: str = ""
    demo_seed_enabled: bool = False
    demo_supervisor_email: str = ""
    demo_supervisor_password: str = ""
    demo_client_email: str = ""
    demo_client_password: str = ""
    environment: Literal["development", "test", "production"] = "development"
    allowed_origins: str = "http://localhost:8000"
    heartbeat_timeout_seconds: int = Field(default=300, ge=30, le=86400)
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_user: str = ""
    smtp_password: str = Field(default="", validation_alias=AliasChoices("SMTP_PASS", "SMTP_PASSWORD"))
    smtp_from: str = ""
    measurement_retention_days: int = Field(default=0, ge=0)
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=5, ge=0, le=100)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if value.startswith("postgres://"):
            value = value.replace("postgres://", "postgresql+asyncpg://", 1)
        if value.startswith("postgresql://"):
            value = value.replace("postgresql://", "postgresql+asyncpg://", 1)
        parts = urlsplit(value)
        query = []
        for key, item in parse_qsl(parts.query, keep_blank_values=True):
            if key.lower() == "sslmode":
                mode = item.lower()
                if mode == "disable":
                    continue
                query.append(("ssl", "verify-full" if mode == "verify-ca" else "require" if mode in {"allow", "prefer"} else mode))
            else:
                query.append((key, item))
        return urlunsplit(parts._replace(query=urlencode(query)))

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
