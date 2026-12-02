from datetime import UTC, datetime

from app.schemas.ticket import TicketStatus
from app.services.event_service import EventService
from tests.fakes import FakeSheetsApi
from tests.test_google_sheets import make_ticket, service_for


def test_creation_events_are_audited_and_recovery_does_not_duplicate_history():
    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    ticket = make_ticket()
    events = EventService(sheets)

    events.ensure_creation_events(ticket)
    events.ensure_creation_events(ticket)
    history = events.list_for_ticket(ticket.id)

    assert {event.event_type for event in history} == {"ticket_created", "analysis_completed"}
    assert len(history) == 2


def test_status_change_records_old_new_values_actor_and_timestamp():
    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    ticket = make_ticket(
        status=TicketStatus.EM_ATENDIMENTO,
        updated_at=datetime.now(UTC),
    )
    events = EventService(sheets)

    events.record_status_change(
        ticket, "novo", "em_atendimento", "atendente@exemplo.com", "Assumido pelo time."
    )
    history = events.list_for_ticket(ticket.id)

    changed = next(event for event in history if event.event_type == "status_changed")
    updated = next(event for event in history if event.event_type == "ticket_updated")
    assert changed.previous_value == "novo"
    assert changed.new_value == "em_atendimento"
    assert changed.actor == "atendente@exemplo.com"
    assert changed.created_at == ticket.updated_at
    assert updated.ticket_id == ticket.id
