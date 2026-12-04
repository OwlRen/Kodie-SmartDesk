"""Login e páginas HTML protegidas do painel SmartDesk AI."""

from __future__ import annotations

import hmac
from pathlib import Path
from uuid import UUID

from argon2.exceptions import Argon2Error, InvalidHash
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.api.dependencies import TicketOperations, get_ticket_operations
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.passwords import PASSWORD_HASHER
from app.schemas.ticket import TicketCategory, TicketDepartment, TicketPriority, TicketStatus
from app.web.auth import (
    OperatorSession,
    auth_is_configured,
    clear_login_failures,
    clear_session_cookie,
    get_session,
    login_is_limited,
    new_session,
    parse_urlencoded_form,
    record_login_failure,
    require_csrf,
    require_web_session,
    revoke_session,
    set_session_cookie,
)

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
login_router = APIRouter(tags=["web"], include_in_schema=False)
router = APIRouter(
    prefix="/dashboard",
    tags=["web"],
    include_in_schema=False,
    dependencies=[Depends(require_web_session)],
)
Operations = Depends(get_ticket_operations)


def _page(
    request: Request,
    template_name: str,
    *,
    status_code: int = 200,
    **context,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context={"request": request, **context},
        status_code=status_code,
    )


def _auth_context(session: OperatorSession) -> dict:
    return {
        "csrf_token": session.csrf_token,
        "operator_username": session.username,
        "operation_id": session.operation_id,
        "operation_has_pending_attempt": session.operation_digest is not None,
    }


@login_router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    existing = get_session(request)
    if existing and existing.authenticated:
        return RedirectResponse("/dashboard", status_code=303)
    session = existing or new_session()
    configured = auth_is_configured()
    response = _page(
        request,
        "login.html",
        status_code=200 if configured else 503,
        csrf_token=session.csrf_token,
        auth_configured=configured,
        error=None,
    )
    set_session_cookie(response, session, request)
    return response


@login_router.post("/login", response_class=HTMLResponse)
async def login_submit(request: Request) -> HTMLResponse:
    session = get_session(request)
    if session is None or session.authenticated:
        session = new_session()
    form = await parse_urlencoded_form(request)
    await require_csrf(request, session)

    settings = get_settings()
    configured = auth_is_configured(settings)
    if not configured:
        response = _page(
            request,
            "login.html",
            status_code=503,
            csrf_token=session.csrf_token,
            auth_configured=False,
            error=None,
        )
        set_session_cookie(response, session, request)
        return response

    address = request.client.host if request.client else "unknown"
    limited, retry_after = login_is_limited(address)
    if limited:
        response = _page(
            request,
            "login.html",
            status_code=429,
            csrf_token=session.csrf_token,
            auth_configured=True,
            error="Muitas tentativas. Aguarde alguns minutos e tente novamente.",
        )
        response.headers["Retry-After"] = str(retry_after)
        set_session_cookie(response, session, request)
        return response

    submitted_username = str(form.get("username", ""))[:200]
    submitted_password = str(form.get("password", ""))[:1024]
    username_matches = hmac.compare_digest(
        submitted_username, settings.smartdesk_operator_username
    )
    try:
        password_matches = PASSWORD_HASHER.verify(
            settings.smartdesk_operator_password_hash, submitted_password
        )
    except (Argon2Error, InvalidHash, TypeError, ValueError):
        # Invalid configuration must not become an authentication bypass or HTTP 500.
        # auth_is_configured performs the same validation before reaching this block.
        password_matches = False

    if not (username_matches and password_matches):
        record_login_failure(address)
        response = _page(
            request,
            "login.html",
            status_code=401,
            csrf_token=session.csrf_token,
            auth_configured=True,
            error="Usuário ou senha inválidos.",
        )
        set_session_cookie(response, session, request)
        return response

    clear_login_failures(address)
    revoke_session(session)
    authenticated = new_session(authenticated=True, username=settings.smartdesk_operator_username)
    response = RedirectResponse("/dashboard", status_code=303)
    set_session_cookie(response, authenticated, request)
    return response


@login_router.post("/logout")
async def logout(
    request: Request,
    session: OperatorSession = Depends(require_web_session),
):
    # The dependency below is invoked explicitly to keep logout protected by the same CSRF token.
    await require_csrf(request, session)
    revoke_session(session)
    response = RedirectResponse("/login", status_code=303)
    clear_session_cookie(response, request)
    return response


@router.get("", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    session: OperatorSession = Depends(require_web_session),
    operations: TicketOperations = Operations,
) -> HTMLResponse:
    try:
        metrics = await operations.dashboard_metrics()
        error = None
    except AppError:
        metrics = None
        error = "Não foi possível consultar os indicadores agora. Tente novamente."
    return _page(
        request,
        "dashboard.html",
        active_nav="dashboard",
        metrics=metrics,
        dashboard_error=error,
        **_auth_context(session),
    )


@router.get("/tickets", response_class=HTMLResponse)
async def ticket_list(
    request: Request,
    session: OperatorSession = Depends(require_web_session),
    operations: TicketOperations = Operations,
    category: TicketCategory | None = None,
    priority: TicketPriority | None = None,
    department: TicketDepartment | None = None,
    status: TicketStatus | None = None,
    q: str | None = None,
    sort: str = "created_at_desc",
    page: int = 1,
    limit: int = 20,
) -> HTMLResponse:
    if q is not None:
        q = q.strip()
        if not q or len(q) > 200:
            raise HTTPException(status_code=422, detail="Pesquisa inválida.")
    if sort not in {"created_at_desc", "created_at_asc"}:
        raise HTTPException(status_code=422, detail="Ordenação inválida.")
    if page < 1 or (page - 1) * limit > 1_000_000 or limit < 1 or limit > 100:
        raise HTTPException(status_code=422, detail="Paginação inválida.")
    offset = (page - 1) * limit
    try:
        listing = await operations.list_tickets(
            category,
            priority,
            status,
            limit,
            offset,
            department=department,
            query=q,
            sort=sort,
        )
        error = None
    except AppError:
        listing = None
        error = "Não foi possível carregar os atendimentos agora. Tente novamente."
    total = listing.total if listing else 0
    total_pages = (total + limit - 1) // limit
    filters = {
        "q": q or "",
        "category": category.value if category else "",
        "priority": priority.value if priority else "",
        "department": department.value if department else "",
        "status": status.value if status else "",
        "sort": sort,
        "page": page,
        "limit": limit,
    }
    return _page(
        request,
        "tickets.html",
        active_nav="tickets",
        listing=listing,
        error=error,
        filters=filters,
        categories=list(TicketCategory),
        priorities=list(TicketPriority),
        departments=list(TicketDepartment),
        statuses=list(TicketStatus),
        total_pages=total_pages,
        page_numbers=range(max(1, page - 2), min(total_pages, page + 2) + 1),
        **_auth_context(session),
    )


@router.get("/tickets/new", response_class=HTMLResponse)
async def new_ticket(
    request: Request,
    session: OperatorSession = Depends(require_web_session),
) -> HTMLResponse:
    return _page(
        request,
        "new_ticket.html",
        active_nav="new_ticket",
        webhook_configured=bool(
            get_settings().n8n_webhook_url and get_settings().n8n_webhook_secret
        ),
        **_auth_context(session),
    )


@router.get("/tickets/{ticket_id}", response_class=HTMLResponse)
async def ticket_detail(
    request: Request,
    ticket_id: str,
    session: OperatorSession = Depends(require_web_session),
    operations: TicketOperations = Operations,
) -> HTMLResponse:
    try:
        parsed_id = UUID(ticket_id)
        ticket = await operations.get_ticket(parsed_id)
        events = await operations.get_events(parsed_id)
    except (ValueError, AppError) as exc:
        is_missing = isinstance(exc, AppError) and exc.status_code == 404
        message = "Atendimento não encontrado." if is_missing else "Não foi possível carregar os detalhes."
        return _page(
            request,
            "error.html",
            status_code=404 if isinstance(exc, ValueError) or is_missing else 503,
            active_nav="tickets",
            error_message=message,
            **_auth_context(session),
        )
    return _page(
        request,
        "ticket_detail.html",
        active_nav="tickets",
        ticket=ticket,
        events=events.items,
        statuses=list(TicketStatus),
        **_auth_context(session),
    )


@router.get("/system", response_class=HTMLResponse)
async def system_info(
    request: Request,
    session: OperatorSession = Depends(require_web_session),
    operations: TicketOperations = Operations,
) -> HTMLResponse:
    database_status = "unavailable"
    try:
        await operations.health_check()
        database_status = "ok"
    except Exception:
        pass
    settings = get_settings()
    return _page(
        request,
        "system.html",
        active_nav="system",
        database_status=database_status,
        gemini_status="configured" if settings.gemini_api_key else "not_configured",
        gemini_model=settings.gemini_model,
        webhook_configured=bool(settings.n8n_webhook_url and settings.n8n_webhook_secret),
        **_auth_context(session),
    )
