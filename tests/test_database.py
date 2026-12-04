import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db.session import create_engine, make_database_url
from app.services.gemini_service import GeminiService
from app.services.ticket_service import (
    DatabaseTimeoutError,
    DatabaseUnavailableError,
    TicketService,
)


def test_database_url_escapes_special_characters_without_manual_interpolation():
    settings = get_settings().model_copy(
        update={
            "database_user": "user@sample",
            "database_password": "p@ss:/?#%word",
            "database_name": "smartdesk",
        }
    )
    url = make_database_url(settings)
    rendered = url.render_as_string(hide_password=False)
    assert "user%40sample" in rendered
    assert "p%40ss%3A%2F%3F%23%25word" in rendered


@pytest.mark.anyio
async def test_unreachable_postgresql_maps_to_structured_unavailable_error():
    settings = get_settings().model_copy(
        update={
            "database_host": "127.0.0.1",
            "database_port": 1,
            "database_connect_timeout_seconds": 1,
        }
    )
    engine = create_engine(settings, poolclass=NullPool)
    operations = TicketService(GeminiService(settings=settings), async_sessionmaker(engine))
    try:
        with pytest.raises(DatabaseUnavailableError):
            await operations.health_check()
    finally:
        await engine.dispose()


@pytest.mark.postgres
@pytest.mark.anyio
async def test_postgresql_statement_timeout_maps_to_gateway_timeout(postgres_session_factory):
    operations = TicketService(GeminiService(), postgres_session_factory)

    async with postgres_session_factory() as session:
        async with session.begin():
            await session.execute(text("SET LOCAL statement_timeout = '50ms'"))

            async def long_query():
                return await session.execute(text("SELECT pg_sleep(0.2)"))

            with pytest.raises(DatabaseTimeoutError):
                await operations._database_call("timeout_regression", long_query)


@pytest.mark.postgres
@pytest.mark.anyio
async def test_postgresql_health_check_executes_a_real_query(postgres_session_factory):
    operations = TicketService(GeminiService(), postgres_session_factory)
    assert await operations.health_check() is True
