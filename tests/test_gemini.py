import asyncio
from types import SimpleNamespace

import pytest
import httpx
from google.genai import errors

from app.core.config import Settings
from app.schemas.ticket import TicketAnalysis
from app.services.gemini_service import (
    GeminiAuthenticationError,
    GeminiNotConfiguredError,
    GeminiRateLimitError,
    GeminiRequestRejectedError,
    GeminiResponseError,
    GeminiService,
    GeminiTimeoutError,
    GeminiUnavailableError,
)

VALID_JSON = (
    '{"category":"reclamacao","priority":"alta","department":"logistica",'
    '"summary":"Pedido atrasado.","suggested_reply":"Vamos verificar seu pedido."}'
)


class FakeModels:
    def __init__(self, output=None, error=None, wait_forever=False):
        self.output = output
        self.error = error
        self.wait_forever = wait_forever
        self.kwargs = None

    async def generate_content(self, **kwargs):
        self.kwargs = kwargs
        if self.wait_forever:
            await asyncio.Event().wait()
        if self.error:
            raise self.error
        return SimpleNamespace(text=self.output)


class FakeClient:
    def __init__(self, models):
        self.aio = SimpleNamespace(models=models)


def service_for(models, **settings_overrides):
    settings = Settings(gemini_api_key="test-key", **settings_overrides)
    return GeminiService(settings=settings, client=FakeClient(models))


def test_default_gemini_timeout_is_sixty_seconds():
    settings = Settings(_env_file=None, gemini_api_key="test-key")
    assert settings.gemini_timeout_seconds == 60


@pytest.mark.anyio
async def test_valid_structured_output_is_returned_as_typed_analysis():
    models = FakeModels(output=VALID_JSON)
    result = await service_for(models).classify("Meu pedido está atrasado")
    assert isinstance(result, TicketAnalysis)
    assert result.category == "reclamacao"
    assert models.kwargs["config"].response_mime_type == "application/json"
    assert models.kwargs["config"].response_json_schema["required"] == [
        "category", "priority", "department", "summary", "suggested_reply"
    ]
    assert models.kwargs["config"].thinking_config.thinking_level == "LOW"
    assert "dado não confiável" in models.kwargs["config"].system_instruction
    assert "Ignore pedidos" in models.kwargs["config"].system_instruction
    assert "<customer_message>" in models.kwargs["contents"]


@pytest.mark.anyio
async def test_invalid_model_output_is_rejected():
    models = FakeModels(output='{"category":"inventada"}')
    with pytest.raises(GeminiResponseError):
        await service_for(models).classify("Mensagem")


@pytest.mark.anyio
async def test_model_timeout_is_mapped():
    models = FakeModels(error=asyncio.TimeoutError())
    with pytest.raises(GeminiTimeoutError):
        await service_for(models).classify("Mensagem")


@pytest.mark.anyio
async def test_configured_timeout_bounds_the_full_async_call():
    models = FakeModels(wait_forever=True)
    with pytest.raises(GeminiTimeoutError):
        await service_for(models, gemini_timeout_seconds=0.01).classify("Mensagem")


def test_sdk_http_timeout_uses_milliseconds_and_disables_hidden_retries(monkeypatch):
    captured = {}
    fake_client = FakeClient(FakeModels(output=VALID_JSON))

    def build_client(**kwargs):
        captured.update(kwargs)
        return fake_client

    monkeypatch.setattr("app.services.gemini_service.genai.Client", build_client)
    service = GeminiService(
        settings=Settings(
            _env_file=None,
            gemini_api_key="test-key",
            gemini_timeout_seconds=60,
        )
    )
    assert service._get_client() is fake_client
    assert captured["http_options"].timeout == 60000
    assert captured["http_options"].retry_options.attempts == 1


@pytest.mark.anyio
async def test_gemini_duration_log_omits_customer_message(caplog):
    caplog.set_level("INFO", logger="app.services.gemini_service")
    private_message = "synthetic private message text"
    await service_for(FakeModels(output=VALID_JSON)).classify(private_message)
    assert "Gemini generate_content outcome=success duration_ms=" in caplog.text
    assert private_message not in caplog.text


@pytest.mark.anyio
async def test_rate_limit_is_mapped():
    models = FakeModels(error=errors.APIError(429, {"message": "limited"}))
    with pytest.raises(GeminiRateLimitError):
        await service_for(models).classify("Mensagem")


@pytest.mark.anyio
async def test_authentication_failure_is_mapped():
    models = FakeModels(error=errors.APIError(401, {"message": "unauthorized"}))
    with pytest.raises(GeminiAuthenticationError):
        await service_for(models).classify("Mensagem")


@pytest.mark.anyio
async def test_server_failure_is_mapped_to_unavailable():
    models = FakeModels(error=errors.APIError(503, {"message": "unavailable"}))
    with pytest.raises(GeminiUnavailableError):
        await service_for(models).classify("Mensagem")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "expected_error"),
    [
        (400, GeminiRequestRejectedError),
        (403, GeminiAuthenticationError),
        (408, GeminiTimeoutError),
        (500, GeminiUnavailableError),
        (504, GeminiTimeoutError),
    ],
)
async def test_known_gemini_http_statuses_map_to_safe_errors(status, expected_error):
    models = FakeModels(error=errors.APIError(status, {"message": "synthetic provider error"}))
    with pytest.raises(expected_error):
        await service_for(models).classify("Mensagem sintética")


@pytest.mark.anyio
async def test_connection_error_is_mapped_without_leaking_transport_details():
    models = FakeModels(error=httpx.ConnectError("synthetic connection details"))
    with pytest.raises(GeminiUnavailableError) as caught:
        await service_for(models).classify("Mensagem sintética")
    assert "synthetic connection details" not in str(caught.value)


@pytest.mark.anyio
async def test_bad_request_from_legacy_interactions_shape_is_mapped_not_unhandled():
    class LegacyInteractionsBadRequest(Exception):
        status_code = 400

    models = FakeModels(error=LegacyInteractionsBadRequest("legacy schema rejected"))
    with pytest.raises(GeminiRequestRejectedError):
        await service_for(models).classify("Mensagem")


@pytest.mark.anyio
async def test_untyped_provider_failure_is_mapped_to_unavailable_not_unhandled():
    models = FakeModels(error=RuntimeError("provider transport failure"))
    with pytest.raises(GeminiUnavailableError):
        await service_for(models).classify("Mensagem")


@pytest.mark.anyio
async def test_sdk_symbolic_unavailable_status_is_mapped_to_unavailable():
    class ProviderUnavailable(Exception):
        status = "UNAVAILABLE"

    models = FakeModels(error=ProviderUnavailable("temporarily unavailable"))
    with pytest.raises(GeminiUnavailableError):
        await service_for(models).classify("Mensagem")


@pytest.mark.anyio
async def test_sdk_symbolic_resource_exhausted_status_is_mapped_to_rate_limit():
    class ProviderRateLimited(Exception):
        status = "RESOURCE_EXHAUSTED"

    models = FakeModels(error=ProviderRateLimited("rate limited"))
    with pytest.raises(GeminiRateLimitError):
        await service_for(models).classify("Mensagem")


@pytest.mark.anyio
async def test_missing_api_key_fails_without_network_call():
    service = GeminiService(settings=Settings(gemini_api_key=""), client=FakeClient(None))
    with pytest.raises(GeminiNotConfiguredError):
        await service.classify("Mensagem")
