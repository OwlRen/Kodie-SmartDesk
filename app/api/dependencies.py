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
)
from app.services.gemini_service import GeminiService
from app.services.google_sheets_service import GoogleSheetsService
from app.services.ticket_service import TicketService


class TicketOperations(Protocol):
    sheets: GoogleSheetsService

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
    ) -> TicketListResponse: ...

    async def get_ticket(self, ticket_id: UUID) -> TicketResponse: ...

    async def update_status(
        self, ticket_id: UUID, update: TicketStatusUpdate
    ) -> TicketResponse: ...

    async def get_events(self, ticket_id: UUID) -> TicketEventResponse: ...


@lru_cache
def _build_ticket_operations() -> TicketService:
    settings: Settings = get_settings()
    sheets = GoogleSheetsService(settings=settings)
    return TicketService(gemini=GeminiService(settings=settings), sheets=sheets)


async def get_ticket_operations() -> TicketOperations:
    """Retorna serviços compartilhados, sem acessar rede até a primeira operação."""
    return _build_ticket_operations()
