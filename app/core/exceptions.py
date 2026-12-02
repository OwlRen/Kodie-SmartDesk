"""Exceções de aplicação convertidas em respostas HTTP consistentes."""


class AppError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 500) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class ServiceUnavailableError(AppError):
    def __init__(self, service: str) -> None:
        super().__init__(
            code="service_unavailable",
            message=f"O serviço {service} não está configurado.",
            status_code=503,
        )
