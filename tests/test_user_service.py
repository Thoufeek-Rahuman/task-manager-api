import pytest

from app.core.exceptions import ConflictError
from app.schemas.user import UserCreate
from app.services import user_service

pytestmark = pytest.mark.anyio


async def make_user(db, email="alice@example.com", password="secret123"):
    return await user_service.create_user(
        db, UserCreate(email=email, password=password)
    )


# ---------- create_user ----------


async def test_create_user_stores_a_real_argon2_hash(db):
    user = await make_user(db, password="secret123")

    assert isinstance(user.hashed_password, str)
    assert user.hashed_password.startswith("$argon2")
    assert "secret123" not in user.hashed_password


async def test_create_user_lowercases_the_email(db):
    user = await make_user(db, email="Alice@Example.COM")

    assert user.email == "alice@example.com"


async def test_create_user_rejects_a_duplicate_email(db):
    await make_user(db, email="alice@example.com")

    with pytest.raises(ConflictError):
        await make_user(db, email="ALICE@example.com")


# ---------- authenticate_user ----------
# Regression: a missing `await` on the password check once let ANY password
# log in, because an un-awaited coroutine object is always truthy.


async def test_authenticate_accepts_the_right_password(db):
    created = await make_user(db, password="the-real-password")

    user = await user_service.authenticate_user(
        db, "alice@example.com", "the-real-password"
    )

    assert user is not None
    assert user.id == created.id


async def test_authenticate_rejects_a_wrong_password(db):
    await make_user(db, password="the-real-password")

    user = await user_service.authenticate_user(db, "alice@example.com", "totally-wrong")

    assert user is None


async def test_authenticate_rejects_a_password_that_differs_by_one_character(db):
    await make_user(db, password="the-real-password")

    user = await user_service.authenticate_user(
        db, "alice@example.com", "the-real-passwore"
    )

    assert user is None


async def test_authenticate_rejects_an_unknown_email(db):
    user = await user_service.authenticate_user(db, "nobody@example.com", "secret123")

    assert user is None


async def test_authenticate_is_case_insensitive_for_the_email(db):
    await make_user(db, email="alice@example.com", password="secret123")

    user = await user_service.authenticate_user(db, "ALICE@example.com", "secret123")

    assert user is not None
