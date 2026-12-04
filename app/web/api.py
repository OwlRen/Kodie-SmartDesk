"""Endpoints JSON protegidos usados apenas pelo frontend administrativo."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from time import perf_counter
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from httpx import AsyncClient, RequestError, Timeout, TimeoutException

from app.api.dependencies import TicketOperations, get_ticket_operations
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.schemas.ticket import (
    TicketCategory,
    TicketDepartment,
    TicketPriority,
    TicketRequest,
    TicketStatus,
    TicketStatusUpdate,
)
from app.web.auth import (
    OperatorSession,
    require_csrf,
    require_web_session,
    rotate_operation,
)
from app.web.contracts import StatusChangeRequest, WebhookTicketResult

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/dashboard/api",
    tags=["web"],
    include_in_schema=False,
    dependencies=[Depends(require_web_session)],
)
Operations = Annotated[TicketOperations, Depends(get_ticket_operations)]
Operator = Annotated[OperatorSession, Depends(require_web_session)]


async def require_csrf_dependency(
    request: Request, session: Operator
) -> None:
    await require_csrf(request, session)


def _json_response(value, status_code: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=jsonable_encoder(value))


@router.get("/dashboard")
async def dashboard_data(operations: Operations):
    return _json_response(await operations.dashboard_metrics())


@router.get("/tickets")
async def list_ticket_data(
    operations: Operations,
    category: TicketCategory | None = None,
    priority: TicketPriority | None = None,
    status: TicketStatus | None = None,
    department: TicketDepartment | None = None,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    sort: Annotated[str, Query(pattern="^created_at_(asc|desc)$")] = "created_at_desc",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    query = q.strip() if q is not None else None
    if query == "":
        query = None
    result = await operations.list_tickets(
        category, priority, status, limit, offset,
        department=department, query=query, sort=sort,
    )
    return _json_response(result)


@router.get("/tickets/{ticket_id}")
async def ticket_data(ticket_id: UUID, operations: Operations):
    return _json_response(await operations.get_ticket(ticket_id))


@router.get("/tickets/{ticket_id}/events")
async def event_data(ticket_id: UUID, operations: Operations):
    return _json_response(await operations.get_events(ticket_id))


@router.patch(
    "/tickets/{ticket_id}/status",
    dependencies=[Depends(require_csrf_dependency)],
)
async def update_ticket_status(
    ticket_id: UUID,
    change: StatusChangeRequest,
    session: Operator,
    operations: Operations,
):
    update = TicketStatusUpdate(
        status=change.status,
        actor=session.username,
        description=change.description,
    )
    result = await operations.update_status(ticket_id, update)
    return _json_response(result)


@router.post("/ticket-operation", dependencies=[Depends(require_csrf_dependency)])
async def begin_ticket_operation(session: Operator):
    return {"idempotency_key": rotate_operation(session)}


def _error_from_upstream(status: int, body: object) -> AppError:
    code = "webhook_error"
    if isinstance(body, dict):
        detail = body.get("error")
        if isinstance(detail, dict) and isinstance(detail.get("code"), str):
            candidate = detail["code"]
            if re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", candidate):
                code = candidate
    if status in {400, 422}:
        return AppError(code, "O webhook rejeitou os dados enviados. Confira os campos.", 422)
    if status == 409:
        return AppError(code, "A chave de idempotência já foi usada com outros dados.", 409)
    if status == 429:
        return AppError(code, "O serviço está recebendo muitas solicitações. Tente novamente.", 429)
    if status == 503:
        return AppError(code, "O serviço de análise está temporariamente indisponível.", 503)
    if status == 504:
        return AppError(
            code,
            "O tempo limite foi atingido. O resultado pode ser desconhecido; tente novamente com a mesma chave de idempotência.",
            504,
        )
    return AppError(code, "O serviço de análise não conseguiu concluir a solicitação.", 502)


async def _call_webhook(payload: TicketRequest, idempotency_key: str) -> WebhookTicketResult:
    settings = get_settings()
    if not settings.n8n_webhook_url or not settings.n8n_webhook_secret:
        raise AppError(
            "webhook_not_configured",
            "A integração de criação ainda não está configurada.",
            503,
        )
    timeout = Timeout(settings.n8n_webhook_timeout_seconds, connect=5.0)
    started = perf_counter()
    try:
        async with asyncio.timeout(settings.n8n_webhook_timeout_seconds):
            async with AsyncClient(
                timeout=timeout, follow_redirects=False, trust_env=False
            ) as client:
                response = await client.post(
                    settings.n8n_webhook_url,
                    headers={
                        "X-SmartDesk-Webhook-Key": settings.n8n_webhook_secret,
                        "Idempotency-Key": idempotency_key,
                    },
                    json=payload.model_dump(mode="json"),
                )
    except (TimeoutException, TimeoutError) as exc:
        logger.warning(
            "n8n webhook outcome=timeout duration_ms=%d",
            round((perf_counter() - started) * 1000),
        )
        raise AppError(
            "webhook_timeout",
            "O tempo limite foi atingido. O resultado pode ser desconhecido; tente novamente com a mesma chave de idempotência.",
            504,
        ) from exc
    except RequestError as exc:
        logger.warning(
            "n8n webhook outcome=connection_error error=%s duration_ms=%d",
            type(exc).__name__,
            round((perf_counter() - started) * 1000),
        )
        raise AppError(
            "webhook_unavailable",
            "Não foi possível conectar ao serviço de análise. Tente novamente com a mesma chave de idempotência.",
            503,
        ) from exc

    logger.info(
        "n8n webhook outcome=http_response status=%d duration_ms=%d",
        response.status_code,
        round((perf_counter() - started) * 1000),
    )
    try:
        body = response.json()
    except ValueError:
        body = None
    if not 200 <= response.status_code < 300:
        raise _error_from_upstream(response.status_code, body)
    try:
        return WebhookTicketResult.model_validate(body)
    except Exception as exc:
        raise AppError(
            "webhook_invalid_response",
            "O serviço retornou uma resposta inesperada. Consulte a lista antes de repetir a operação.",
            502,
        ) from exc


@router.post("/tickets", dependencies=[Depends(require_csrf_dependency)])
async def create_ticket_via_webhook(
    payload: TicketRequest,
    session: Operator,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    if not idempotency_key or len(idempotency_key) > 200:
        raise AppError("idempotency_key_required", "Inicie novamente a operação de criação.", 422)
    digest = hashlib.sha256(payload.model_dump_json().encode("utf-8")).hexdigest()
    async with session.operation_lock:
        if idempotency_key == session.completed_operation_id:
            if digest != session.completed_digest:
                raise AppError("idempotency_key_conflict", "Os dados diferem da operação concluída.", 409)
            return _json_response(session.completed_result, status_code=201)
        if idempotency_key != session.operation_id:
            raise AppError("idempotency_key_conflict", "Inicie uma nova operação de criação.", 409)
        if session.operation_digest is not None and digest != session.operation_digest:
            raise AppError(
                "idempotency_key_conflict",
                "Os dados foram alterados após uma tentativa. Inicie uma nova operação para usar outra chave.",
                409,
            )
        if session.operation_digest is None:
            session.operation_digest = digest

        result = await _call_webhook(payload, idempotency_key)
        result_body = result.model_dump(mode="json")
        session.completed_operation_id = idempotency_key
        session.completed_digest = digest
        session.completed_result = result_body
        rotate_operation(session)
        return _json_response(result_body, status_code=201)
