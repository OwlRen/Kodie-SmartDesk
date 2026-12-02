"""Criação e consulta de eventos de auditoria."""

from datetime import datetime
from uuid import UUID, uuid4

from app.schemas.ticket import TicketEvent, TicketResponse
from app.services.google_sheets_service import GoogleSheetsService


class EventService:
    def __init__(self, sheets: GoogleSheetsService) -> None:
        self._sheets = sheets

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

    def ensure_creation_events(self, ticket: TicketResponse, actor: str = "system") -> None:
        """Recupera eventos de criação ausentes após falha parcial/retry idempotente."""
        existing_types = {event.event_type for event in self._sheets.list_events(ticket.id)}
        missing: list[TicketEvent] = []
        if "ticket_created" not in existing_types:
            missing.append(
                self._event(
                    ticket.id,
                    "ticket_created",
                    "Atendimento criado.",
                    actor,
                    ticket.created_at,
                    new_value=ticket.status.value,
                )
            )
        if "analysis_completed" not in existing_types:
            missing.append(
                self._event(
                    ticket.id,
                    "analysis_completed",
                    "Classificação e resposta sugerida foram geradas.",
                    actor,
                    ticket.created_at,
                    new_value="completed",
                )
            )
        self._sheets.append_events(missing)

    def record_status_change(
        self,
        ticket: TicketResponse,
        previous_status: str,
        new_status: str,
        actor: str,
        description: str | None = None,
    ) -> None:
        event_time = ticket.updated_at
        note = description or f"Status alterado de {previous_status} para {new_status}."
        self._sheets.append_events(
            [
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
                    event_time,
                    previous_value=previous_status,
                    new_value=new_status,
                ),
            ]
        )

    def list_for_ticket(self, ticket_id: UUID) -> list[TicketEvent]:
        return self._sheets.list_events(ticket_id)
