"""Coordenação de análise, persistência, idempotência e status de tickets."""

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.core.async_utils import run_blocking
from app.core.exceptions import AppError
from app.schemas.ticket import (
    TicketCategory,
    TicketListResponse,
    TicketPriority,
    TicketRequest,
    TicketResponse,
    TicketStatus,
    TicketStatusUpdate,
    TicketEventResponse,
)
from app.services.event_service import EventService
from app.services.gemini_service import GeminiService
from app.services.google_sheets_service import GoogleSheetsService

ALLOWED_TRANSITIONS = {
    TicketStatus.NOVO: {TicketStatus.EM_ATENDIMENTO, TicketStatus.CANCELADO},
    TicketStatus.EM_ATENDIMENTO: {TicketStatus.RESOLVIDO, TicketStatus.CANCELADO},
    TicketStatus.RESOLVIDO: set(),
    TicketStatus.CANCELADO: set(),
}


class TicketNotFoundError(AppError):
    def __init__(self) -> None:
        super().__init__("ticket_not_found", "Atendimento não encontrado.", 404)


class InvalidStatusTransitionError(AppError):
    def __init__(self, previous: TicketStatus, requested: TicketStatus) -> None:
        super().__init__(
            "invalid_status_transition",
            f"Não é permitido alterar o status de {previous.value} para {requested.value}.",
            409,
        )


class PartialTicketUpdateError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "partial_ticket_update",
            "A atualização parcial falhou e não foi possível confirmar a recuperação.",
            503,
        )


class TicketService:
    def __init__(
        self,
        gemini: GeminiService,
        sheets: GoogleSheetsService,
        events: EventService | None = None,
    ) -> None:
        self.gemini = gemini
        self.sheets = sheets
        self.events = events or EventService(sheets)
        self._lock_guard = asyncio.Lock()
        self._operation_locks: dict[str, asyncio.Lock] = {}

    async def _operation_lock(self, key: str) -> asyncio.Lock:
        async with self._lock_guard:
            return self._operation_locks.setdefault(key, asyncio.Lock())

    async def analyze(
        self, request: TicketRequest, idempotency_key: str | None
    ) -> TicketResponse:
        if idempotency_key:
            lock = await self._operation_lock(f"idempotency:{idempotency_key}")
            async with lock:
                existing = await run_blocking(
                    self.sheets.find_by_idempotency_key, idempotency_key
                )
                if existing is not None:
                    await run_blocking(self.events.ensure_creation_events, existing)
                    return existing
                return await self._analyze_and_persist(request, idempotency_key)
        return await self._analyze_and_persist(request, None)

    async def _analyze_and_persist(
        self, request: TicketRequest, idempotency_key: str | None
    ) -> TicketResponse:
        analysis = await self.gemini.classify(request.message)
        now = datetime.now(UTC)
        ticket = TicketResponse(
            id=uuid4(),
            customer_name=request.customer_name,
            customer_email=request.customer_email,
            original_message=request.message,
            category=analysis.category,
            priority=analysis.priority,
            department=analysis.department,
            summary=analysis.summary,
            suggested_reply=analysis.suggested_reply,
            status=TicketStatus.NOVO,
            created_at=now,
            updated_at=now,
        )
        await run_blocking(self.sheets.create_ticket, ticket, idempotency_key)
        # Não retornar sucesso se a persistência do histórico obrigatório falhar.
        await run_blocking(self.events.ensure_creation_events, ticket)
        return ticket

    async def list_tickets(
        self,
        category: TicketCategory | None,
        priority: TicketPriority | None,
        status: TicketStatus | None,
        limit: int,
        offset: int,
    ) -> TicketListResponse:
        tickets, total = await run_blocking(
            self.sheets.list_tickets, category, priority, status, limit, offset
        )
        return TicketListResponse(items=tickets, total=total, limit=limit, offset=offset)

    async def get_ticket(self, ticket_id: UUID) -> TicketResponse:
        ticket = await run_blocking(self.sheets.get_ticket, ticket_id)
        if ticket is None:
            raise TicketNotFoundError()
        return ticket

    async def update_status(
        self, ticket_id: UUID, update: TicketStatusUpdate
    ) -> TicketResponse:
        lock = await self._operation_lock(f"ticket:{ticket_id}")
        async with lock:
            current = await self.get_ticket(ticket_id)
            if current.status == update.status:
                return current
            if update.status not in ALLOWED_TRANSITIONS[current.status]:
                raise InvalidStatusTransitionError(current.status, update.status)

            updated_at = datetime.now(UTC)
            changed = await run_blocking(
                self.sheets.update_ticket_status, ticket_id, update.status, updated_at
            )
            if not changed:
                raise TicketNotFoundError()
            updated = current.model_copy(update={"status": update.status, "updated_at": updated_at})
            try:
                await run_blocking(
                    self.events.record_status_change,
                    updated,
                    current.status.value,
                    update.status.value,
                    update.actor,
                    update.description,
                )
            except Exception as event_error:
                try:
                    persisted_events = await run_blocking(
                        self.events.list_for_ticket, ticket_id
                    )
                except Exception:
                    persisted_events = []
                confirms_update = {
                    event.event_type
                    for event in persisted_events
                    if event.created_at == updated_at
                    and event.actor == update.actor
                    and event.previous_value == current.status.value
                    and event.new_value == update.status.value
                }
                if {"status_changed", "ticket_updated"}.issubset(confirms_update):
                    # A resposta do append pode ter se perdido depois da gravação.
                    return updated
                try:
                    rolled_back = await run_blocking(
                        self.sheets.update_ticket_status,
                        ticket_id,
                        current.status,
                        current.updated_at,
                    )
                except Exception as rollback_error:
                    raise PartialTicketUpdateError() from rollback_error
                if not rolled_back:
                    raise PartialTicketUpdateError() from event_error
                raise AppError(
                    "event_persistence_failed",
                    "O histórico não foi confirmado; a alteração foi revertida.",
                    503,
                ) from event_error
            return updated

    async def get_events(self, ticket_id: UUID) -> TicketEventResponse:
        await self.get_ticket(ticket_id)
        items = await run_blocking(self.events.list_for_ticket, ticket_id)
        return TicketEventResponse(items=items, total=len(items))
