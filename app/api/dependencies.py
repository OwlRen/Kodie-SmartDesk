"""Dependências substituíveis da API."""

from functools import lru_cache
from typing import Protocol
from uuid import UUID

from app.core.config import Settings, get_settings
from app.schemas.ticket import (
    TicketCategory,
    TicketEventResponse,
    TicketListResponse,
    TicketPriority,
    TicketRequest,
    TicketResponse,
    TicketStatus,
    TicketStatusUpdate,
    TicketDepartment,
)
from app.services.gemini_service import GeminiService
from app.db.session import get_session_factory
from app.services.ticket_service import TicketService


class TicketOperations(Protocol):
    async def analyze(
        self, request: TicketRequest, idempotency_key: str | None
    ) -> TicketResponse: ...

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
    ) -> TicketListResponse: ...

    async def dashboard_metrics(self) -> dict: ...

    async def get_ticket(self, ticket_id: UUID) -> TicketResponse: ...

    async def update_status(
        self, ticket_id: UUID, update: TicketStatusUpdate
    ) -> TicketResponse: ...

    async def get_events(self, ticket_id: UUID) -> TicketEventResponse: ...

    async def health_check(self) -> bool: ...


@lru_cache
def _build_ticket_operations() -> TicketService:
    settings: Settings = get_settings()
    return TicketService(
        gemini=GeminiService(settings=settings),
        session_factory=get_session_factory(),
    )


async def get_ticket_operations() -> TicketOperations:
    """Retorna serviços compartilhados, sem acessar rede até a primeira operação."""
    return _build_ticket_operations()
