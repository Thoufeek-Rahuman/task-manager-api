from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.user import User

pytestmark = pytest.mark.anyio

LOGIN_URL = "/api/v1/auth/login"
USERS_URL = "/api/v1/users"


@pytest.fixture
async def user(client):
    """A registered user, created through the API."""
    response = await client.post(
        USERS_URL, json={"email": "alice@example.com", "password": "secret123"}
    )
    assert response.status_code == 201
    return response.json()


async def login(client, username="alice@example.com", password="secret123"):
    # OAuth2 login is a form, not JSON, so it uses data= instead of json=
    return await client.post(
        LOGIN_URL, data={"username": username, "password": password}
    )


async def test_login_returns_token(client, user):
    response = await login(client)

    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert isinstance(data["access_token"], str)


async def test_token_contains_user_id_and_expiry(client, user):
    token = (await login(client)).json()["access_token"]

    payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])

    assert payload["sub"] == str(user["id"])
    expires = datetime.fromtimestamp(payload["exp"], UTC)
    expected = datetime.now(UTC) + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    assert abs(expires - expected) < timedelta(minutes=1)


async def test_token_is_signed_with_secret_key(client, user):
    token = (await login(client)).json()["access_token"]

    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(token, "x" * 32, algorithms=[settings.algorithm])


async def test_login_email_is_case_insensitive(client, user):
    response = await login(client, username="ALICE@Example.com")

    assert response.status_code == 200


async def test_login_wrong_password_returns_401(client, user):
    response = await login(client, password="wrong-password")

    assert response.status_code == 401
    assert response.json() == {
        "error": {"code": "unauthorized", "message": "Incorrect email or password"}
    }
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_login_unknown_email_returns_same_401(client, user):
    wrong_password = await login(client, password="wrong-password")
    unknown_email = await login(client, username="nobody@example.com")

    assert unknown_email.status_code == 401
    assert unknown_email.json() == wrong_password.json()


async def test_login_inactive_user_returns_403(client, db, user):
    db_user = await db.scalar(select(User).where(User.email == "alice@example.com"))
    db_user.is_active = False
    await db.commit()

    response = await login(client)

    assert response.status_code == 403
    assert response.json() == {
        "error": {"code": "forbidden", "message": "Inactive user"}
    }


async def test_login_with_json_body_returns_422(client, user):
    response = await client.post(
        LOGIN_URL, json={"username": "alice@example.com", "password": "secret123"}
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "form", [{}, {"username": "alice@example.com"}, {"password": "x"}]
)
async def test_login_missing_fields_returns_422(client, form):
    response = await client.post(LOGIN_URL, data=form)

    assert response.status_code == 422
