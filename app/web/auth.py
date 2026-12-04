"""Sessões opacas em memória para o painel de operador de processo único."""

from __future__ import annotations

import asyncio
import hmac
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qs

from argon2 import Type, extract_parameters
from argon2.exceptions import InvalidHash

from fastapi import HTTPException, Request

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError

SESSION_COOKIE = "smartdesk_operator_session"
LOGIN_WINDOW_SECONDS = 900
LOGIN_MAX_ATTEMPTS = 5
MAX_IN_MEMORY_SESSIONS = 5000


@dataclass
class OperatorSession:
    token: str
    csrf_token: str
    expires_at: float
    username: str = ""
    authenticated: bool = False
    operation_id: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    operation_digest: str | None = None
    completed_operation_id: str | None = None
    completed_digest: str | None = None
    completed_result: dict | None = None
    operation_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


_sessions: dict[str, OperatorSession] = {}
_login_attempts: dict[str, list[float]] = {}


def auth_is_configured(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    if not settings.smartdesk_operator_username or not settings.smartdesk_operator_password_hash:
        return False
    try:
        return extract_parameters(settings.smartdesk_operator_password_hash).type is Type.ID
    except (InvalidHash, TypeError, ValueError):
        return False


def _prune(now: float) -> None:
    for token, session in list(_sessions.items()):
        if session.expires_at <= now:
            _sessions.pop(token, None)
    for address, attempts in list(_login_attempts.items()):
        current = [at for at in attempts if now - at < LOGIN_WINDOW_SECONDS]
        if current:
            _login_attempts[address] = current
        else:
            _login_attempts.pop(address, None)


def new_session(settings: Settings | None = None, *, authenticated=False, username="") -> OperatorSession:
    settings = settings or get_settings()
    now = time.monotonic()
    _prune(now)
    if len(_sessions) >= MAX_IN_MEMORY_SESSIONS:
        oldest_token = min(_sessions, key=lambda key: _sessions[key].expires_at)
        _sessions.pop(oldest_token, None)
    token = secrets.token_urlsafe(32)
    session = OperatorSession(
        token=token,
        csrf_token=secrets.token_urlsafe(32),
        expires_at=now + settings.smartdesk_session_max_age_seconds,
        username=username,
        authenticated=authenticated,
    )
    _sessions[token] = session
    return session


def get_session(request: Request) -> OperatorSession | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    now = time.monotonic()
    _prune(now)
    session = _sessions.get(token)
    if session is None or session.expires_at <= now:
        _sessions.pop(token, None)
        return None
    return session


def revoke_session(session: OperatorSession | None) -> None:
    if session:
        _sessions.pop(session.token, None)


def rotate_operation(session: OperatorSession) -> str:
    session.operation_id = secrets.token_urlsafe(32)
    session.operation_digest = None
    return session.operation_id


def login_is_limited(address: str) -> tuple[bool, int]:
    now = time.monotonic()
    _prune(now)
    attempts = _login_attempts.get(address, [])
    if len(attempts) < LOGIN_MAX_ATTEMPTS:
        return False, 0
    retry_after = max(1, int(LOGIN_WINDOW_SECONDS - (now - attempts[0])))
    return True, retry_after


def record_login_failure(address: str) -> None:
    now = time.monotonic()
    _prune(now)
    _login_attempts.setdefault(address, []).append(now)


def clear_login_failures(address: str) -> None:
    _login_attempts.pop(address, None)


def csrf_matches(session: OperatorSession, candidate: str | None) -> bool:
    return bool(candidate) and hmac.compare_digest(session.csrf_token, candidate)


async def require_web_session(request: Request) -> OperatorSession:
    session = get_session(request)
    if session is None or not session.authenticated:
        if request.url.path.startswith("/dashboard/api/"):
            raise AppError("authentication_required", "Sessão expirada. Entre novamente.", 401)
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return session


async def require_csrf(request: Request, session: OperatorSession) -> bool:
    candidate = request.headers.get("X-CSRF-Token")
    if candidate is None and request.headers.get("content-type", "").startswith(
        "application/x-www-form-urlencoded"
    ):
        form = await parse_urlencoded_form(request)
        candidate = form.get("csrf_token", "")
    if not csrf_matches(session, candidate):
        raise AppError("csrf_invalid", "Token CSRF inválido ou ausente.", 403)
    return True


async def parse_urlencoded_form(request: Request) -> dict[str, str]:
    """Lê apenas formulários pequenos urlencoded, sem multipart ou parser extra."""
    body = await request.body()
    if len(body) > 8192:
        raise AppError("form_too_large", "O formulário excede o tamanho permitido.", 413)
    try:
        parsed = parse_qs(body.decode("utf-8"), keep_blank_values=True, max_num_fields=12)
    except (UnicodeDecodeError, ValueError) as exc:
        raise AppError("invalid_form", "O formulário enviado é inválido.", 400) from exc
    return {key: values[-1] for key, values in parsed.items() if values}


def set_session_cookie(response, session: OperatorSession, request: Request) -> None:
    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        session.token,
        max_age=settings.smartdesk_session_max_age_seconds,
        httponly=True,
        secure=settings.smartdesk_cookie_secure or request.url.scheme == "https",
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response, request: Request) -> None:
    settings = get_settings()
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        httponly=True,
        secure=settings.smartdesk_cookie_secure or request.url.scheme == "https",
        samesite="lax",
    )


def reset_auth_state() -> None:
    """Limpa estado em memória usado pelos testes automatizados."""
    _sessions.clear()
    _login_attempts.clear()
