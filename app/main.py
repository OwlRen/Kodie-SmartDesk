"""Ponto de entrada FastAPI do SmartDesk AI."""

from pathlib import Path

from app.core.async_utils import run_blocking
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes.tickets import router as tickets_router
from app.api.dependencies import TicketOperations, get_ticket_operations
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.schemas.ticket import ErrorResponse, HealthResponse

settings = get_settings()
app = FastAPI(title=settings.app_name, version=settings.app_version)
app.include_router(tickets_router)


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
        "google_sheets": "not_configured",
    }
    if settings.google_sheets_spreadsheet_id and Path(
        settings.google_service_account_file
    ).is_file():
        try:
            await run_blocking(operations.sheets.health_check)
            components["google_sheets"] = "ok"
        except AppError as exc:
            components["google_sheets"] = (
                "not_configured"
                if exc.code == "google_sheets_not_configured"
                else "unavailable"
            )
    elif settings.google_sheets_spreadsheet_id:
        components["google_sheets"] = "unavailable"
    return HealthResponse(
        status=(
            "ok"
            if components["gemini"] == "configured"
            and components["google_sheets"] == "ok"
            else "degraded"
        ),
        components=components,
    )
