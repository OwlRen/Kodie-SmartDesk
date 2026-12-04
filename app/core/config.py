"""Configuração centralizada da aplicação."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "SmartDesk AI"
    app_env: str = "development"
    app_version: str = "1.0.0"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = Field(default=60.0, gt=0, le=180)
    n8n_api_key: str = ""
    smartdesk_operator_username: str = ""
    smartdesk_operator_password_hash: str = ""
    smartdesk_session_max_age_seconds: int = Field(default=3600, ge=300, le=86400)
    smartdesk_cookie_secure: bool = False
    n8n_webhook_url: str = "http://n8n:5678/webhook/smartdesk-ai"
    n8n_webhook_secret: str = ""
    n8n_webhook_timeout_seconds: float = Field(default=105.0, gt=0, le=115)
    database_host: str = "localhost"
    database_port: int = Field(default=5432, ge=1, le=65535)
    database_name: str = "smartdesk"
    database_user: str = "smartdesk"
    database_password: str = ""
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    database_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)
    database_statement_timeout_seconds: int = Field(default=10, ge=1, le=180)
    database_lock_timeout_seconds: int = Field(default=10, ge=1, le=180)

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    """Retorna uma instância reutilizável das configurações."""
    return Settings()
