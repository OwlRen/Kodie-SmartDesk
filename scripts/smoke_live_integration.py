"""Run one synthetic, non-destructive n8n→Gemini→PostgreSQL smoke test."""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
from time import perf_counter
from uuid import UUID

import httpx
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models.event import EventRecord
from app.models.ticket import TicketRecord

PAYLOAD = {
    "customer_name": "QA Sintético Etapa 5",
    "customer_email": "qa-etapa5@example.com",
    "message": "Não consigo acessar minha conta. Já redefini a senha, mas ainda recebo uma mensagem de erro.",
}


async def execute() -> dict:
    settings = get_settings()
    required = (
        settings.gemini_api_key,
        settings.n8n_api_key,
        settings.n8n_webhook_secret,
        settings.n8n_webhook_url,
    )
    if not all(required):
        return {"result": "not_run", "reason": "required integrations are not configured"}

    key = f"stage5-qa-{secrets.token_urlsafe(24)}"
    headers = {
        "X-SmartDesk-Webhook-Key": settings.n8n_webhook_secret,
        "Idempotency-Key": key,
    }
    started = perf_counter()
    async with httpx.AsyncClient(
        timeout=settings.n8n_webhook_timeout_seconds,
        follow_redirects=False,
        trust_env=False,
    ) as client:
        try:
            first = await client.post(settings.n8n_webhook_url, headers=headers, json=PAYLOAD)
        except httpx.RequestError as exc:
            return {"result": "failed", "stage": "first_webhook_call", "error_type": type(exc).__name__}
        first_ms = round((perf_counter() - started) * 1000)
        try:
            first_body = first.json()
        except ValueError:
            first_body = None
        if not first.is_success or not isinstance(first_body, dict) or not isinstance(first_body.get("id"), str):
            error = first_body.get("error", {}) if isinstance(first_body, dict) else {}
            return {
                "result": "failed",
                "stage": "first_webhook_call",
                "http_status": first.status_code,
                "error_code": error.get("code") if isinstance(error, dict) else None,
                "duration_ms": first_ms,
            }

        ticket_id = UUID(first_body["id"])
        factory = get_session_factory()
        async with factory() as session:
            before_replay_events = list(
                await session.scalars(
                    select(EventRecord.event_type)
                    .where(EventRecord.ticket_id == ticket_id)
                    .order_by(EventRecord.created_at, EventRecord.event_id)
                )
            )
        replay_started = perf_counter()
        try:
            replay = await client.post(settings.n8n_webhook_url, headers=headers, json=PAYLOAD)
        except httpx.RequestError as exc:
            return {
                "result": "partial",
                "stage": "idempotency_replay",
                "ticket_id": str(ticket_id),
                "first_http_status": first.status_code,
                "replay_error_type": type(exc).__name__,
            }
        replay_ms = round((perf_counter() - replay_started) * 1000)
        try:
            replay_body = replay.json()
        except ValueError:
            replay_body = None

    if not isinstance(replay_body, dict) or not replay.is_success:
        return {
            "result": "partial",
            "stage": "idempotency_replay",
            "ticket_id": str(ticket_id),
            "first_http_status": first.status_code,
            "replay_http_status": replay.status_code,
            "first_duration_ms": first_ms,
        }

    async with factory() as session:
        ticket = await session.scalar(select(TicketRecord).where(TicketRecord.id == ticket_id))
        event_types = list(
            await session.scalars(
                select(EventRecord.event_type)
                .where(EventRecord.ticket_id == ticket_id)
                .order_by(EventRecord.created_at, EventRecord.event_id)
            )
        )
        ticket_count = await session.scalar(
            select(func.count()).select_from(TicketRecord).where(TicketRecord.idempotency_key == key)
        )
        if ticket is None:
            return {"result": "failed", "stage": "persistence_check", "ticket_id": str(ticket_id)}
        status_before = ticket.status.value
        classification = {
            "category": ticket.category.value,
            "priority": ticket.priority.value,
            "department": ticket.department.value,
        }

    status_http = None
    if status_before == "novo":
        try:
            async with httpx.AsyncClient(timeout=15, trust_env=False) as status_client:
                status_response = await status_client.patch(
                    f"http://api:8000/api/v1/tickets/{ticket_id}/status",
                    headers={"X-API-Key": settings.n8n_api_key},
                    json={"status": "em_atendimento", "description": "Validação sintética Etapa 5."},
                )
            status_http = status_response.status_code
        except httpx.RequestError as exc:
            return {
                "result": "partial",
                "stage": "status_update",
                "ticket_id": str(ticket_id),
                "error_type": type(exc).__name__,
            }

    async with factory() as session:
        final_ticket = await session.scalar(select(TicketRecord).where(TicketRecord.id == ticket_id))
        final_events = list(
            await session.scalars(
                select(EventRecord.event_type)
                .where(EventRecord.ticket_id == ticket_id)
                .order_by(EventRecord.created_at, EventRecord.event_id)
            )
        )

    final_status = final_ticket.status.value if final_ticket else None
    return {
        "result": "passed" if (
            first.status_code == 201
            and replay.status_code == 201
            and replay_body.get("id") == str(ticket_id)
            and ticket_count == 1
            and before_replay_events == ["ticket_created", "analysis_completed"]
            and event_types == before_replay_events
            and (status_http in {None, 200})
            and final_status in {"novo", "em_atendimento"}
            and first_body.get("suggested_reply_is_for_human_review") is True
            and (status_before != "novo" or {"status_changed", "ticket_updated"}.issubset(final_events))
        ) else "failed",
        "ticket_id": str(ticket_id),
        "synthetic_data": True,
        "first_http_status": first.status_code,
        "replay_http_status": replay.status_code,
        "same_ticket_on_replay": replay_body.get("id") == str(ticket_id),
        "tickets_for_idempotency_key": ticket_count,
        "classification": classification,
        "first_call_ms": first_ms,
        "replay_ms": replay_ms,
        "events_after_replay": event_types,
        "events_before_replay": before_replay_events,
        "status_update_http_status": status_http,
        "status_before_update": status_before,
        "final_status": final_status,
        "final_events": final_events,
        "human_review_flag": first_body.get("suggested_reply_is_for_human_review"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="make one Gemini-backed production-webhook call and persist a synthetic QA ticket",
    )
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"result": "not_run", "planned_provider_calls": 1, "creates_synthetic_ticket": True}))
        return
    print(json.dumps(asyncio.run(execute()), ensure_ascii=False))


if __name__ == "__main__":
    main()
