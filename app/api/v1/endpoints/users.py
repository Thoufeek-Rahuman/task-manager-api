from fastapi import APIRouter, status

from app.api.deps import CurrentUser, SessionDep
from app.schemas.user import PasswordChange, UserCreate, UserRead
from app.services import user_service

router = APIRouter(prefix="/users", tags=["Users"])


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(db: SessionDep, user: UserCreate):
    return await user_service.create_user(db, user)


@router.get("/me", response_model=UserRead)
def get_me(current_user: CurrentUser):
    return current_user


@router.put("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_my_password(
    db: SessionDep, current_user: CurrentUser, data: PasswordChange
):
    await user_service.change_password(db, current_user, data)
