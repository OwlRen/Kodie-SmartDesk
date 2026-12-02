"""Ponto de entrada FastAPI do SmartDesk AI."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes.tickets import router as tickets_router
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
async def health() -> HealthResponse:
    # Sheets ainda não é conectado nesta etapa; não mascarar o estado real.
    return HealthResponse(
        status="degraded",
        components={"api": "ok", "google_sheets": "not_configured"},
    )
