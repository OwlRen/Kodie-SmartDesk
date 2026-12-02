import pytest
from pydantic import ValidationError

from app.core.config import get_settings
from app.schemas.ticket import TicketRequest


def test_root_returns_application_metadata(client):
    response = client("GET", "/")
    assert response.status_code == 200
    assert response.json()["name"] == "SmartDesk AI"
    assert response.json()["version"] == "1.0.0"


def test_health_reports_sheets_not_configured_yet(client):
    response = client("GET", "/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "degraded",
        "components": {"api": "ok", "google_sheets": "not_configured"},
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
    response = client(
        "GET", "/api/v1/tickets", headers={"X-API-Key": "test-secret"}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
