"""Autenticação das chamadas entre n8n e FastAPI."""

import hmac

from fastapi import Header

from app.core.config import get_settings
from app.core.exceptions import AppError


async def require_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    """Exige chave configurada e compara sem comparação textual simples."""
    expected = get_settings().n8n_api_key
    if not expected:
        raise AppError(
            code="authentication_not_configured",
            message="A autenticação da API não está configurada.",
            status_code=503,
        )
    if x_api_key is None or not hmac.compare_digest(x_api_key, expected):
        raise AppError(
            code="invalid_api_key",
            message="Chave de API ausente ou inválida.",
            status_code=401,
        )
