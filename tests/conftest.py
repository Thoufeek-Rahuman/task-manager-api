import os
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

# Debug mode makes Starlette print tracebacks instead of calling the 500 handler.
# Real environment variables beat .env, so tests always run with debug off.
os.environ["DEBUG"] = "false"

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app

TEST_ASYNC_URL = make_url(settings.database_url).set(database="task_manager_test")
TEST_SYNC_URL = TEST_ASYNC_URL.set(drivername="postgresql+psycopg2")


@pytest.fixture
def anyio_backend():
    """Run async tests on asyncio only (anyio would also try trio by default)."""
    return "asyncio"


@pytest.fixture(scope="session", autouse=True)
def create_tables():
    """Create the tables once per test run, with a plain sync engine.

    Doing this outside the event loop means no async fixture has to live across
    tests, and every test can have its own loop.
    """
    sync_engine = create_engine(TEST_SYNC_URL)
    Base.metadata.create_all(sync_engine)
    yield
    Base.metadata.drop_all(sync_engine)
    sync_engine.dispose()


@pytest.fixture
async def db():
    """One session per test, inside a transaction that is rolled back at the end."""
    # NullPool: no connection is kept for later, so nothing can end up bound to a
    # different event loop than the one this test runs in.
    engine = create_async_engine(TEST_ASYNC_URL, poolclass=NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
            autoflush=False,
        )
        yield session
        await session.close()
        await transaction.rollback()
    await engine.dispose()


@asynccontextmanager
async def _make_client(db):
    async def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
async def client(db):
    """A client that sends no token (an anonymous visitor)."""
    async with _make_client(db) as c:
        yield c


async def _register_and_login(client, email, password="secret123"):
    """Register a user and return the Authorization header for them."""
    await client.post("/api/v1/users", json={"email": email, "password": password})
    response = await client.post(
        "/api/v1/auth/login", data={"username": email, "password": password}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def auth_client(db):
    """A client logged in as owner@example.com; every request sends its token."""
    async with _make_client(db) as c:
        c.headers.update(await _register_and_login(c, "owner@example.com"))
        yield c


@pytest.fixture
async def other_user_headers(auth_client):
    """Authorization header for a second user, other@example.com.

    Pass it per request: await auth_client.get(url, headers=other_user_headers)
    """
    return await _register_and_login(auth_client, "other@example.com")


@pytest.fixture
async def crash_client():
    """A client that returns 500 responses instead of re-raising the exception.

    Only for tests of unexpected crashes. It never touches the database.
    """
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
