"""Dependências substituíveis da API."""

from typing import Protocol
from uuid import UUID

from app.core.exceptions import ServiceUnavailableError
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
    ) -> TicketListResponse: ...

    async def get_ticket(self, ticket_id: UUID) -> TicketResponse: ...

    async def update_status(
        self, ticket_id: UUID, update: TicketStatusUpdate
    ) -> TicketResponse: ...

    async def get_events(self, ticket_id: UUID) -> TicketEventResponse: ...


async def get_ticket_operations() -> TicketOperations:
    """Ponto de integração que será ligado aos serviços nas etapas seguintes."""
    raise ServiceUnavailableError("Gemini e Google Sheets")
