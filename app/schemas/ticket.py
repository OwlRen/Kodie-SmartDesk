"""Schemas e enums públicos da API."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class TicketCategory(StrEnum):
    DUVIDA = "duvida"
    RECLAMACAO = "reclamacao"
    SOLICITACAO = "solicitacao"
    ELOGIO = "elogio"
    OUTRO = "outro"


class TicketPriority(StrEnum):
    BAIXA = "baixa"
    MEDIA = "media"
    ALTA = "alta"
    CRITICA = "critica"


class TicketDepartment(StrEnum):
    FINANCEIRO = "financeiro"
    LOGISTICA = "logistica"
    SUPORTE = "suporte"
    COMERCIAL = "comercial"
    ATENDIMENTO = "atendimento"
    OUTRO = "outro"


class TicketStatus(StrEnum):
    NOVO = "novo"
    EM_ATENDIMENTO = "em_atendimento"
    RESOLVIDO = "resolvido"
    CANCELADO = "cancelado"


class TicketRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    customer_name: str = Field(min_length=1, max_length=120)
    customer_email: EmailStr
    message: str = Field(min_length=1, max_length=5000)

    @field_validator("customer_name", "message")
    @classmethod
    def reject_blank_strings(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("O campo não pode conter apenas espaços.")
        return value


class TicketAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: TicketCategory
    priority: TicketPriority
    department: TicketDepartment
    summary: str = Field(min_length=1, max_length=500)
    suggested_reply: str = Field(min_length=1, max_length=2000)


class TicketResponse(BaseModel):
    id: UUID
    customer_name: str
    customer_email: EmailStr
    original_message: str
    category: TicketCategory
    priority: TicketPriority
    department: TicketDepartment
    summary: str
    suggested_reply: str
    status: TicketStatus
    created_at: datetime
    updated_at: datetime


class TicketStatusUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    status: TicketStatus
    actor: str = Field(default="n8n", min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class TicketEvent(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    event_id: UUID
    ticket_id: UUID
    event_type: str = Field(min_length=1, max_length=80)
    previous_value: str | None = Field(default=None, max_length=500)
    new_value: str | None = Field(default=None, max_length=500)
    description: str = Field(min_length=1, max_length=1000)
    created_at: datetime
    actor: str = Field(min_length=1, max_length=120)


class TicketEventResponse(BaseModel):
    items: list[TicketEvent]
    total: int = Field(ge=0)


class TicketListResponse(BaseModel):
    items: list[TicketResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)


class HealthResponse(BaseModel):
    status: str
    components: dict[str, str]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
