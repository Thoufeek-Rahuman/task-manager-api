import pytest
from sqlalchemy import select

from app.models.user import User

pytestmark = pytest.mark.anyio

URL = "/api/v1/users/me/password"
LOGIN_URL = "/api/v1/auth/login"
# auth_client is logged in as owner@example.com with this password
EMAIL = "owner@example.com"
OLD = "secret123"
NEW = "brand-new-password"


async def change(client, current=OLD, new=NEW, headers=None):
    return await client.put(
        URL, json={"current_password": current, "new_password": new}, headers=headers
    )


async def login(client, password, email=EMAIL):
    return await client.post(LOGIN_URL, data={"username": email, "password": password})


# ---------- The normal case ----------


async def test_change_password_returns_204_without_a_body(auth_client):
    response = await change(auth_client)

    assert response.status_code == 204
    assert response.content == b""


async def test_new_password_works_for_login(auth_client):
    await change(auth_client)

    response = await login(auth_client, NEW)

    assert response.status_code == 200


async def test_old_password_no_longer_works_for_login(auth_client):
    await change(auth_client)

    response = await login(auth_client, OLD)

    assert response.status_code == 401


async def test_password_is_stored_as_a_new_argon2_hash(auth_client, db):
    before = await db.scalar(select(User).where(User.email == EMAIL))
    old_hash = before.hashed_password

    await change(auth_client)

    after = await db.scalar(select(User).where(User.email == EMAIL))
    assert after.hashed_password != old_hash
    assert after.hashed_password.startswith("$argon2")
    assert NEW not in after.hashed_password


async def test_only_the_current_users_password_changes(auth_client, other_user_headers):
    await change(auth_client)

    other = await login(auth_client, OLD, email="other@example.com")

    assert other.status_code == 200


# ---------- Wrong input ----------


async def test_wrong_current_password_returns_400(auth_client):
    response = await change(auth_client, current="not-my-password")

    assert response.status_code == 400
    assert response.json() == {
        "error": {"code": "bad_request", "message": "Current password is incorrect"}
    }


async def test_wrong_current_password_changes_nothing(auth_client):
    await change(auth_client, current="not-my-password")

    assert (await login(auth_client, OLD)).status_code == 200
    assert (await login(auth_client, NEW)).status_code == 401


async def test_new_password_equal_to_the_current_one_returns_400(auth_client):
    response = await change(auth_client, current=OLD, new=OLD)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"
    assert response.json()["error"]["message"] == (
        "New password must be different from the current one"
    )


async def test_new_password_that_is_too_short_returns_422(auth_client):
    response = await change(auth_client, new="short")

    assert response.status_code == 422
    fields = [d["field"] for d in response.json()["error"]["details"]]
    assert fields == ["body.new_password"]


async def test_new_password_with_8_characters_is_allowed(auth_client):
    response = await change(auth_client, new="x" * 8)

    assert response.status_code == 204


async def test_new_password_that_is_too_long_returns_422(auth_client):
    response = await change(auth_client, new="x" * 129)

    assert response.status_code == 422


async def test_current_password_that_is_too_long_returns_422(auth_client):
    response = await change(auth_client, current="x" * 129)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"current_password": OLD},
        {"new_password": NEW},
    ],
)
async def test_missing_fields_return_422(auth_client, body):
    response = await auth_client.put(URL, json=body)

    assert response.status_code == 422


# ---------- Access ----------


async def test_change_password_requires_a_token(client):
    response = await change(client)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_change_password_with_a_bad_token_returns_401(client):
    response = await change(client, headers={"Authorization": "Bearer not-a-jwt"})

    assert response.status_code == 401
