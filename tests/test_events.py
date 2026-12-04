from datetime import UTC, datetime
from uuid import uuid4

from app.schemas.ticket import (
    TicketCategory,
    TicketDepartment,
    TicketEvent,
    TicketPriority,
    TicketResponse,
    TicketStatus,
)
from app.services.event_service import EventService


def make_ticket():
    now = datetime.now(UTC)
    return TicketResponse(
        id=uuid4(),
        customer_name="QA Sintético",
        customer_email="qa@example.com",
        original_message="Mensagem sintética.",
        category=TicketCategory.DUVIDA,
        priority=TicketPriority.BAIXA,
        department=TicketDepartment.ATENDIMENTO,
        summary="Resumo sintético.",
        suggested_reply="Resposta para revisão.",
        status=TicketStatus.NOVO,
        created_at=now,
        updated_at=now,
    )


def test_creation_event_builder_preserves_ticket_reference_and_time():
    ticket = make_ticket()
    events = EventService().creation_events(ticket)
    assert [event.event_type for event in events] == [
        "ticket_created", "analysis_completed"
    ]
    assert all(event.ticket_id == ticket.id for event in events)
    assert events[0].created_at == ticket.created_at
    assert events[1].created_at > events[0].created_at


def test_status_event_builder_keeps_previous_and_new_values():
    ticket = make_ticket().model_copy(update={"status": TicketStatus.EM_ATENDIMENTO})
    events = EventService().status_change_events(
        ticket, "novo", "em_atendimento", "qa", "Alteração sintética."
    )
    assert [event.event_type for event in events] == [
        "status_changed", "ticket_updated"
    ]
    assert all(event.previous_value == "novo" for event in events)
    assert all(event.new_value == "em_atendimento" for event in events)
    assert all(event.actor == "qa" for event in events)
