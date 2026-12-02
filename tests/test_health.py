import pytest

pytestmark = pytest.mark.anyio

async def test_health(client):
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "database": "ok"}


async def test_root(client):
    response = await client.get("/")

    assert response.status_code == 200
