from typing import Literal
import hashlib
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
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
    DB_PORT: int = 5433
    DB_NAME: str = "wemath"
    DB_USER: str = "wemath"
    DB_PASSWORD: str = "wemath_password"

    DATABASE_URL: str

    JWT_SECRET_KEY: str = Field(min_length=32)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    FRONTEND_URL: str = "http://localhost:5173"

    SMTP_HOST: str = "127.0.0.1"
    SMTP_PORT: int = 1025
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_STARTTLS: bool = False
    SMTP_FROM_EMAIL: str = "noreply@wemath.local"
    SMTP_FROM_NAME: str = "WE MATH"

    N8N_WEBHOOK_URL: str | None = None
    N8N_WEBHOOK_SECRET: str | None = None

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def reject_example_key(cls, value):
        if value.startswith("CHANGE_ME") or hashlib.sha256(value.encode()).hexdigest() == "99fb1f136b270197eaf2d2b2c2b0715f6a873a733e3609835fe3713020e9b22d":
            raise ValueError("Generate a new JWT_SECRET_KEY; the example key must not be used")
        return value

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    


settings = Settings()