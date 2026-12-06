from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.schemas import StepDecision, StepRejection, TaskCreate, TaskDetail, TaskSummary
from app.db import get_db
from app.models import Task, User
from app.services import tasks as task_service
from app.services.planner import Planner, get_planner

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _load_task(db: Session, user: User, task_id: int) -> Task:
    task = task_service.get_task(db, user.id, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    return task


def _reload(db: Session, user: User, task_id: int) -> Task:
    db.expire_all()
    return _load_task(db, user, task_id)


@router.post("", response_model=TaskDetail, status_code=status.HTTP_201_CREATED)
def create_task(
    body: TaskCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    planner: Planner = Depends(get_planner),
) -> Task:
    """Create a cancellation request and plan it synchronously (MVP; move to a worker later)."""
    task = task_service.create_task(db, user.id, body.service_name.strip(), body.notes)
    db.commit()
    task_service.plan_task(db, task, planner)
    db.commit()
    return _reload(db, user, task.id)


@router.get("", response_model=list[TaskSummary])
def list_tasks(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[Task]:
    return task_service.list_tasks(db, user.id)


@router.get("/{task_id}", response_model=TaskDetail)
def get_task(
    task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Task:
    return _load_task(db, user, task_id)


@router.post("/{task_id}/approve", response_model=TaskDetail)
def approve_step(
    task_id: int,
    body: StepDecision,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Task:
    task = _load_task(db, user, task_id)
    try:
        task_service.approve_step(db, task, body.step_id)
    except task_service.TaskStateError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return _reload(db, user, task_id)


@router.post("/{task_id}/reject", response_model=TaskDetail)
def reject_step(
    task_id: int,
    body: StepRejection,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Task:
    task = _load_task(db, user, task_id)
    try:
        task_service.reject_step(db, task, body.step_id, body.reason)
    except task_service.TaskStateError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return _reload(db, user, task_id)
