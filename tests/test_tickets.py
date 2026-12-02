import pytest

from app.core.exceptions import AppError
from app.schemas.ticket import (
    TicketAnalysis,
    TicketCategory,
    TicketDepartment,
    TicketPriority,
    TicketRequest,
    TicketStatus,
    TicketStatusUpdate,
)
from app.services.event_service import EventService
from app.services.google_sheets_service import GoogleSheetsService
from app.services.ticket_service import (
    InvalidStatusTransitionError,
    TicketNotFoundError,
    TicketService,
)
from tests.fakes import FakeSheetsApi
from tests.test_google_sheets import make_ticket, service_for


class FakeGemini:
    def __init__(self):
        self.calls = 0

    async def classify(self, message):
        self.calls += 1
        return TicketAnalysis(
            category=TicketCategory.RECLAMACAO,
            priority=TicketPriority.ALTA,
            department=TicketDepartment.LOGISTICA,
            summary="Pedido atrasado.",
            suggested_reply="Vamos verificar seu pedido.",
        )


def request():
    return TicketRequest(
        customer_name="Maria",
        customer_email="maria@example.com",
        message="Meu pedido está atrasado.",
    )


def make_service(api=None, gemini=None, events=None):
    api = api or FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    gemini = gemini or FakeGemini()
    return TicketService(gemini, sheets, events), sheets, gemini, api


@pytest.mark.anyio
async def test_analyze_persists_ticket_and_creation_history():
    service, sheets, gemini, _ = make_service()
    created = await service.analyze(request(), "event-123")
    assert created.status == TicketStatus.NOVO
    assert await service.get_ticket(created.id) == created
    events = await service.get_events(created.id)
    assert {item.event_type for item in events.items} == {"ticket_created", "analysis_completed"}
    assert gemini.calls == 1


@pytest.mark.anyio
async def test_idempotency_returns_existing_ticket_without_second_gemini_call():
    service, _, gemini, _ = make_service()
    first = await service.analyze(request(), "same-key")
    duplicate = await service.analyze(request(), "same-key")
    assert duplicate.id == first.id
    assert gemini.calls == 1


@pytest.mark.anyio
async def test_retry_repairs_creation_event_after_partial_failure():
    class FailsOnceEvents(EventService):
        def __init__(self, sheets):
            super().__init__(sheets)
            self.calls = 0

        def ensure_creation_events(self, ticket, actor="system"):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("injected event failure")
            return super().ensure_creation_events(ticket, actor)

    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    events = FailsOnceEvents(sheets)
    gemini = FakeGemini()
    service = TicketService(gemini, sheets, events)

    with pytest.raises(RuntimeError):
        await service.analyze(request(), "recoverable-key")
    recovered = await service.analyze(request(), "recoverable-key")

    assert recovered.id
    assert gemini.calls == 1
    assert {event.event_type for event in sheets.list_events(recovered.id)} == {
        "ticket_created", "analysis_completed"
    }


@pytest.mark.anyio
async def test_status_change_records_audit_event_and_terminal_transition_is_rejected():
    service, _, _, _ = make_service()
    ticket = await service.analyze(request(), "status-case")
    updated = await service.update_status(
        ticket.id,
        TicketStatusUpdate(status=TicketStatus.EM_ATENDIMENTO, actor="atendente"),
    )
    assert updated.status == TicketStatus.EM_ATENDIMENTO
    assert updated.updated_at > ticket.updated_at
    history = await service.get_events(ticket.id)
    assert any(event.event_type == "status_changed" for event in history.items)
    assert any(event.event_type == "ticket_updated" for event in history.items)
    with pytest.raises(InvalidStatusTransitionError):
        await service.update_status(ticket.id, TicketStatusUpdate(status=TicketStatus.NOVO))


@pytest.mark.anyio
async def test_status_event_failure_rolls_back_sheet_status():
    class FailsStatusEvent:
        def __init__(self, real_events):
            self.real_events = real_events

        def record_status_change(self, *args, **kwargs):
            raise RuntimeError("event write failure")

        def list_for_ticket(self, *args, **kwargs):
            return self.real_events.list_for_ticket(*args, **kwargs)

        def ensure_creation_events(self, *args, **kwargs):
            return self.real_events.ensure_creation_events(*args, **kwargs)

    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    real_events = EventService(sheets)
    service = TicketService(FakeGemini(), sheets, FailsStatusEvent(real_events))
    ticket = await service.analyze(request(), "rollback-case")

    with pytest.raises(AppError) as raised:
        await service.update_status(
            ticket.id, TicketStatusUpdate(status=TicketStatus.EM_ATENDIMENTO)
        )
    assert raised.value.code == "event_persistence_failed"
    assert (await service.get_ticket(ticket.id)).status == TicketStatus.NOVO


@pytest.mark.anyio
async def test_lost_event_response_is_confirmed_from_history_before_rollback():
    class WritesThenLosesResponse(EventService):
        def record_status_change(self, *args, **kwargs):
            super().record_status_change(*args, **kwargs)
            raise RuntimeError("response lost after write")

    api = FakeSheetsApi(tabs={"Tickets": [], "Events": []})
    sheets = service_for(api)
    sheets.initialize()
    service = TicketService(FakeGemini(), sheets, WritesThenLosesResponse(sheets))
    ticket = await service.analyze(request(), "ambiguous-event")

    updated = await service.update_status(
        ticket.id, TicketStatusUpdate(status=TicketStatus.EM_ATENDIMENTO)
    )

    assert updated.status == TicketStatus.EM_ATENDIMENTO
    assert (await service.get_ticket(ticket.id)).status == TicketStatus.EM_ATENDIMENTO
    history = (await service.get_events(ticket.id)).items
    assert sum(event.event_type == "status_changed" for event in history) == 1


@pytest.mark.anyio
async def test_missing_ticket_returns_not_found():
    service, _, _, _ = make_service()
    with pytest.raises(TicketNotFoundError):
        await service.get_ticket("00000000-0000-0000-0000-000000000001")
