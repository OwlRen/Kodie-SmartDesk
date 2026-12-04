"""Coordena análise, transações PostgreSQL, idempotência e status de tickets."""

import logging
from datetime import UTC, datetime
from time import perf_counter
from typing import Awaitable, Callable, TypeVar
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import AppError
from app.models.ticket import TicketRecord
from app.repositories.event_repository import EventRepository
from app.repositories.ticket_repository import TicketRepository
from app.schemas.ticket import (
    TicketCategory,
    TicketDepartment,
    TicketEventResponse,
    TicketListResponse,
    TicketPriority,
    TicketRequest,
    TicketResponse,
    TicketStatus,
    TicketStatusUpdate,
)
from app.services.event_service import EventService
from app.services.gemini_service import GeminiService

logger = logging.getLogger(__name__)
T = TypeVar("T")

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


class IdempotencyConflictError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "idempotency_key_conflict",
            "A chave de idempotência já foi utilizada com outro conteúdo.",
            409,
        )


class DatabaseUnavailableError(AppError):
    def __init__(self) -> None:
        super().__init__("database_unavailable", "O banco de dados está indisponível.", 503)


class DatabaseTimeoutError(AppError):
    def __init__(self) -> None:
        super().__init__("database_timeout", "A operação no banco excedeu o tempo limite.", 504)


def _database_error(exc: SQLAlchemyError) -> AppError:
    original = getattr(exc, "orig", None)
    sqlstate = getattr(original, "sqlstate", None)
    if sqlstate in {"57014", "55P03"}:
        return DatabaseTimeoutError()
    return DatabaseUnavailableError()


class TicketService:
    def __init__(
        self,
        gemini: GeminiService,
        session_factory: async_sessionmaker[AsyncSession],
        events: EventService | None = None,
        tickets_repository: TicketRepository | None = None,
        events_repository: EventRepository | None = None,
    ) -> None:
        self.gemini = gemini
        self.session_factory = session_factory
        self.events = events or EventService()
        self.tickets = tickets_repository or TicketRepository()
        self.event_records = events_repository or EventRepository()

    async def _database_call(self, operation: str, call: Callable[[], Awaitable[T]]) -> T:
        started_at = perf_counter()
        try:
            result = await call()
        except SQLAlchemyError as exc:
            duration_ms = round((perf_counter() - started_at) * 1000)
            logger.warning(
                "PostgreSQL operation=%s outcome=failure duration_ms=%d error=%s",
                operation,
                duration_ms,
                type(exc).__name__,
            )
            raise _database_error(exc) from exc
        logger.info(
            "PostgreSQL operation=%s outcome=success duration_ms=%d",
            operation,
            round((perf_counter() - started_at) * 1000),
        )
        return result

    @staticmethod
    def _request_matches(ticket: TicketResponse, request: TicketRequest) -> bool:
        return (
            ticket.customer_name == request.customer_name
            and str(ticket.customer_email).casefold() == str(request.customer_email).casefold()
            and ticket.original_message == request.message
        )

    async def _find_by_idempotency_key(self, key: str) -> TicketResponse | None:
        async def operation():
            async with self.session_factory() as session:
                return await self.tickets.get_by_idempotency_key(session, key)

        return await self._database_call("find_by_idempotency_key", operation)

    async def _existing_or_conflict(
        self, key: str, request: TicketRequest
    ) -> TicketResponse:
        existing = await self._find_by_idempotency_key(key)
        if existing is None:
            raise DatabaseUnavailableError()
        if not self._request_matches(existing, request):
            raise IdempotencyConflictError()
        return existing

    async def analyze(
        self, request: TicketRequest, idempotency_key: str | None
    ) -> TicketResponse:
        if idempotency_key is not None:
            existing = await self._find_by_idempotency_key(idempotency_key)
            if existing is not None:
                if not self._request_matches(existing, request):
                    raise IdempotencyConflictError()
                return existing

        # No database transaction/session is held while Gemini is processing.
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
        stored_key = idempotency_key or str(uuid4())
        started_at = perf_counter()
        try:
            async with self.session_factory() as session:
                async with session.begin():
                    await self.tickets.add(session, ticket, request, stored_key)
                    await self.event_records.add_many(
                        session, self.events.creation_events(ticket)
                    )
                    await session.flush()
        except IntegrityError as exc:
            if idempotency_key is not None:
                existing = await self._existing_or_conflict(idempotency_key, request)
                logger.info(
                    "PostgreSQL operation=create_ticket outcome=idempotency_race duration_ms=%d",
                    round((perf_counter() - started_at) * 1000),
                )
                return existing
            logger.warning(
                "PostgreSQL operation=create_ticket outcome=failure duration_ms=%d error=%s",
                round((perf_counter() - started_at) * 1000),
                type(exc).__name__,
            )
            raise _database_error(exc) from exc
        except SQLAlchemyError as exc:
            logger.warning(
                "PostgreSQL operation=create_ticket outcome=failure duration_ms=%d error=%s",
                round((perf_counter() - started_at) * 1000),
                type(exc).__name__,
            )
            raise _database_error(exc) from exc
        logger.info(
            "PostgreSQL operation=create_ticket outcome=success duration_ms=%d",
            round((perf_counter() - started_at) * 1000),
        )
        return ticket

    async def list_tickets(
        self,
        category: TicketCategory | None,
        priority: TicketPriority | None,
        status: TicketStatus | None,
        limit: int,
        offset: int,
        department: TicketDepartment | None = None,
        query: str | None = None,
        sort: str = "created_at_desc",
    ) -> TicketListResponse:
        async def operation():
            async with self.session_factory() as session:
                return await self.tickets.list(
                    session, category, priority, status, limit, offset,
                    department, query, sort,
                )

        tickets, total = await self._database_call("list_tickets", operation)
        return TicketListResponse(items=tickets, total=total, limit=limit, offset=offset)

    async def dashboard_metrics(self) -> dict:
        async def operation():
            async with self.session_factory() as session:
                return await self.tickets.dashboard_metrics(session)

        return await self._database_call("dashboard_metrics", operation)

    async def get_ticket(self, ticket_id: UUID) -> TicketResponse:
        async def operation():
            async with self.session_factory() as session:
                return await self.tickets.get(session, ticket_id)

        ticket = await self._database_call("get_ticket", operation)
        if ticket is None:
            raise TicketNotFoundError()
        return ticket

    async def update_status(
        self, ticket_id: UUID, update: TicketStatusUpdate
    ) -> TicketResponse:
        started_at = perf_counter()
        try:
            async with self.session_factory() as session:
                async with session.begin():
                    record: TicketRecord | None = await self.tickets.get_record(
                        session, ticket_id, for_update=True
                    )
                    if record is None:
                        raise TicketNotFoundError()
                    current = self.tickets.to_schema(record)
                    if current.status == update.status:
                        return current
                    if update.status not in ALLOWED_TRANSITIONS[current.status]:
                        raise InvalidStatusTransitionError(current.status, update.status)

                    updated_at = datetime.now(UTC)
                    updated = await self.tickets.update_status(
                        record, update.status, updated_at
                    )
                    await self.event_records.add_many(
                        session,
                        self.events.status_change_events(
                            updated,
                            current.status.value,
                            update.status.value,
                            update.actor,
                            update.description,
                        ),
                    )
                    await session.flush()
        except AppError:
            raise
        except SQLAlchemyError as exc:
            logger.warning(
                "PostgreSQL operation=update_status outcome=failure duration_ms=%d error=%s",
                round((perf_counter() - started_at) * 1000),
                type(exc).__name__,
            )
            raise _database_error(exc) from exc
        logger.info(
            "PostgreSQL operation=update_status outcome=success duration_ms=%d",
            round((perf_counter() - started_at) * 1000),
        )
        return updated

    async def get_events(self, ticket_id: UUID) -> TicketEventResponse:
        await self.get_ticket(ticket_id)

        async def operation():
            async with self.session_factory() as session:
                return await self.event_records.list_for_ticket(session, ticket_id)

        items = await self._database_call("list_ticket_events", operation)
        return TicketEventResponse(items=items, total=len(items))

    async def health_check(self) -> bool:
        async def operation():
            async with self.session_factory() as session:
                await session.execute(text("SELECT 1"))
                return True

        return await self._database_call("health_check", operation)
