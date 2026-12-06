from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.types import str_enum


class Actor(StrEnum):
    AGENT = "agent"
    USER = "user"
    OPS = "ops"


class AuditLog(Base):
    """Append-only. A DB trigger (see migration 0001) rejects UPDATE, DELETE and TRUNCATE."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="RESTRICT"), index=True)
    actor: Mapped[Actor] = mapped_column(str_enum(Actor, "audit_actor"))
    event: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
