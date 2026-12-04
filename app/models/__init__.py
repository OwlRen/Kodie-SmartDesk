"""Modelos persistidos no PostgreSQL."""

from app.models.event import EventRecord
from app.models.ticket import TicketRecord

__all__ = ["EventRecord", "TicketRecord"]
