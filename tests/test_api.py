from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.dependencies import get_ticket_operations
from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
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
    TicketRequest,
)


def test_root_returns_application_metadata(client):
    response = client("GET", "/")
    assert response.status_code == 200
    assert response.json()["name"] == "SmartDesk AI"
    assert response.json()["version"] == "1.0.0"


def test_health_reports_sheets_not_configured_yet(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "gemini_api_key", "")
    monkeypatch.setattr(get_settings(), "google_sheets_spreadsheet_id", "")
    response = client("GET", "/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "degraded",
        "components": {
            "api": "ok", "gemini": "not_configured", "google_sheets": "not_configured"
        },
    }


def test_ticket_routes_reject_invalid_api_key(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "n8n_api_key", "test-secret")
    response = client("GET", "/api/v1/tickets", headers={"X-API-Key": "wrong"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_api_key"


def test_ticket_request_rejects_invalid_email():
    with pytest.raises(ValidationError):
        TicketRequest.model_validate(
            {"customer_name": "Maria", "customer_email": "nao-e-email", "message": "oi"}
        )


def test_ticket_routes_report_missing_integrations(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "n8n_api_key", "test-secret")
    async def no_integrations():
        raise ServiceUnavailableError("Gemini e Google Sheets")

    monkeypatch.setitem(app.dependency_overrides, get_ticket_operations, no_integrations)
    response = client(
        "GET", "/api/v1/tickets", headers={"X-API-Key": "test-secret"}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"


def test_ticket_api_complete_flow_and_idempotency(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "n8n_api_key", "test-secret")
    ticket_id = uuid4()
    now = datetime.now(UTC)
    ticket = TicketResponse(
        id=ticket_id,
        customer_name="Maria",
        customer_email="maria@example.com",
        original_message="Qual o prazo de entrega?",
        category=TicketCategory.DUVIDA,
        priority=TicketPriority.BAIXA,
        department=TicketDepartment.ATENDIMENTO,
        summary="Dúvida sobre entrega.",
        suggested_reply="Vamos consultar o prazo.",
        status=TicketStatus.NOVO,
        created_at=now,
        updated_at=now,
    )

    class FakeOperations:
        sheets = object()
        idempotency_keys = []

        async def analyze(self, request, key):
            self.idempotency_keys.append(key)
            return ticket

        async def list_tickets(self, category, priority, status, limit, offset):
            assert category == TicketCategory.DUVIDA
            return TicketListResponse(items=[ticket], total=1, limit=limit, offset=offset)

        async def get_ticket(self, requested_id):
            assert requested_id == ticket_id
            return ticket

        async def update_status(self, requested_id, update):
            assert requested_id == ticket_id
            return ticket.model_copy(update={"status": update.status})

        async def get_events(self, requested_id):
            assert requested_id == ticket_id
            event = TicketEvent(
                event_id=uuid4(), ticket_id=ticket_id, event_type="ticket_created",
                description="Atendimento criado.", created_at=now, actor="system",
            )
            return TicketEventResponse(items=[event], total=1)

    operations = FakeOperations()
    async def provide_operations():
        return operations

    monkeypatch.setitem(app.dependency_overrides, get_ticket_operations, provide_operations)
    headers = {"X-API-Key": "test-secret", "Idempotency-Key": "api-flow-1"}
    payload = {
        "customer_name": "Maria",
        "customer_email": "maria@example.com",
        "message": "Qual o prazo de entrega?",
    }

    created = client("POST", "/api/v1/tickets/analyze", headers=headers, json=payload)
    duplicate = client("POST", "/api/v1/tickets/analyze", headers=headers, json=payload)
    assert created.status_code == duplicate.status_code == 201
    assert duplicate.json()["id"] == created.json()["id"] == str(ticket_id)
    assert operations.idempotency_keys == ["api-flow-1", "api-flow-1"]

    listed = client(
        "GET", "/api/v1/tickets?category=duvida&limit=10&offset=0", headers=headers
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert client("GET", f"/api/v1/tickets/{ticket_id}", headers=headers).status_code == 200
    changed = client(
        "PATCH", f"/api/v1/tickets/{ticket_id}/status", headers=headers,
        json={"status": "em_atendimento", "actor": "atendente"},
    )
    assert changed.status_code == 200
    assert changed.json()["status"] == "em_atendimento"
    history = client("GET", f"/api/v1/tickets/{ticket_id}/events", headers=headers)
    assert history.status_code == 200
    assert history.json()["items"][0]["event_type"] == "ticket_created"


def test_health_is_degraded_when_gemini_is_missing_even_if_sheets_are_healthy(
    client, monkeypatch
):
    monkeypatch.setattr(get_settings(), "gemini_api_key", "")
    monkeypatch.setattr(get_settings(), "google_sheets_spreadsheet_id", "configured")
    monkeypatch.setattr(get_settings(), "google_service_account_file", "/tmp/fake.json")

    class HealthySheets:
        def health_check(self):
            return True

    class Operations:
        sheets = HealthySheets()

    async def provide_operations():
        return Operations()

    monkeypatch.setitem(app.dependency_overrides, get_ticket_operations, provide_operations)
    from pathlib import Path

    monkeypatch.setattr(Path, "is_file", lambda self: True)
    response = client("GET", "/health")
    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["components"]["google_sheets"] == "ok"


def test_health_is_ok_when_required_integrations_are_configured(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "gemini_api_key", "configured")
    monkeypatch.setattr(get_settings(), "google_sheets_spreadsheet_id", "configured")
    monkeypatch.setattr(get_settings(), "google_service_account_file", "/tmp/fake.json")

    class HealthySheets:
        def health_check(self):
            return True

    class Operations:
        sheets = HealthySheets()

    async def provide_operations():
        return Operations()

    monkeypatch.setitem(app.dependency_overrides, get_ticket_operations, provide_operations)
    from pathlib import Path

    monkeypatch.setattr(Path, "is_file", lambda self: True)
    response = client("GET", "/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
