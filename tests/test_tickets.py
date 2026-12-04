import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.models.ticket import TicketRecord
from app.repositories.event_repository import EventRepository
from app.schemas.ticket import (
    TicketAnalysis,
    TicketCategory,
    TicketDepartment,
    TicketEvent,
    TicketPriority,
    TicketRequest,
    TicketStatus,
    TicketStatusUpdate,
)
from app.services.ticket_service import (
    IdempotencyConflictError,
    InvalidStatusTransitionError,
    TicketNotFoundError,
    TicketService,
)

pytestmark = pytest.mark.postgres


class FakeGemini:
    def __init__(self):
        self.calls = 0

    async def classify(self, message):
        self.calls += 1
        category = (
            TicketCategory.ELOGIO if "elogio" in message
            else TicketCategory.DUVIDA
        )
        department = (
            TicketDepartment.FINANCEIRO if "cobrança" in message
            else TicketDepartment.LOGISTICA
        )
        return TicketAnalysis(
            category=category,
            priority=TicketPriority.MEDIA,
            department=department,
            summary="Resumo sintético.",
            suggested_reply="Resposta para revisão humana.",
        )


def request(message="Minha entrega está atrasada."):
    return TicketRequest(
        customer_name="QA Sintético",
        customer_email="qa@example.com",
        message=message,
    )


def service_for(session_factory, gemini=None):
    return TicketService(gemini or FakeGemini(), session_factory)


@pytest.mark.anyio
async def test_analyze_atomically_persists_ticket_and_creation_events(postgres_session_factory):
    service = service_for(postgres_session_factory)
    created = await service.analyze(request(), "create-001")
    assert created.status == TicketStatus.NOVO
    assert await service.get_ticket(created.id) == created
    history = await service.get_events(created.id)
    assert {item.event_type for item in history.items} == {
        "ticket_created", "analysis_completed"
    }
    assert history.total == 2


@pytest.mark.anyio
async def test_sequential_idempotency_reuses_ticket_and_rejects_different_content(
    postgres_session_factory,
):
    gemini = FakeGemini()
    service = service_for(postgres_session_factory, gemini)
    first = await service.analyze(request(), "same-key-001")
    replay = await service.analyze(request(), "same-key-001")
    assert replay.id == first.id
    assert gemini.calls == 1
    with pytest.raises(IdempotencyConflictError):
        await service.analyze(request("Outro conteúdo."), "same-key-001")
    assert gemini.calls == 1


@pytest.mark.anyio
async def test_concurrent_idempotency_uses_database_unique_constraint(postgres_session_factory):
    both_entered = asyncio.Event()

    class BarrierGemini(FakeGemini):
        def __init__(self):
            super().__init__()

        async def classify(self, message):
            self.calls += 1
            if self.calls == 2:
                both_entered.set()
            await asyncio.wait_for(both_entered.wait(), timeout=5)
            return await FakeGemini().classify(message)

    gemini = BarrierGemini()
    service = service_for(postgres_session_factory, gemini)
    first, second = await asyncio.gather(
        service.analyze(request(), "concurrent-key-001"),
        service.analyze(request(), "concurrent-key-001"),
    )
    assert first.id == second.id
    assert gemini.calls == 2  # uniqueness is guaranteed; provider execution isn't single-flight
    async with postgres_session_factory() as session:
        count = await session.scalar(
            select(func.count()).select_from(TicketRecord).where(
                TicketRecord.idempotency_key == "concurrent-key-001"
            )
        )
    assert count == 1


@pytest.mark.anyio
async def test_missing_key_gets_unique_internal_key_but_does_not_make_retries_idempotent(
    postgres_session_factory,
):
    service = service_for(postgres_session_factory)
    first = await service.analyze(request(), None)
    second = await service.analyze(request(), None)
    assert first.id != second.id
    async with postgres_session_factory() as session:
        rows = await session.scalars(select(TicketRecord.idempotency_key))
        keys = rows.all()
    assert len(keys) == 2 and all(keys)


@pytest.mark.anyio
async def test_database_failure_while_adding_events_rolls_back_ticket(
    postgres_session_factory, monkeypatch
):
    service = service_for(postgres_session_factory)

    async def fail_add(session, events):
        raise RuntimeError("injected persistence failure")

    monkeypatch.setattr(service.event_records, "add_many", fail_add)
    with pytest.raises(RuntimeError):
        await service.analyze(request(), "rollback-create-001")
    async with postgres_session_factory() as session:
        ticket = await session.scalar(
            select(TicketRecord).where(TicketRecord.idempotency_key == "rollback-create-001")
        )
    assert ticket is None


@pytest.mark.anyio
async def test_foreign_key_rejects_orphan_events(postgres_session_factory):
    async with postgres_session_factory() as session:
        with pytest.raises(IntegrityError):
            async with session.begin():
                await EventRepository().add_many(
                    session,
                    [
                        TicketEvent(
                            event_id=uuid4(),
                            ticket_id=uuid4(),
                            event_type="orphan",
                            description="Synthetic orphan integrity test.",
                            created_at=datetime.now(UTC),
                            actor="test",
                        )
                    ],
                )
                await session.flush()


@pytest.mark.anyio
async def test_ticket_with_events_cannot_be_deleted_by_cascade(postgres_session_factory):
    ticket = await service_for(postgres_session_factory).analyze(request(), "restrict-001")
    async with postgres_session_factory() as session:
        with pytest.raises(IntegrityError):
            async with session.begin():
                await session.execute(delete(TicketRecord).where(TicketRecord.id == ticket.id))


@pytest.mark.anyio
async def test_status_and_audit_events_are_atomic_and_transition_rules_remain(
    postgres_session_factory, monkeypatch
):
    service = service_for(postgres_session_factory)
    ticket = await service.analyze(request(), "status-001")
    updated = await service.update_status(
        ticket.id,
        TicketStatusUpdate(status=TicketStatus.EM_ATENDIMENTO, actor="qa"),
    )
    assert updated.status == TicketStatus.EM_ATENDIMENTO
    history = await service.get_events(ticket.id)
    assert {event.event_type for event in history.items} == {
        "ticket_created", "analysis_completed", "status_changed", "ticket_updated"
    }

    async def fail_add(session, events):
        raise RuntimeError("injected status-event failure")

    monkeypatch.setattr(service.event_records, "add_many", fail_add)
    with pytest.raises(RuntimeError):
        await service.update_status(
            ticket.id,
            TicketStatusUpdate(status=TicketStatus.RESOLVIDO, actor="qa"),
        )
    assert (await service.get_ticket(ticket.id)).status == TicketStatus.EM_ATENDIMENTO
    with pytest.raises(InvalidStatusTransitionError):
        await service.update_status(
            ticket.id, TicketStatusUpdate(status=TicketStatus.NOVO, actor="qa")
        )


@pytest.mark.anyio
async def test_filters_pagination_and_chronological_event_order(postgres_session_factory):
    service = service_for(postgres_session_factory)
    await service.analyze(request(), "filter-001")
    await service.analyze(request("Um elogio sintético."), "filter-002")
    matching = await service.list_tickets(
        TicketCategory.ELOGIO,
        None,
        None,
        limit=10,
        offset=0,
        department=TicketDepartment.LOGISTICA,
        query="elogio",
        sort="created_at_asc",
    )
    literal_wildcard = await service.list_tickets(
        None, None, None, limit=10, offset=0, query="%"
    )
    page = await service.list_tickets(None, None, None, limit=1, offset=0)
    assert matching.total == 1 and matching.items[0].category == TicketCategory.ELOGIO
    assert literal_wildcard.total == 0
    assert page.total == 2 and len(page.items) == 1
    events = await service.get_events(matching.items[0].id)
    assert [event.event_type for event in events.items] == [
        "ticket_created", "analysis_completed"
    ]


@pytest.mark.anyio
async def test_dashboard_metrics_aggregate_in_postgresql_without_loading_all_tickets(
    postgres_session_factory,
):
    service = service_for(postgres_session_factory)
    await service.analyze(request(), "dashboard-001")
    await service.analyze(request("Um elogio sintético."), "dashboard-002")
    await service.update_status(
        (await service.list_tickets(None, None, None, 10, 0)).items[0].id,
        TicketStatusUpdate(status=TicketStatus.EM_ATENDIMENTO, actor="qa"),
    )
    metrics = await service.dashboard_metrics()
    assert metrics["total"] == 2
    assert metrics["by_status"][TicketStatus.NOVO] == 1
    assert metrics["by_status"][TicketStatus.EM_ATENDIMENTO] == 1
    assert metrics["by_department"][TicketDepartment.LOGISTICA] == 2
    assert metrics["by_priority"][TicketPriority.MEDIA] == 2
    assert len(metrics["recent"]) == 2


@pytest.mark.anyio
async def test_missing_ticket_returns_not_found(postgres_session_factory):
    with pytest.raises(TicketNotFoundError):
        await service_for(postgres_session_factory).get_ticket(
            uuid4()
        )
