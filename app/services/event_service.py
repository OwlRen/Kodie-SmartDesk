"""Criação de eventos de auditoria de tickets."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

from app.schemas.ticket import TicketEvent, TicketResponse


class EventService:
    @staticmethod
    def _event(
        ticket_id: UUID,
        event_type: str,
        description: str,
        actor: str,
        created_at: datetime,
        previous_value: str | None = None,
        new_value: str | None = None,
    ) -> TicketEvent:
        return TicketEvent(
            event_id=uuid4(),
            ticket_id=ticket_id,
            event_type=event_type,
            previous_value=previous_value,
            new_value=new_value,
            description=description,
            created_at=created_at,
            actor=actor,
        )

    def creation_events(self, ticket: TicketResponse, actor: str = "system") -> list[TicketEvent]:
        return [
            self._event(
                ticket.id,
                "ticket_created",
                "Atendimento criado.",
                actor,
                ticket.created_at,
                new_value=ticket.status.value,
            ),
            self._event(
                ticket.id,
                "analysis_completed",
                "Classificação e resposta sugerida foram geradas.",
                actor,
                ticket.created_at + timedelta(microseconds=1),
                new_value="completed",
            ),
        ]

    def status_change_events(
        self,
        ticket: TicketResponse,
        previous_status: str,
        new_status: str,
        actor: str,
        description: str | None = None,
    ) -> list[TicketEvent]:
        event_time = ticket.updated_at
        note = description or f"Status alterado de {previous_status} para {new_status}."
        return [
            self._event(
                ticket.id,
                "status_changed",
                note,
                actor,
                event_time,
                previous_value=previous_status,
                new_value=new_status,
            ),
            self._event(
                ticket.id,
                "ticket_updated",
                "Dados do atendimento atualizados: status.",
                actor,
                event_time + timedelta(microseconds=1),
                previous_value=previous_status,
                new_value=new_status,
            ),
        ]
