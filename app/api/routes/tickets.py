"""Endpoints de atendimento."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query

from app.api.dependencies import TicketOperations, get_ticket_operations
from app.core.security import require_api_key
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

router = APIRouter(
    prefix="/api/v1/tickets",
    tags=["tickets"],
    dependencies=[Depends(require_api_key)],
)
Operations = Annotated[TicketOperations, Depends(get_ticket_operations)]


@router.post("/analyze", response_model=TicketResponse, status_code=201)
async def analyze_ticket(
    request: TicketRequest,
    operations: Operations,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=1, max_length=200)
    ] = None,
) -> TicketResponse:
    return await operations.analyze(request, idempotency_key)


@router.get("", response_model=TicketListResponse)
async def list_tickets(
    operations: Operations,
    category: TicketCategory | None = None,
    priority: TicketPriority | None = None,
    status: TicketStatus | None = None,
    department: TicketDepartment | None = None,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    sort: Annotated[str, Query(pattern="^created_at_(asc|desc)$")] = "created_at_desc",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> TicketListResponse:
    query = q.strip() if q is not None else None
    if query == "":
        query = None
    return await operations.list_tickets(
        category, priority, status, limit, offset,
        department=department, query=query, sort=sort,
    )


@router.get("/{ticket_id}", response_model=TicketResponse)
async def get_ticket(ticket_id: UUID, operations: Operations) -> TicketResponse:
    return await operations.get_ticket(ticket_id)


@router.patch("/{ticket_id}/status", response_model=TicketResponse)
async def update_ticket_status(
    ticket_id: UUID, update: TicketStatusUpdate, operations: Operations
) -> TicketResponse:
    return await operations.update_status(ticket_id, update)


@router.get("/{ticket_id}/events", response_model=TicketEventResponse)
async def get_ticket_events(
    ticket_id: UUID, operations: Operations
) -> TicketEventResponse:
    return await operations.get_events(ticket_id)
