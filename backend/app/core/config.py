import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True,
    )
    image_storage_backend: Literal['database', 'filesystem'] = 'database'
    image_storage_path: Path = Path(__file__).resolve().parents[2] / 'storage' / 'images'
    image_max_bytes: int = Field(default=5242880,ge=1024,le=5242880)
    app_name: str = "ERP Foundation"
    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    database_url: SecretStr = SecretStr("postgresql+psycopg://erp@localhost:5432/erp")
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    jwt_secret_key: SecretStr
    jwt_issuer: str = "erp-api"
    jwt_audience: str = "erp-web"
    access_token_minutes: int = 15
    refresh_token_days: int = Field(default=7, ge=1, le=30)
    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")

    payment_reminders_enabled: bool = False
    reminder_smtp_host: str = ""
    reminder_smtp_port: int = Field(default=587, ge=1, le=65535)
    reminder_smtp_tls: Literal["starttls", "implicit"] = "starttls"
    reminder_smtp_username: str = ""
    reminder_smtp_password: SecretStr = SecretStr("")
    reminder_sender: str = ""

    @property
    def reminder_transport_ready(self) -> bool:
        return bool(self.reminder_smtp_host and self.reminder_sender and
                    (not self.reminder_smtp_username or self.reminder_smtp_password.get_secret_value()))

    @property
    def cors_origin_regex(self) -> str | None:
        if self.environment == "development":
            return r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?"
        return None

    def allows_origin(self, origin: str) -> bool:
        return origin in self.cors_origins or bool(
            self.cors_origin_regex and re.fullmatch(self.cors_origin_regex, origin)
        )

    @field_validator("database_url")
    @classmethod
    def postgres_only(cls, value):
        try:
            url = make_url(value.get_secret_value())
        except (ArgumentError, ValueError):
            raise ValueError("DATABASE_URL must be a valid postgresql+psycopg:// URL") from None
        if url.drivername != "postgresql+psycopg":
            raise ValueError("DATABASE_URL must use postgresql+psycopg")
        return value

    @field_validator("redis_url")
    @classmethod
    def redis_scheme(cls, value):
        from urllib.parse import urlsplit
        parsed = urlsplit(value.get_secret_value())
        if parsed.scheme not in {"redis", "rediss"} or not parsed.hostname:
            raise ValueError("REDIS_URL must be a redis:// or rediss:// URL")
        return value

    @field_validator("cors_origins")
    @classmethod
    def explicit_origins(cls, values):
        from urllib.parse import urlsplit
        for value in values:
            parsed = urlsplit(value)
            if (parsed.scheme not in {"http", "https"} or not parsed.netloc
                    or parsed.path or parsed.query or parsed.fragment
                    or parsed.username or parsed.password or "*" in value):
                raise ValueError("CORS origins must be explicit HTTP(S) origins without a path")
        return values

    @field_validator("access_token_minutes")
    @classmethod
    def token_lifetime(cls, value):
        if not 1 <= value <= 60:
            raise ValueError("Access token lifetime must be 1–60 minutes")
        return value

    @model_validator(mode="after")
    def production_secrets(self):
        if self.jwt_secret_key and (len(self.jwt_secret_key.get_secret_value()) < 32 or "replace-with" in self.jwt_secret_key.get_secret_value()):
            raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")
        if self.environment == "production":
            if not self.jwt_secret_key:
                raise ValueError("Production requires JWT_SECRET_KEY")
            if not make_url(self.database_url.get_secret_value()).password:
                raise ValueError("Production requires database credentials")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=None) if os.environ.get("ENVIRONMENT") == "test" else Settings()
