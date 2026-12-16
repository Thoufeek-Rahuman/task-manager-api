from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import BadRequestError, ConflictError
from app.core.security import hash_password, verify_password
from app.models.user import User
from app.schemas.user import PasswordChange, UserCreate


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(User.email == email.lower()))
    return result.scalars().first()


async def create_user(db: AsyncSession, user: UserCreate) -> User:
    if await get_user_by_email(db, user.email) is not None:
        raise ConflictError("Email already registered")
    hashed_password = await run_in_threadpool(hash_password, user.password)
    db_user = User(
        email=user.email.lower(),
        hashed_password=hashed_password,
    )
    db.add(db_user)
    await db.commit()
    return db_user


async def authenticate_user(db: AsyncSession, email: str, password: str) -> User | None:
    user = await get_user_by_email(db, email)
    if not user:
        return None
    hashed_password = await run_in_threadpool(
        verify_password, password, user.hashed_password
    )
    if not hashed_password:
        return None
    return user


async def change_password(db: AsyncSession, user: User, data: PasswordChange) -> None:
    is_old_same = await run_in_threadpool(
        verify_password, data.current_password, user.hashed_password
    )
    if not is_old_same:
        raise BadRequestError("Current password is incorrect")

    if data.new_password == data.current_password:
        raise BadRequestError("New password must be different from the current one")
    hashed_password = await run_in_threadpool(hash_password, data.new_password)
    user.hashed_password = hashed_password
    user.token_version += 1
    await db.commit()
