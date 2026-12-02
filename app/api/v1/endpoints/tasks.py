from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, SessionDep
from app.schemas.task import Task, TaskCreate, TaskPage, TaskUpdate
from app.services import task_service

router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.get("", response_model=TaskPage)
async def get_tasks(
    db: SessionDep,
    current_user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 5,
    offset: Annotated[int, Query(ge=0)] = 0,
    completed: bool | None = None,
):
    items = await task_service.list_tasks(db, limit, offset, current_user.id, completed)
    total = await task_service.count_tasks(db, current_user.id, completed)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{task_id}", response_model=Task)
async def get_task(db: SessionDep, current_user: CurrentUser, task_id: int):
    task = await task_service.get_task(db, task_id, current_user.id)
    return task


@router.post("", response_model=Task, status_code=status.HTTP_201_CREATED)
async def create_task(db: SessionDep, current_user: CurrentUser, task_in: TaskCreate):
    task = await task_service.create_task(db, task_in, current_user.id)
    return task


@router.put("/{task_id}", response_model=Task)
async def update_task(
    db: SessionDep, current_user: CurrentUser, task_id: int, task_update: TaskCreate
):
    task = await task_service.get_task(db, task_id, current_user.id)
    task = await task_service.update_task(db, task, task_update)
    return task


@router.patch("/{task_id}", response_model=Task)
async def patch_task(
    db: SessionDep, current_user: CurrentUser, task_id: int, task_update: TaskUpdate
):

    task = await task_service.get_task(db, task_id, current_user.id)
    task = await task_service.partial_update_task(db, task, task_update)
    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(db: SessionDep, current_user: CurrentUser, task_id: int):
    task = await task_service.get_task(db, task_id, current_user.id)
    await task_service.delete_task(db, task)