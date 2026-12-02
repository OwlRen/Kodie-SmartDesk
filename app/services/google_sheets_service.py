"""Persistência centralizada na Google Sheets API v4."""

import random
import socket
import threading
import time
from pathlib import Path
from typing import Any, Callable

import google_auth_httplib2
import httplib2
from google.auth.exceptions import GoogleAuthError
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.schemas.ticket import (
    TicketCategory,
    TicketEvent,
    TicketPriority,
    TicketResponse,
    TicketStatus,
)

TICKET_HEADERS = [
    "id", "customer_name", "customer_email", "original_message", "category",
    "priority", "department", "summary", "suggested_reply", "status",
    "created_at", "updated_at", "idempotency_key",
]
EVENT_HEADERS = [
    "event_id", "ticket_id", "event_type", "previous_value", "new_value",
    "description", "created_at", "actor",
]
SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
SPREADSHEET_TITLE = "SmartDesk AI — Atendimentos"


class GoogleSheetsError(AppError):
    """Erro de acesso/persistência sem detalhes internos ou credenciais."""


class GoogleSheetsNotConfiguredError(GoogleSheetsError):
    def __init__(self) -> None:
        super().__init__(
            "google_sheets_not_configured",
            "A conexão com Google Sheets não está configurada.",
            503,
        )


class GoogleSheetsSchemaError(GoogleSheetsError):
    def __init__(self, worksheet: str) -> None:
        super().__init__(
            "google_sheets_schema_mismatch",
            f"Os cabeçalhos da aba {worksheet} não correspondem ao formato esperado.",
            503,
        )


class GoogleSheetsService:
    """Operações de planilha. Leituras são varreduras e não têm índice transacional."""

    def __init__(
        self,
        settings: Settings | None = None,
        service: Any | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        random_value: Callable[[], float] = random.random,
    ) -> None:
        self.settings = settings or get_settings()
        self._service = service
        self._sleeper = sleeper
        self._random = random_value
        self._lock = threading.RLock()
        self._initialized = False

    def _build_service(self) -> Any:
        if self._service is not None:
            return self._service
        if not self.settings.google_sheets_spreadsheet_id:
            raise GoogleSheetsNotConfiguredError()
        credential_path = Path(self.settings.google_service_account_file)
        if not credential_path.is_file():
            raise GoogleSheetsNotConfiguredError()
        try:
            credentials = service_account.Credentials.from_service_account_file(
                str(credential_path), scopes=[SHEETS_SCOPE]
            )
            http = google_auth_httplib2.AuthorizedHttp(
                credentials,
                http=httplib2.Http(timeout=self.settings.google_sheets_timeout_seconds),
            )
            self._service = build(
                "sheets", "v4", http=http, cache_discovery=False
            )
        except (GoogleAuthError, ValueError, OSError, httplib2.HttpLib2Error) as exc:
            raise GoogleSheetsNotConfiguredError() from exc
        return self._service

    def _execute(self, request: Any, retry_safe: bool = True) -> Any:
        """Executa chamadas com retries limitados para falhas transitórias."""
        retries = self.settings.google_sheets_retries
        for attempt in range(retries + 1):
            try:
                with self._lock:
                    return request.execute()
            except HttpError as exc:
                status = getattr(exc.resp, "status", None)
                retryable = status == 429 or (
                    retry_safe and status in (500, 502, 503, 504)
                )
                if retryable and attempt < retries:
                    self._sleep(attempt)
                    continue
                raise GoogleSheetsError(
                    "google_sheets_request_failed",
                    "A solicitação ao Google Sheets falhou.",
                    503 if retryable or status in (401, 403, 404) else 502,
                ) from exc
            except (TimeoutError, socket.timeout, httplib2.HttpLib2Error, OSError) as exc:
                if retry_safe and attempt < retries:
                    self._sleep(attempt)
                    continue
                raise GoogleSheetsError(
                    "google_sheets_unavailable",
                    "O Google Sheets está temporariamente indisponível.",
                    503,
                ) from exc
        raise AssertionError("retry loop ended unexpectedly")

    def _sleep(self, attempt: int) -> None:
        delay = min(self.settings.google_sheets_backoff_seconds * (2**attempt), 8.0)
        self._sleeper(delay + self._random() * min(delay, 0.5))

    @staticmethod
    def _quoted_sheet(name: str) -> str:
        return "'" + name.replace("'", "''") + "'"

    def _metadata(self) -> dict[str, Any]:
        service = self._build_service()
        return self._execute(
            service.spreadsheets().get(
                spreadsheetId=self.settings.google_sheets_spreadsheet_id,
                fields="properties(title),sheets(properties(sheetId,title))",
            )
        )

    def health_check(self) -> bool:
        """Confirma acesso à planilha sem devolver IDs ou detalhes sensíveis."""
        with self._lock:
            self._metadata()
        return True

    def initialize(self) -> None:
        """Cria abas ausentes e cabeçalhos vazios; nunca limpa dados existentes."""
        with self._lock:
            if self._initialized:
                return
            metadata = self._metadata()
            title = metadata.get("properties", {}).get("title")
            if title and title != SPREADSHEET_TITLE:
                raise GoogleSheetsError(
                    "google_sheets_wrong_spreadsheet",
                    f"A planilha deve se chamar {SPREADSHEET_TITLE}.",
                    503,
                )

            existing = {
                sheet.get("properties", {}).get("title")
                for sheet in metadata.get("sheets", [])
            }
            missing = [
                name for name in (
                    self.settings.google_sheets_worksheet_tickets,
                    self.settings.google_sheets_worksheet_events,
                ) if name not in existing
            ]
            if missing:
                try:
                    body = {"requests": [{"addSheet": {"properties": {"title": name}}} for name in missing]}
                    self._execute(
                        self._build_service().spreadsheets().batchUpdate(
                            spreadsheetId=self.settings.google_sheets_spreadsheet_id,
                            body=body,
                        )
                    )
                except GoogleSheetsError:
                    # Outra instância pode ter criado a aba entre a leitura e a escrita.
                    metadata = self._metadata()
                    existing = {
                        sheet.get("properties", {}).get("title")
                        for sheet in metadata.get("sheets", [])
                    }
                    if any(name not in existing for name in missing):
                        raise

            self._ensure_header(self.settings.google_sheets_worksheet_tickets, TICKET_HEADERS)
            self._ensure_header(self.settings.google_sheets_worksheet_events, EVENT_HEADERS)
            self._initialized = True

    def _ensure_header(self, worksheet: str, expected: list[str]) -> None:
        value_range = self._execute(
            self._build_service().spreadsheets().values().get(
                spreadsheetId=self.settings.google_sheets_spreadsheet_id,
                range=f"{self._quoted_sheet(worksheet)}!A1:{'M' if len(expected) == 13 else 'H'}1",
                valueRenderOption="UNFORMATTED_VALUE",
            )
        )
        rows = value_range.get("values", [])
        first_row = rows[0] if rows else []
        if not first_row:
            end_column = "M" if len(expected) == 13 else "H"
            self._execute(
                self._build_service().spreadsheets().values().update(
                    spreadsheetId=self.settings.google_sheets_spreadsheet_id,
                    range=f"{self._quoted_sheet(worksheet)}!A1:{end_column}1",
                    valueInputOption="RAW",
                    body={"values": [expected]},
                )
            )
        elif first_row != expected:
            raise GoogleSheetsSchemaError(worksheet)

    def _ensure_initialized(self) -> None:
        if not self._initialized:
            self.initialize()

    def _read_rows(self, worksheet: str, end_column: str) -> list[list[Any]]:
        self._ensure_initialized()
        data = self._execute(
            self._build_service().spreadsheets().values().get(
                spreadsheetId=self.settings.google_sheets_spreadsheet_id,
                range=f"{self._quoted_sheet(worksheet)}!A2:{end_column}",
                valueRenderOption="UNFORMATTED_VALUE",
            )
        )
        return data.get("values", [])

    @staticmethod
    def _ticket_from_row(row: list[Any]) -> TicketResponse:
        row = (row + [""] * len(TICKET_HEADERS))[: len(TICKET_HEADERS)]
        try:
            return TicketResponse.model_validate(dict(zip(TICKET_HEADERS, row)))
        except ValidationError as exc:
            raise GoogleSheetsError(
                "google_sheets_invalid_ticket",
                "A planilha contém uma linha de atendimento inválida.",
                503,
            ) from exc

    @staticmethod
    def _event_from_row(row: list[Any]) -> TicketEvent:
        row = (row + [""] * len(EVENT_HEADERS))[: len(EVENT_HEADERS)]
        try:
            return TicketEvent.model_validate(dict(zip(EVENT_HEADERS, row)))
        except ValidationError as exc:
            raise GoogleSheetsError(
                "google_sheets_invalid_event",
                "A planilha contém uma linha de histórico inválida.",
                503,
            ) from exc

    @staticmethod
    def _ticket_values(ticket: TicketResponse, idempotency_key: str | None) -> list[Any]:
        return [
            str(ticket.id), ticket.customer_name, str(ticket.customer_email),
            ticket.original_message, ticket.category.value, ticket.priority.value,
            ticket.department.value, ticket.summary, ticket.suggested_reply,
            ticket.status.value, ticket.created_at.isoformat(), ticket.updated_at.isoformat(),
            idempotency_key or "",
        ]

    @staticmethod
    def _event_values(event: TicketEvent) -> list[Any]:
        return [
            str(event.event_id), str(event.ticket_id), event.event_type,
            event.previous_value or "", event.new_value or "", event.description,
            event.created_at.isoformat(), event.actor,
        ]

    def create_ticket(self, ticket: TicketResponse, idempotency_key: str | None = None) -> None:
        self._ensure_initialized()
        self._execute(
            self._build_service().spreadsheets().values().append(
                spreadsheetId=self.settings.google_sheets_spreadsheet_id,
                range=f"{self._quoted_sheet(self.settings.google_sheets_worksheet_tickets)}!A:M",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [self._ticket_values(ticket, idempotency_key)]},
            ),
            retry_safe=False,
        )

    def get_ticket(self, ticket_id: Any) -> TicketResponse | None:
        for row in self._read_rows(self.settings.google_sheets_worksheet_tickets, "M"):
            if row and str(row[0]) == str(ticket_id):
                return self._ticket_from_row(row)
        return None

    def find_by_idempotency_key(self, key: str) -> TicketResponse | None:
        for row in self._read_rows(self.settings.google_sheets_worksheet_tickets, "M"):
            if len(row) > 12 and str(row[12]) == key:
                return self._ticket_from_row(row)
        return None

    def list_tickets(
        self,
        category: TicketCategory | None = None,
        priority: TicketPriority | None = None,
        status: TicketStatus | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[TicketResponse], int]:
        tickets = [
            self._ticket_from_row(row)
            for row in self._read_rows(self.settings.google_sheets_worksheet_tickets, "M")
            if row and row[0]
        ]
        filtered = [
            ticket for ticket in tickets
            if (category is None or ticket.category == category)
            and (priority is None or ticket.priority == priority)
            and (status is None or ticket.status == status)
        ]
        return filtered[offset : offset + limit], len(filtered)

    def update_ticket_status(
        self, ticket_id: Any, status: TicketStatus, updated_at: Any
    ) -> bool:
        self._ensure_initialized()
        rows = self._read_rows(self.settings.google_sheets_worksheet_tickets, "M")
        for row_number, row in enumerate(rows, start=2):
            if row and str(row[0]) == str(ticket_id):
                self._execute(
                    self._build_service().spreadsheets().values().batchUpdate(
                        spreadsheetId=self.settings.google_sheets_spreadsheet_id,
                        body={
                            "valueInputOption": "RAW",
                            "data": [
                                {
                                    "range": f"{self._quoted_sheet(self.settings.google_sheets_worksheet_tickets)}!J{row_number}",
                                    "values": [[status.value]],
                                },
                                {
                                    "range": f"{self._quoted_sheet(self.settings.google_sheets_worksheet_tickets)}!L{row_number}",
                                    "values": [[updated_at.isoformat()]],
                                },
                            ],
                        },
                    )
                )
                return True
        return False

    def append_events(self, events: list[TicketEvent]) -> None:
        if not events:
            return
        self._ensure_initialized()
        self._execute(
            self._build_service().spreadsheets().values().append(
                spreadsheetId=self.settings.google_sheets_spreadsheet_id,
                range=f"{self._quoted_sheet(self.settings.google_sheets_worksheet_events)}!A:H",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [self._event_values(event) for event in events]},
            ),
            retry_safe=False,
        )

    def list_events(self, ticket_id: Any) -> list[TicketEvent]:
        events = [
            self._event_from_row(row)
            for row in self._read_rows(self.settings.google_sheets_worksheet_events, "H")
            if row and len(row) > 1 and str(row[1]) == str(ticket_id)
        ]
        return events
