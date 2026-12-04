"""Engine e fábrica de sessões assíncronas com ciclo de vida controlado."""

from functools import lru_cache

from sqlalchemy import URL
from sqlalchemy.pool import NullPool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings


def make_database_url(settings: Settings) -> URL:
    """Monta a URL sem interpolar credenciais, incluindo senhas com caracteres especiais."""
    return URL.create(
        "postgresql+psycopg",
        username=settings.database_user,
        password=settings.database_password,
        host=settings.database_host,
        port=settings.database_port,
        database=settings.database_name,
    )


def create_engine(settings: Settings, **engine_options):
    statement_timeout_ms = settings.database_statement_timeout_seconds * 1000
    lock_timeout_ms = settings.database_lock_timeout_seconds * 1000
    pool_options = {"pool_pre_ping": True, **engine_options}
    if "poolclass" not in engine_options:
        if settings.app_env == "test":
            pool_options["poolclass"] = NullPool
        else:
            pool_options.update(
                pool_size=settings.database_pool_size,
                max_overflow=settings.database_max_overflow,
            )
    return create_async_engine(
        make_database_url(settings),
        connect_args={
            "connect_timeout": settings.database_connect_timeout_seconds,
            "options": (
                f"-c statement_timeout={statement_timeout_ms} "
                f"-c lock_timeout={lock_timeout_ms}"
            ),
        },
        **pool_options,
    )


@lru_cache
def get_engine():
    return create_engine(get_settings())


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def close_database() -> None:
    """Fecha conexões do pool ao encerrar a aplicação."""
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
