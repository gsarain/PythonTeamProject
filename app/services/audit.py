from typing import Any

from sqlalchemy.orm import Session

from app.models import Actor, AuditLog
from app.services.redaction import redact


def record(
    db: Session, task_id: int, actor: Actor, event: str, payload: dict[str, Any] | None = None
) -> AuditLog:
    """Append an audit entry (flushed, not committed). Payload is always redacted."""
    entry = AuditLog(task_id=task_id, actor=actor, event=event, payload=redact(payload or {}))
    db.add(entry)
    db.flush()
    return entry
