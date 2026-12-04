from datetime import UTC, datetime
import logging
import re
from uuid import uuid4

import httpx
import pytest
from argon2 import PasswordHasher

from app.api.dependencies import get_ticket_operations
from app.core.config import get_settings
from app.main import app
from app.schemas.ticket import (
    TicketCategory,
    TicketDepartment,
    TicketEvent,
    TicketEventResponse,
    TicketListResponse,
    TicketPriority,
    TicketResponse,
    TicketStatus,
)

TEST_USERNAME = "qa-operator"
TEST_PASSWORD = "qa-password-never-real-742!"


def configure_operator(monkeypatch, *, secure=False, max_age=3600):
    settings = get_settings()
    hasher = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
    monkeypatch.setattr(settings, "smartdesk_operator_username", TEST_USERNAME)
    monkeypatch.setattr(settings, "smartdesk_operator_password_hash", hasher.hash(TEST_PASSWORD))
    monkeypatch.setattr(settings, "smartdesk_cookie_secure", secure)
    monkeypatch.setattr(settings, "smartdesk_session_max_age_seconds", max_age)
    return settings


def csrf_from(response):
    return re.search(r'<meta name="csrf-token" content="([^"]+)"', response.text).group(1)


def login(client, username=TEST_USERNAME, password=TEST_PASSWORD):
    page = client("GET", "/login")
    return client(
        "POST",
        "/login",
        data={"username": username, "password": password, "csrf_token": csrf_from(page)},
    )


@pytest.fixture
def authenticated_client(client, monkeypatch):
    configure_operator(monkeypatch)
    response = login(client)
    assert response.status_code == 303
    return client


def sample_ticket(**changes):
    now = datetime.now(UTC)
    values = {
        "id": uuid4(),
        "customer_name": "QA Sintético",
        "customer_email": "qa@example.com",
        "original_message": "Mensagem de atendimento sintética.",
        "category": TicketCategory.DUVIDA,
        "priority": TicketPriority.MEDIA,
        "department": TicketDepartment.SUPORTE,
        "summary": "Resumo sintético para teste.",
        "suggested_reply": "Resposta sintética para revisão humana.",
        "status": TicketStatus.NOVO,
        "created_at": now,
        "updated_at": now,
    }
    values.update(changes)
    return TicketResponse(**values)


class FakeOperations:
    def __init__(self, ticket=None):
        self.ticket = ticket or sample_ticket()
        self.list_calls = []
        self.status_updates = []

    async def dashboard_metrics(self):
        return {
            "total": 1,
            "by_status": {TicketStatus.NOVO: 1},
            "by_department": {TicketDepartment.SUPORTE: 1},
            "by_priority": {TicketPriority.MEDIA: 1},
            "recent": [self.ticket],
        }

    async def list_tickets(
        self, category, priority, status, limit, offset, department=None, query=None,
        sort="created_at_desc",
    ):
        self.list_calls.append((category, priority, status, limit, offset, department, query, sort))
        items = [self.ticket] if offset == 0 else []
        return TicketListResponse(items=items, total=1, limit=limit, offset=offset)

    async def get_ticket(self, ticket_id):
        assert ticket_id == self.ticket.id
        return self.ticket

    async def get_events(self, ticket_id):
        assert ticket_id == self.ticket.id
        event = TicketEvent(
            event_id=uuid4(),
            ticket_id=ticket_id,
            event_type="ticket_created",
            description="Atendimento criado para teste.",
            created_at=self.ticket.created_at,
            actor="system",
        )
        return TicketEventResponse(items=[event], total=1)

    async def update_status(self, ticket_id, update):
        assert ticket_id == self.ticket.id
        self.status_updates.append(update)
        return self.ticket.model_copy(
            update={"status": update.status, "updated_at": datetime.now(UTC)}
        )

    async def health_check(self):
        return True


def override_operations(monkeypatch, operations):
    async def provide():
        return operations

    monkeypatch.setitem(app.dependency_overrides, get_ticket_operations, provide)


def test_panel_redirects_to_login_and_json_returns_401_without_session(client):
    page = client("GET", "/dashboard")
    endpoint = client("GET", "/dashboard/api/tickets")
    assert page.status_code == 303
    assert page.headers["location"] == "/login"
    assert endpoint.status_code == 401
    assert endpoint.json()["error"]["code"] == "authentication_required"


def test_login_is_unavailable_when_operator_credentials_are_not_configured(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "smartdesk_operator_username", "")
    monkeypatch.setattr(settings, "smartdesk_operator_password_hash", "")
    response = client("GET", "/login")
    assert response.status_code == 503
    assert "Acesso ainda não configurado" in response.text
    assert "disabled" in response.text


@pytest.mark.parametrize("bad_hash", ["not-an-argon-hash", "$argon2i$v=19$m=8,t=1,p=1$YWJj$ZGVm"])
def test_invalid_or_non_argon2id_hash_disables_web_login_without_500(
    client, monkeypatch, bad_hash
):
    settings = get_settings()
    monkeypatch.setattr(settings, "smartdesk_operator_username", TEST_USERNAME)
    monkeypatch.setattr(settings, "smartdesk_operator_password_hash", bad_hash)

    response = client("GET", "/login")

    assert response.status_code == 503
    assert "Acesso ainda não configurado" in response.text
    assert bad_hash not in response.text
    # Web misconfiguration is isolated from the existing API-key protected REST.
    settings.n8n_api_key = "test-api-key"

    class RestOperations:
        async def list_tickets(self, *args, **kwargs):
            return TicketListResponse(items=[], total=0, limit=20, offset=0)

    override_operations(monkeypatch, RestOperations())
    rest = client("GET", "/api/v1/tickets", headers={"X-API-Key": "test-api-key"})
    assert rest.status_code == 200


def test_login_valid_rotates_cookie_and_sets_http_only_samesite(client, monkeypatch):
    configure_operator(monkeypatch)
    response = login(client)
    cookie = response.headers["set-cookie"]
    assert response.status_code == 303
    assert response.headers["location"] == "/dashboard"
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert TEST_USERNAME not in cookie
    assert TEST_PASSWORD not in cookie


def test_login_invalid_is_generic_and_does_not_echo_credentials(client, monkeypatch):
    configure_operator(monkeypatch)
    response = login(client, username="wrong-operator", password="wrong-password-secret")
    assert response.status_code == 401
    assert "Usuário ou senha inválidos." in response.text
    assert "wrong-operator" not in response.text
    assert "wrong-password-secret" not in response.text


def test_login_requires_csrf(client, monkeypatch):
    configure_operator(monkeypatch)
    page = client("GET", "/login")
    response = client("POST", "/login", data={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert page.status_code == 200
    assert response.status_code == 403


def test_login_throttles_repeated_failures(client, monkeypatch):
    configure_operator(monkeypatch)
    page = client("GET", "/login")
    token = csrf_from(page)
    for _ in range(5):
        response = client(
            "POST", "/login",
            data={"username": "invalid", "password": "invalid", "csrf_token": token},
        )
        assert response.status_code == 401
    limited = client(
        "POST", "/login",
        data={"username": "invalid", "password": "invalid", "csrf_token": token},
    )
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0


def test_logout_invalidates_session_and_csrf_protects_it(authenticated_client):
    page = authenticated_client("GET", "/dashboard")
    csrf = csrf_from(page)
    invalid = authenticated_client("POST", "/logout", data={"csrf_token": "wrong"})
    assert invalid.status_code == 403
    logout = authenticated_client("POST", "/logout", data={"csrf_token": csrf})
    assert logout.status_code == 303
    assert authenticated_client("GET", "/dashboard").status_code == 303
    assert authenticated_client("GET", "/dashboard/api/tickets").status_code == 401


def test_session_expires_and_secure_cookie_can_be_enabled(client, monkeypatch):
    configure_operator(monkeypatch, secure=True, max_age=300)
    response = login(client)
    assert "Secure" in response.headers["set-cookie"]
    from app.web import auth
    token = next(iter(client.cookie_values.values()))
    auth._sessions[token].expires_at = auth.time.monotonic() - 1
    assert client("GET", "/dashboard").status_code == 303


def test_dashboard_uses_real_metrics_service_and_shows_aggregates(authenticated_client, monkeypatch):
    operations = FakeOperations()
    override_operations(monkeypatch, operations)
    response = authenticated_client("GET", "/dashboard")
    assert response.status_code == 200
    assert "Registros no PostgreSQL" in response.text
    assert ">1<" in response.text
    assert "QA Sintético" in response.text
    assert response.headers["content-security-policy"].startswith("default-src 'self'")
    assert response.headers["cache-control"] == "no-store"


def test_dashboard_database_error_does_not_show_fake_zero(authenticated_client, monkeypatch):
    class Broken(FakeOperations):
        async def dashboard_metrics(self):
            from app.core.exceptions import AppError

            raise AppError("database_unavailable", "internal detail", 503)

    override_operations(monkeypatch, Broken())
    response = authenticated_client("GET", "/dashboard")
    assert response.status_code == 200
    assert "Indicadores indisponíveis" in response.text
    assert "internal detail" not in response.text
    assert ">—<" in response.text


def test_ticket_filters_search_sort_and_pagination_are_passed_to_service(
    authenticated_client, monkeypatch
):
    operations = FakeOperations()
    override_operations(monkeypatch, operations)
    response = authenticated_client(
        "GET",
        "/dashboard/tickets?q=pedido&category=duvida&priority=media&department=suporte&status=novo&sort=created_at_asc&page=2&limit=10",
    )
    assert response.status_code == 200
    call = operations.list_calls[0]
    assert call[0] == TicketCategory.DUVIDA
    assert call[1] == TicketPriority.MEDIA
    assert call[2] == TicketStatus.NOVO
    assert call[3:5] == (10, 10)
    assert call[5] == TicketDepartment.SUPORTE
    assert call[6:] == ("pedido", "created_at_asc")
    assert 'name="q"' in response.text
    assert "Nenhum atendimento encontrado" in response.text


@pytest.mark.parametrize(
    "query",
    ["?q=", "?q=" + "x" * 201, "?sort=customer_email", "?page=0", "?limit=101", "?page=999999999"],
)
def test_ticket_list_rejects_invalid_search_sort_and_pagination(authenticated_client, query):
    response = authenticated_client("GET", "/dashboard/tickets" + query)
    assert response.status_code == 422


def test_ticket_detail_escapes_untrusted_content_and_includes_real_events(
    authenticated_client, monkeypatch
):
    ticket = sample_ticket(
        customer_name='<script>alert("x")</script>',
        original_message='<img src=x onerror="alert(1)">',
        suggested_reply='<svg onload="alert(1)">Resposta</svg>',
    )
    override_operations(monkeypatch, FakeOperations(ticket))
    response = authenticated_client("GET", f"/dashboard/tickets/{ticket.id}")
    assert response.status_code == 200
    assert "&lt;script&gt;" in response.text
    assert "&lt;img" in response.text
    assert "&lt;svg" in response.text
    assert "Atendimento criado para teste." in response.text
    assert "data-copy-reply" in response.text


def test_invalid_and_missing_ticket_show_404(authenticated_client, monkeypatch):
    class Missing(FakeOperations):
        async def get_ticket(self, ticket_id):
            from app.services.ticket_service import TicketNotFoundError

            raise TicketNotFoundError()

    override_operations(monkeypatch, Missing())
    invalid = authenticated_client("GET", "/dashboard/tickets/not-a-uuid")
    missing = authenticated_client("GET", f"/dashboard/tickets/{uuid4()}")
    assert invalid.status_code == 404
    assert missing.status_code == 404
    assert "Atendimento não encontrado" in missing.text


def test_status_change_uses_session_actor_and_csrf(authenticated_client, monkeypatch):
    operations = FakeOperations()
    override_operations(monkeypatch, operations)
    page = authenticated_client("GET", f"/dashboard/tickets/{operations.ticket.id}")
    csrf = csrf_from(page)
    missing_csrf = authenticated_client(
        "PATCH", f"/dashboard/api/tickets/{operations.ticket.id}/status",
        json={"status": "em_atendimento"},
    )
    changed = authenticated_client(
        "PATCH", f"/dashboard/api/tickets/{operations.ticket.id}/status",
        headers={"X-CSRF-Token": csrf},
        json={"status": "em_atendimento", "description": "Ação pelo painel."},
    )
    assert missing_csrf.status_code == 403
    assert changed.status_code == 200
    assert operations.status_updates[0].actor == TEST_USERNAME
    assert operations.status_updates[0].description == "Ação pelo painel."


def create_page_tokens(client):
    page = client("GET", "/dashboard/tickets/new")
    key = re.search(r'name="idempotency_key" value="([^"]+)"', page.text).group(1)
    return csrf_from(page), key


class MockWebhookResponse:
    status_code = 201

    def json(self):
        return {
            "id": "72d65275-6054-4c3f-b551-97b3fd2f65d8",
            "category": "reclamacao",
            "priority": "alta",
            "department": "financeiro",
            "summary": "Cobrança duplicada reportada.",
            "suggested_reply": "Vamos analisar a cobrança.",
            "routing_destination": "financeiro",
            "suggested_reply_is_for_human_review": True,
        }


def test_create_ticket_calls_webhook_with_separate_auth_and_stable_idempotency(
    authenticated_client, monkeypatch
):
    import app.web.api as web_api

    settings = get_settings()
    monkeypatch.setattr(settings, "n8n_webhook_url", "http://n8n:5678/webhook/smartdesk-ai")
    monkeypatch.setattr(settings, "n8n_webhook_secret", "synthetic-webhook-secret")
    observed = []

    class Client:
        def __init__(self, **kwargs):
            assert kwargs["timeout"].connect == 5.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, *, headers, json):
            observed.append((url, headers, json))
            return MockWebhookResponse()

    monkeypatch.setattr(web_api, "AsyncClient", Client)
    csrf, key = create_page_tokens(authenticated_client)
    payload = {
        "customer_name": "QA Webhook",
        "customer_email": "qa-webhook@example.com",
        "message": "Solicitação sintética para teste do webhook.",
    }
    headers = {"X-CSRF-Token": csrf, "Idempotency-Key": key}
    created = authenticated_client("POST", "/dashboard/api/tickets", headers=headers, json=payload)
    replay = authenticated_client("POST", "/dashboard/api/tickets", headers=headers, json=payload)
    assert created.status_code == replay.status_code == 201
    assert created.json() == replay.json()
    assert len(observed) == 1
    url, forwarded, forwarded_body = observed[0]
    assert url == "http://n8n:5678/webhook/smartdesk-ai"
    assert forwarded["X-SmartDesk-Webhook-Key"] == "synthetic-webhook-secret"
    assert forwarded["Idempotency-Key"] == key
    assert "X-API-Key" not in forwarded
    assert forwarded_body == payload
    assert "routing_destination" in created.json()


def test_create_conflicting_idempotency_key_returns_409(authenticated_client, monkeypatch):
    import app.web.api as web_api

    settings = get_settings()
    monkeypatch.setattr(settings, "n8n_webhook_secret", "synthetic-webhook-secret")

    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def post(self, *args, **kwargs): return MockWebhookResponse()

    monkeypatch.setattr(web_api, "AsyncClient", Client)
    csrf, key = create_page_tokens(authenticated_client)
    headers = {"X-CSRF-Token": csrf, "Idempotency-Key": key}
    first_payload = {"customer_name": "QA", "customer_email": "qa@example.com", "message": "Mensagem A."}
    changed_payload = {**first_payload, "message": "Mensagem B."}
    assert authenticated_client("POST", "/dashboard/api/tickets", headers=headers, json=first_payload).status_code == 201
    conflict = authenticated_client("POST", "/dashboard/api/tickets", headers=headers, json=changed_payload)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"


def test_webhook_timeout_can_retry_with_same_idempotency_key(authenticated_client, monkeypatch):
    import app.web.api as web_api

    settings = get_settings()
    monkeypatch.setattr(settings, "n8n_webhook_secret", "synthetic-webhook-secret")
    calls = []

    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def post(self, url, *, headers, json):
            calls.append(headers["Idempotency-Key"])
            if len(calls) == 1:
                raise httpx.ReadTimeout("synthetic timeout")
            return MockWebhookResponse()

    monkeypatch.setattr(web_api, "AsyncClient", Client)
    csrf, key = create_page_tokens(authenticated_client)
    payload = {"customer_name": "QA", "customer_email": "qa@example.com", "message": "Mensagem retry."}
    headers = {"X-CSRF-Token": csrf, "Idempotency-Key": key}
    timed_out = authenticated_client("POST", "/dashboard/api/tickets", headers=headers, json=payload)
    retried = authenticated_client("POST", "/dashboard/api/tickets", headers=headers, json=payload)
    assert timed_out.status_code == 504
    assert timed_out.json()["error"]["code"] == "webhook_timeout"
    assert retried.status_code == 201
    assert calls == [key, key]


def test_webhook_missing_secret_returns_503_without_request(authenticated_client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "n8n_webhook_secret", "")
    csrf, key = create_page_tokens(authenticated_client)
    response = authenticated_client(
        "POST", "/dashboard/api/tickets",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
        json={"customer_name": "QA", "customer_email": "qa@example.com", "message": "Mensagem."},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "webhook_not_configured"


def test_unexpected_webhook_response_maps_to_502(authenticated_client, monkeypatch):
    import app.web.api as web_api

    settings = get_settings()
    monkeypatch.setattr(settings, "n8n_webhook_secret", "synthetic-webhook-secret")

    class BadResponse:
        status_code = 200
        def json(self): return {"message": "not a ticket"}

    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def post(self, *args, **kwargs): return BadResponse()

    monkeypatch.setattr(web_api, "AsyncClient", Client)
    csrf, key = create_page_tokens(authenticated_client)
    response = authenticated_client(
        "POST", "/dashboard/api/tickets",
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
        json={"customer_name": "QA", "customer_email": "qa@example.com", "message": "Mensagem."},
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "webhook_invalid_response"
    assert "not a ticket" not in response.text


@pytest.mark.parametrize(
    ("upstream_status", "expected_status"),
    [(401, 502), (403, 502), (404, 502), (409, 409), (422, 422),
     (429, 429), (500, 502), (502, 502), (503, 503), (504, 504)],
)
def test_webhook_statuses_map_to_safe_structured_errors(upstream_status, expected_status):
    from app.web.api import _error_from_upstream

    error = _error_from_upstream(
        upstream_status,
        {"error": {"code": "provider_error", "message": "never expose upstream detail"}},
    )
    assert error.status_code == expected_status
    assert error.code == "provider_error"
    assert "never expose" not in error.message


def test_new_operation_endpoint_rotates_key_and_requires_csrf(authenticated_client):
    csrf, key = create_page_tokens(authenticated_client)
    forbidden = authenticated_client("POST", "/dashboard/api/ticket-operation")
    rotated = authenticated_client(
        "POST", "/dashboard/api/ticket-operation", headers={"X-CSRF-Token": csrf}
    )
    assert forbidden.status_code == 403
    assert rotated.status_code == 200
    assert rotated.json()["idempotency_key"] != key


def test_system_page_reports_only_nonsecret_configuration(authenticated_client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-secret")
    monkeypatch.setattr(settings, "n8n_webhook_secret", "test-webhook-secret")
    override_operations(monkeypatch, FakeOperations())
    response = authenticated_client("GET", "/dashboard/system")
    assert response.status_code == 200
    assert "gemini-3.5-flash-lite" in response.text
    assert "Configurado" in response.text
    assert "test-gemini-secret" not in response.text
    assert "test-webhook-secret" not in response.text


def test_web_routes_and_new_rest_filters_do_not_expose_internal_routes(
    authenticated_client, monkeypatch
):
    operations = FakeOperations()
    override_operations(monkeypatch, operations)
    response = authenticated_client("GET", "/openapi.json")
    paths = response.json()["paths"]
    assert "/dashboard" not in paths
    assert "/dashboard/api/tickets" not in paths
    assert "/api/v1/tickets" in paths
    params = paths["/api/v1/tickets"]["get"]["parameters"]
    names = {item["name"] for item in params}
    assert {"category", "priority", "department", "status", "q", "sort", "limit", "offset"} <= names


def test_access_logs_redact_text_search_terms():
    from app.main import SearchQueryRedactionFilter

    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 1, "%s %s %s %s %s", (), None
    )
    record.args = (
        "127.0.0.1", "GET", "/api/v1/tickets?q=customer%40example.com&limit=20",
        "HTTP/1.1", 200,
    )
    assert SearchQueryRedactionFilter().filter(record)
    assert "customer%40example.com" not in record.args[2]
    assert "[redacted]" in record.args[2]
