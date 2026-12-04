"""Contratos específicos da camada web e do webhook publicado no n8n."""

from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID

from app.schemas.ticket import TicketCategory, TicketDepartment, TicketPriority, TicketStatus


class WebhookTicketResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: UUID
    category: TicketCategory
    priority: TicketPriority
    department: TicketDepartment
    summary: str = Field(min_length=1, max_length=500)
    suggested_reply: str = Field(min_length=1, max_length=2000)
    routing_destination: str = Field(min_length=1, max_length=120)
    suggested_reply_is_for_human_review: bool


class StatusChangeRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    status: TicketStatus
    description: str | None = Field(default=None, max_length=500)
