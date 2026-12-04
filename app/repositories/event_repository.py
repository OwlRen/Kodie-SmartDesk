"""Operações SQL para o histórico de auditoria."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import EventRecord
from app.schemas.ticket import TicketEvent


class EventRepository:
    @staticmethod
    def to_schema(record: EventRecord) -> TicketEvent:
        return TicketEvent.model_validate(record, from_attributes=True)

    async def add_many(self, session: AsyncSession, events: list[TicketEvent]) -> None:
        session.add_all(
            [
                EventRecord(
                    event_id=event.event_id,
                    ticket_id=event.ticket_id,
                    event_type=event.event_type,
                    previous_value=event.previous_value,
                    new_value=event.new_value,
                    description=event.description,
                    created_at=event.created_at,
                    actor=event.actor,
                )
                for event in events
            ]
        )

    async def list_for_ticket(self, session: AsyncSession, ticket_id: UUID):
        result = await session.scalars(
            select(EventRecord)
            .where(EventRecord.ticket_id == ticket_id)
            .order_by(EventRecord.created_at, EventRecord.event_id)
        )
        return [self.to_schema(event) for event in result.all()]
