from datetime import UTC, datetime
from uuid import uuid4

import httplib2
import pytest
from googleapiclient.errors import HttpError

from app.core.config import Settings
from app.schemas.ticket import (
    TicketCategory,
    TicketDepartment,
    TicketPriority,
    TicketResponse,
    TicketStatus,
)
from app.services.google_sheets_service import (
    EVENT_HEADERS,
    TICKET_HEADERS,
    GoogleSheetsError,
    GoogleSheetsNotConfiguredError,
    GoogleSheetsSchemaError,
    GoogleSheetsService,
)
from tests.fakes import FakeSheetsApi


def make_ticket(**changes):
    now = datetime.now(UTC)
    values = {
        "id": uuid4(),
        "customer_name": "Maria",
        "customer_email": "maria@example.com",
        "original_message": "Meu pedido está atrasado.",
        "category": TicketCategory.RECLAMACAO,
        "priority": TicketPriority.ALTA,
        "department": TicketDepartment.LOGISTICA,
        "summary": "Pedido atrasado.",
        "suggested_reply": "Vamos verificar seu pedido.",
        "status": TicketStatus.NOVO,
        "created_at": now,
        "updated_at": now,
    }
    values.update(changes)
    return TicketResponse(**values)


def service_for(api, **settings_overrides):
    settings = Settings(
        google_sheets_spreadsheet_id="fake-sheet",
        google_sheets_retries=0,
        **settings_overrides,
    )
    return GoogleSheetsService(settings=settings, service=api, sleeper=lambda _: None)


def test_initialize_creates_missing_tab_and_headers_without_touching_existing_data():
    api = FakeSheetsApi(tabs={"Tickets": [[*TICKET_HEADERS], ["existing-ticket"]]})
    sheets = service_for(api)
    sheets.initialize()
    assert api.tabs["Tickets"][1] == ["existing-ticket"]
    assert api.tabs["Events"] == [EVENT_HEADERS]
    assert api.tabs["Tickets"][0] == TICKET_HEADERS


def test_initialize_writes_missing_headers_and_does_not_duplicate_sheets():
    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    sheets.initialize()
    assert api.tabs == {"Tickets": [TICKET_HEADERS], "Events": [EVENT_HEADERS]}
    assert api.calls.count("batchUpdate") == 0


def test_initialize_rejects_mismatched_headers_instead_of_overwriting():
    api = FakeSheetsApi(tabs={"Tickets": [["wrong-header"]], "Events": []})
    with pytest.raises(GoogleSheetsSchemaError):
        service_for(api).initialize()
    assert api.tabs["Tickets"] == [["wrong-header"]]


def test_create_get_list_filters_paginates_and_checks_idempotency():
    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    first = make_ticket()
    second = make_ticket(category=TicketCategory.DUVIDA, priority=TicketPriority.BAIXA)
    sheets.create_ticket(first, "external-event-1")
    sheets.create_ticket(second, "external-event-2")

    assert sheets.get_ticket(first.id) == first
    assert sheets.find_by_idempotency_key("external-event-1") == first
    filtered, count = sheets.list_tickets(category=TicketCategory.RECLAMACAO, limit=1, offset=0)
    assert count == 1
    assert filtered == [first]
    page, total = sheets.list_tickets(limit=1, offset=1)
    assert total == 2
    assert page == [second]


def test_status_update_writes_only_status_and_timestamp_columns():
    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    ticket = make_ticket()
    sheets.create_ticket(ticket, "k")
    next_time = datetime.now(UTC)
    assert sheets.update_ticket_status(ticket.id, TicketStatus.EM_ATENDIMENTO, next_time)
    row = api.tabs["Tickets"][1]
    assert row[9] == TicketStatus.EM_ATENDIMENTO.value
    assert row[11] == next_time.isoformat()
    assert row[3] == ticket.original_message
    assert row[12] == "k"


def test_event_rows_are_appended_and_filtered_by_ticket_id():
    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    from app.schemas.ticket import TicketEvent

    ticket_id = uuid4()
    event = TicketEvent(
        event_id=uuid4(),
        ticket_id=ticket_id,
        event_type="status_changed",
        previous_value="novo",
        new_value="em_atendimento",
        description="Responsável iniciou o atendimento.",
        created_at=datetime.now(UTC),
        actor="atendente@example.com",
    )
    sheets.append_events([event])
    assert sheets.list_events(ticket_id) == [event]
    assert sheets.list_events(uuid4()) == []


def test_retries_transient_failure_then_succeeds():
    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    transient = HttpError(httplib2.Response({"status": "500", "reason": "server error"}), b"x")
    api.failures["get"] = [transient]
    waits = []
    settings = Settings(
        google_sheets_spreadsheet_id="fake-sheet",
        google_sheets_retries=1,
        google_sheets_backoff_seconds=0.1,
    )
    sheets = GoogleSheetsService(
        settings=settings, service=api, sleeper=waits.append, random_value=lambda: 0
    )
    assert sheets.health_check()
    assert waits == [0.1]


def test_persistent_read_failure_returns_safe_error():
    api = FakeSheetsApi()
    api.failures["get"] = [
        HttpError(httplib2.Response({"status": "400", "reason": "bad request"}), b"private details")
    ]
    with pytest.raises(GoogleSheetsError) as raised:
        service_for(api).health_check()
    assert raised.value.code == "google_sheets_request_failed"
    assert "private details" not in raised.value.message


def test_append_is_not_retried_after_ambiguous_server_error():
    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    api.failures["write"] = [
        HttpError(httplib2.Response({"status": "500", "reason": "server error"}), b"x"),
        HttpError(httplib2.Response({"status": "500", "reason": "server error"}), b"x"),
    ]
    with pytest.raises(GoogleSheetsError):
        sheets.create_ticket(make_ticket(), "ambiguous-key")
    assert len(api.failures["write"]) == 1


def test_missing_spreadsheet_configuration_fails_before_network():
    with pytest.raises(GoogleSheetsNotConfiguredError):
        GoogleSheetsService(settings=Settings(google_sheets_spreadsheet_id="")).health_check()


def test_service_account_authentication_uses_external_json_and_sheets_scope(tmp_path, monkeypatch):
    from app.services import google_sheets_service as module

    credential_file = tmp_path / "service-account.json"
    credential_file.write_text("{}", encoding="utf-8")
    calls = {}

    class FakeCredentialsFactory:
        @staticmethod
        def from_service_account_file(filename, scopes):
            calls["credential_file"] = filename
            calls["scopes"] = scopes
            return "credentials"

    monkeypatch.setattr(module.service_account, "Credentials", FakeCredentialsFactory)
    monkeypatch.setattr(module.google_auth_httplib2, "AuthorizedHttp", lambda *a, **k: "http")
    monkeypatch.setattr(module, "build", lambda *a, **k: calls.update(build=(a, k)) or "service")
    settings = Settings(
        google_sheets_spreadsheet_id="sheet-id",
        google_service_account_file=str(credential_file),
    )
    service = GoogleSheetsService(settings=settings)
    assert service._build_service() == "service"
    assert calls["scopes"] == [module.SHEETS_SCOPE]
    assert calls["credential_file"] == str(credential_file)
