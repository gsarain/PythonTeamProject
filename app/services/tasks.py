"""Task lifecycle: creation, planning, and step approval.

Approval model for the MVP: right after planning, every gated step is set to
`awaiting_approval` and the task waits. Once all gated steps are approved the task
moves to `running` (queued for the browser agent, not built yet). Rejecting any
gated step fails the task and skips the remaining unexecuted steps.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Actor, StepStatus, Task, TaskStatus, TaskStep
from app.services import audit
from app.services.planner import Planner, PlannerError
from app.services.redaction import redact_text


class TaskStateError(Exception):
    pass


def create_task(db: Session, user_id: int, service_name: str, notes: str | None) -> Task:
    # Notes are stored redacted so a pasted password never lands in the DB.
    task = Task(
        user_id=user_id,
        service_name=service_name,
        notes=redact_text(notes) if notes else None,
    )
    db.add(task)
    db.flush()
    audit.record(db, task.id, Actor.USER, "task_created", {"service_name": service_name})
    return task


def set_status(db: Session, task: Task, status: TaskStatus, actor: Actor) -> None:
    previous = task.status
    task.status = status
    audit.record(db, task.id, actor, "status_changed", {"from": previous, "to": status})


def plan_task(db: Session, task: Task, planner: Planner) -> Task:
    set_status(db, task, TaskStatus.PLANNING, Actor.AGENT)
    try:
        planned = planner.plan(task.service_name, task.notes)
    except PlannerError as exc:
        audit.record(db, task.id, Actor.AGENT, "plan_failed", {"reason": str(exc)})
        set_status(db, task, TaskStatus.FAILED, Actor.AGENT)
        return task

    for order, step in enumerate(planned, start=1):
        task.steps.append(
            TaskStep(
                order=order,
                action=step.action,
                details=step.details,
                requires_approval=step.requires_approval,
                status=StepStatus.AWAITING_APPROVAL
                if step.requires_approval
                else StepStatus.PENDING,
            )
        )
    db.flush()
    audit.record(
        db,
        task.id,
        Actor.AGENT,
        "plan_created",
        {"steps": [s.model_dump(mode="json") for s in planned]},
    )
    gated = any(s.requires_approval for s in planned)
    set_status(db, task, TaskStatus.AWAITING_APPROVAL if gated else TaskStatus.RUNNING, Actor.AGENT)
    return task


def list_tasks(db: Session, user_id: int) -> list[Task]:
    stmt = select(Task).where(Task.user_id == user_id).order_by(Task.id.desc())
    return list(db.scalars(stmt))


def get_task(db: Session, user_id: int, task_id: int) -> Task | None:
    stmt = (
        select(Task)
        .where(Task.id == task_id, Task.user_id == user_id)
        .options(selectinload(Task.steps), selectinload(Task.audit_logs))
    )
    return db.scalar(stmt)


def _awaiting_step(task: Task, step_id: int) -> TaskStep:
    if task.status != TaskStatus.AWAITING_APPROVAL:
        raise TaskStateError("task is not awaiting approval")
    step = next((s for s in task.steps if s.id == step_id), None)
    if step is None or step.status != StepStatus.AWAITING_APPROVAL:
        raise TaskStateError("step is not awaiting approval")
    return step


def approve_step(db: Session, task: Task, step_id: int) -> Task:
    step = _awaiting_step(task, step_id)
    step.status = StepStatus.APPROVED
    audit.record(
        db, task.id, Actor.USER, "step_approved", {"step_id": step.id, "order": step.order}
    )
    if not any(s.status == StepStatus.AWAITING_APPROVAL for s in task.steps):
        set_status(db, task, TaskStatus.RUNNING, Actor.USER)
    return task


def reject_step(db: Session, task: Task, step_id: int, reason: str | None) -> Task:
    step = _awaiting_step(task, step_id)
    step.status = StepStatus.REJECTED
    audit.record(
        db,
        task.id,
        Actor.USER,
        "step_rejected",
        {"step_id": step.id, "order": step.order, "reason": reason},
    )
    for other in task.steps:
        if other.status in (StepStatus.PENDING, StepStatus.AWAITING_APPROVAL, StepStatus.APPROVED):
            other.status = StepStatus.SKIPPED
    set_status(db, task, TaskStatus.FAILED, Actor.USER)
    return task
