import asyncio

import httpx
import pytest

from app.main import app


@pytest.fixture(autouse=True)
def reset_dependency_overrides():
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    async def request(method: str, url: str, **kwargs):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)

    def request_sync(method: str, url: str, **kwargs):
        return asyncio.run(request(method, url, **kwargs))

    return request_sync
