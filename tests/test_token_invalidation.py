from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_access_token, decode_access_token
from app.models.user import User

pytestmark = pytest.mark.anyio

ME_URL = "/api/v1/users/me"
PASSWORD_URL = "/api/v1/users/me/password"
LOGIN_URL = "/api/v1/auth/login"
UNAUTHORIZED = {
    "error": {"code": "unauthorized", "message": "Could not validate credentials"}
}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def signed(payload):
    """A token signed with the real key, so only its contents are under test."""
    payload = {"exp": datetime.now(UTC) + timedelta(minutes=5), **payload}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


async def change_password(client, new="brand-new-password"):
    response = await client.put(
        PASSWORD_URL, json={"current_password": "secret123", "new_password": new}
    )
    assert response.status_code == 204


async def login(client, password, email="owner@example.com"):
    response = await client.post(
        LOGIN_URL, data={"username": email, "password": password}
    )
    assert response.status_code == 200
    return response.json()["access_token"]


async def owner_id(db):
    user = await db.scalar(select(User).where(User.email == "owner@example.com"))
    return user.id


# ---------- The token carries the version ----------


async def test_new_token_contains_user_id_and_version_zero(auth_client):
    token = auth_client.headers["Authorization"].removeprefix("Bearer ")

    data = decode_access_token(token)

    assert data is not None
    assert data.version == 0
    assert isinstance(data.user_id, str)


async def test_version_is_stored_as_an_int_in_the_token(auth_client):
    token = auth_client.headers["Authorization"].removeprefix("Bearer ")

    payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])

    assert payload["ver"] == 0
    assert isinstance(payload["ver"], int)


# ---------- A password change invalidates old tokens ----------


async def test_token_stops_working_after_a_password_change(auth_client):
    assert (await auth_client.get(ME_URL)).status_code == 200

    await change_password(auth_client)

    response = await auth_client.get(ME_URL)
    assert response.status_code == 401
    assert response.json() == UNAUTHORIZED


async def test_old_token_cannot_use_task_routes_after_a_password_change(auth_client):
    await change_password(auth_client)

    assert (await auth_client.get("/api/v1/tasks")).status_code == 401


async def test_every_old_token_stops_working_not_only_the_one_used(auth_client):
    second_token = await login(auth_client, "secret123")

    await change_password(auth_client)  # done with the first token

    response = await auth_client.get(ME_URL, headers=bearer(second_token))
    assert response.status_code == 401


async def test_a_new_login_after_the_change_works(auth_client):
    await change_password(auth_client, new="brand-new-password")

    token = await login(auth_client, "brand-new-password")

    response = await auth_client.get(ME_URL, headers=bearer(token))
    assert response.status_code == 200


async def test_password_change_increments_the_version_by_one(auth_client, db):
    await change_password(auth_client, new="first-new-password")
    token = await login(auth_client, "first-new-password")
    await auth_client.put(
        PASSWORD_URL,
        json={"current_password": "first-new-password", "new_password": "second-pw-1"},
        headers=bearer(token),
    )

    user = await db.get(User, await owner_id(db))
    assert user.token_version == 2


async def test_failed_password_change_keeps_the_token_valid(auth_client):
    response = await auth_client.put(
        PASSWORD_URL,
        json={"current_password": "wrong-password", "new_password": "brand-new-pw"},
    )
    assert response.status_code == 400

    assert (await auth_client.get(ME_URL)).status_code == 200


async def test_other_users_tokens_are_not_affected(auth_client, other_user_headers):
    await change_password(auth_client)

    response = await auth_client.get(ME_URL, headers=other_user_headers)
    assert response.status_code == 200
    assert response.json()["email"] == "other@example.com"


# ---------- Tokens with a wrong or missing version ----------


async def test_token_with_an_old_version_number_is_rejected(auth_client, db):
    await change_password(auth_client)
    stale = create_access_token(str(await owner_id(db)), 0)

    response = await auth_client.get(ME_URL, headers=bearer(stale))

    assert response.status_code == 401


async def test_token_with_a_future_version_number_is_rejected(auth_client, db):
    forged = signed({"sub": str(await owner_id(db)), "ver": 5})

    response = await auth_client.get(ME_URL, headers=bearer(forged))

    assert response.status_code == 401


async def test_token_without_a_version_is_rejected(auth_client, db):
    old_style = signed({"sub": str(await owner_id(db))})

    response = await auth_client.get(ME_URL, headers=bearer(old_style))

    assert response.status_code == 401
    assert response.json() == UNAUTHORIZED


async def test_token_with_a_string_version_is_rejected(auth_client, db):
    wrong_type = signed({"sub": str(await owner_id(db)), "ver": "0"})

    response = await auth_client.get(ME_URL, headers=bearer(wrong_type))

    assert response.status_code == 401


# ---------- A signed token with missing or broken contents must be 401, never 500 ----------


@pytest.mark.parametrize(
    "payload",
    [
        {"ver": 0},  # no user id at all
        {"sub": "not-a-number", "ver": 0},  # user id that is not an integer
        {"sub": 1, "ver": 0},  # user id that is not a string
    ],
)
async def test_signed_token_with_broken_contents_returns_401(client, payload):
    response = await client.get(ME_URL, headers=bearer(signed(payload)))

    assert response.status_code == 401
    assert response.json() == UNAUTHORIZED
