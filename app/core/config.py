"""Configuração centralizada da aplicação."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "SmartDesk AI"
    app_env: str = "development"
    app_version: str = "1.0.0"
    gemini_api_key: str = ""
    gemini_model: str = ""
    google_sheets_spreadsheet_id: str = ""
    google_sheets_worksheet_tickets: str = "Tickets"
    google_sheets_worksheet_events: str = "Events"
    google_service_account_file: str = "credentials/service-account.json"
    n8n_api_key: str = ""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    """Retorna uma instância reutilizável das configurações."""
    return Settings()
