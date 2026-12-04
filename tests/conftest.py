import asyncio
import os

import httpx
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import get_engine, get_session_factory
from app.main import app
from app.web.auth import reset_auth_state


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def reset_dependency_overrides():
    app.dependency_overrides.clear()
    reset_auth_state()
    yield
    app.dependency_overrides.clear()
    reset_auth_state()


@pytest.fixture
def client():
    cookies = {}

    async def request(method: str, url: str, **kwargs):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            supplied = dict(cookies)
            supplied.update(kwargs.pop("cookies", {}))
            if supplied:
                headers = dict(kwargs.pop("headers", {}))
                headers["Cookie"] = "; ".join(f"{name}={value}" for name, value in supplied.items())
                kwargs["headers"] = headers
            response = await client.request(method, url, **kwargs)
            for header in response.headers.get_list("set-cookie"):
                pair, *attributes = header.split(";")
                name, _, value = pair.partition("=")
                if not value or any(attribute.strip().lower() == "max-age=0" for attribute in attributes):
                    cookies.pop(name, None)
                else:
                    cookies[name] = value
            return response

    def request_sync(method: str, url: str, **kwargs):
        response = asyncio.run(request(method, url, **kwargs))
        for name, value in response.cookies.items():
            if value:
                cookies[name] = value
            else:
                cookies.pop(name, None)
        return response

    request_sync.cookie_values = cookies
    request_sync.clear_cookies = cookies.clear

    return request_sync


@pytest.fixture
def postgres_session_factory(request):
    """Only reset the explicitly named disposable PostgreSQL integration database."""
    if request.node.get_closest_marker("postgres") is None:
        return None
    settings = get_settings()
    if os.getenv("APP_ENV") != "test" or not settings.database_name.endswith("_test"):
        pytest.fail("PostgreSQL tests require APP_ENV=test and a database name ending in _test.")

    async def clear_tables():
        async with get_engine().begin() as connection:
            await connection.execute(text("TRUNCATE TABLE events, tickets"))

    asyncio.run(clear_tables())
    yield get_session_factory()
    asyncio.run(clear_tables())
