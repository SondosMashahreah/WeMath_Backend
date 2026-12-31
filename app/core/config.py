import os
from urllib.parse import urlsplit
from typing import Literal
import hashlib
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    MEDIA_SCAN_REQUIRED: bool = False
    CLAMD_HOST: str = "127.0.0.1"
    CLAMD_PORT: int = Field(default=3310, ge=1, le=65535)
    CLAMD_TIMEOUT: int = Field(default=60, ge=5, le=600)
    CLAMD_MAX_BYTES: int = Field(default=25*1024*1024, ge=1, le=2_000_000_000)
    R2_PLAYBACK_SECONDS: int = Field(default=14400, ge=60, le=14400)
    R2_ACCOUNT_ID: str = ""
    R2_ACCESS_KEY_ID: str = Field(default="", repr=False)
    R2_SECRET_ACCESS_KEY: str = Field(default="", repr=False)
    R2_BUCKET: str = "wemath-videos"
    R2_ENDPOINT_URL: str = ""

    CMS_STORAGE: Literal["database", "supabase"] = "database"
    SUPABASE_URL: str = ""
    SUPABASE_SECRET_KEY: str = Field(default="", repr=False)
    SUPABASE_BUCKET: str = "wemath-private"
    CMS_MEDIA_WORKSPACE_MB: int = Field(default=512, ge=64, le=10240)

    APP_NAME: str = "WeMath API"
    APP_HOST: str = "127.0.0.1"
    APP_PORT: int = 8100

    DB_HOST: str = "localhost"
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=100)
    DB_POOL_OVERFLOW: int = Field(default=5, ge=0, le=100)
    DB_PORT: int = 5433
    DB_NAME: str = "wemath"
    DB_USER: str = "wemath"
    DB_PASSWORD: str = Field(default="", repr=False)

    DATABASE_URL: str = Field(repr=False)

    JWT_SECRET_KEY: str = Field(min_length=32, repr=False)
    JWT_ALGORITHM: Literal["HS256", "HS384", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, ge=1, le=1440)

    @property
    def production(self):
        return self.FRONTEND_URL.startswith("https://") or os.getenv("RENDER") == "true"

    @field_validator("FRONTEND_URL")
    @classmethod
    def trusted_frontend(cls, value):
        value = value.strip().rstrip("/")
        u = urlsplit(value)
        local = u.hostname in ("localhost", "127.0.0.1", "::1") and os.getenv("RENDER") != "true"
        if (not u.hostname or u.username is not None or u.query or u.fragment or u.path
                or "*" in value or any(c.isspace() for c in value)
                or not (u.scheme == "https" or (local and u.scheme == "http"))):
            raise ValueError("Set FRONTEND_URL to the exact HTTPS frontend origin")
        return value

    FRONTEND_URL: str = "http://localhost:5173"

    SMTP_HOST: str = "127.0.0.1"
    SMTP_PORT: int = 1025
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = Field(default=None, repr=False)
    SMTP_STARTTLS: bool = False
    SMTP_FROM_EMAIL: str = "noreply@wemath.local"
    SMTP_FROM_NAME: str = "WE MATH"

    N8N_WEBHOOK_URL: str | None = Field(default=None, repr=False)
    N8N_WEBHOOK_SECRET: str | None = Field(default=None, repr=False)

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def reject_example_key(cls, value):
        if len(value.strip()) < 32 or value.startswith("CHANGE_ME") or hashlib.sha256(value.encode()).hexdigest() == "99fb1f136b270197eaf2d2b2c2b0715f6a873a733e3609835fe3713020e9b22d":
            raise ValueError("Generate a new JWT_SECRET_KEY; the example key must not be used")
        return value

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    


settings = Settings()