"""Modelo relacional de um atendimento."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, Index, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.schemas.ticket import (
    TicketCategory,
    TicketDepartment,
    TicketPriority,
    TicketStatus,
)


def _enum_values(enum_class):
    return [member.value for member in enum_class]


class TicketRecord(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        Index("ix_tickets_created_at_id", "created_at", "id"),
        UniqueConstraint("idempotency_key", name="uq_tickets_idempotency_key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_email: Mapped[str] = mapped_column(String(254), nullable=False)
    original_message: Mapped[str] = mapped_column(String(5000), nullable=False)
    category: Mapped[TicketCategory] = mapped_column(
        Enum(TicketCategory, name="ticket_category", values_callable=_enum_values),
        nullable=False,
        index=True,
    )
    priority: Mapped[TicketPriority] = mapped_column(
        Enum(TicketPriority, name="ticket_priority", values_callable=_enum_values),
        nullable=False,
        index=True,
    )
    department: Mapped[TicketDepartment] = mapped_column(
        Enum(TicketDepartment, name="ticket_department", values_callable=_enum_values),
        nullable=False,
        index=True,
    )
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    suggested_reply: Mapped[str] = mapped_column(String(2000), nullable=False)
    status: Mapped[TicketStatus] = mapped_column(
        Enum(TicketStatus, name="ticket_status", values_callable=_enum_values),
        nullable=False,
        default=TicketStatus.NOVO,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)

    events: Mapped[list["EventRecord"]] = relationship(
        back_populates="ticket", passive_deletes="all", order_by="EventRecord.created_at"
    )
