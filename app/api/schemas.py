from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import Actor, StepStatus, TaskStatus


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 (OAuth token type, not a secret)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    created_at: datetime


class TaskCreate(BaseModel):
    service_name: str = Field(min_length=1, max_length=100)
    notes: str | None = Field(
        default=None,
        max_length=2000,
        description="Context for the agent. Never include passwords or payment details.",
    )


class StepDecision(BaseModel):
    step_id: int


class StepRejection(StepDecision):
    reason: str | None = Field(default=None, max_length=500)


class TaskStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order: int
    action: str
    details: dict[str, Any]
    status: StepStatus
    requires_approval: bool


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor: Actor
    event: str
    payload: dict[str, Any]
    created_at: datetime


class TaskSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    service_name: str
    status: TaskStatus
    created_at: datetime
    updated_at: datetime


class TaskDetail(TaskSummary):
    notes: str | None
    steps: list[TaskStepOut]
    audit_logs: list[AuditLogOut]
