"""Ponto de entrada FastAPI do SmartDesk AI."""

import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes.tickets import router as tickets_router
from app.api.dependencies import TicketOperations, get_ticket_operations
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.db.session import close_database
from app.schemas.ticket import ErrorResponse, HealthResponse
from app.web.routes import router as web_router
from app.web.routes import login_router
from app.web.api import router as web_api_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

settings = get_settings()


class SearchQueryRedactionFilter(logging.Filter):
    """Redact text-search query values from Uvicorn access request lines."""

    _pattern = re.compile(r"([?&]q=)[^&\s]*", re.IGNORECASE)

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            values = list(args)
            values[2] = self._pattern.sub(r"\1[redacted]", values[2])
            record.args = tuple(values)
        return True


logging.getLogger("uvicorn.access").addFilter(SearchQueryRedactionFilter())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        yield
    finally:
        await close_database()


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
app.include_router(tickets_router)
app.include_router(login_router)
app.include_router(web_router)
app.include_router(web_api_router)
app.mount(
    "/static",
    StaticFiles(directory=Path(__file__).resolve().parent / "static"),
    name="static",
)


@app.middleware("http")
async def web_security_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/login" or path == "/logout" or path == "/dashboard" or path.startswith(
        ("/dashboard/", "/static/")
    ):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; "
            "object-src 'none'; img-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'",
        )
        if path == "/login" or path == "/logout" or path == "/dashboard" or path.startswith(
            "/dashboard/"
        ):
            response.headers.setdefault("Cache-Control", "no-store")
        if request.url.scheme == "https":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    body = ErrorResponse(error={"code": exc.code, "message": exc.message})
    return JSONResponse(status_code=exc.status_code, content=body.model_dump())


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    body = ErrorResponse(
        error={"code": "validation_error", "message": "A solicitação contém campos inválidos."}
    )
    return JSONResponse(status_code=422, content=body.model_dump())


@app.get("/", tags=["system"])
async def root() -> dict[str, str]:
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "description": "Classificação e organização inteligente de atendimentos.",
    }


@app.get("/health", response_model=HealthResponse, tags=["system"])
async def health(operations: TicketOperations = Depends(get_ticket_operations)) -> HealthResponse:
    components = {
        "api": "ok",
        "gemini": "configured" if settings.gemini_api_key else "not_configured",
        "postgresql": "unavailable",
    }
    try:
        await operations.health_check()
        components["postgresql"] = "ok"
    except AppError:
        components["postgresql"] = "unavailable"
    return HealthResponse(
        # Gemini's configuration is not a live provider availability check.
        status="ok" if components["postgresql"] == "ok" else "degraded",
        components=components,
    )
