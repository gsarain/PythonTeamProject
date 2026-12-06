import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.main import create_app
from app.models import Actor, AuditLog, Task, User
from app.services import audit


@pytest.fixture
def entry(db: Session) -> AuditLog:
    user = User(email="audit@example.com", password_hash="x")
    db.add(user)
    db.flush()
    task = Task(user_id=user.id, service_name="Netflix")
    db.add(task)
    db.flush()
    return audit.record(db, task.id, Actor.OPS, "manual_note", {"note": "original"})


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_logs SET event = 'tampered' WHERE id = :id",
        "DELETE FROM audit_logs WHERE id = :id",
        "TRUNCATE audit_logs CASCADE",
    ],
)
def test_database_rejects_audit_log_mutation(db: Session, entry: AuditLog, statement: str):
    with pytest.raises(DBAPIError, match="append-only"), db.begin_nested():
        db.execute(text(statement), {"id": entry.id})

    db.expire_all()
    row = db.scalar(select(AuditLog).where(AuditLog.id == entry.id))
    assert row is not None and row.event == "manual_note"


def test_orm_update_is_rejected(db: Session, entry: AuditLog):
    with pytest.raises(DBAPIError, match="append-only"), db.begin_nested():
        entry.payload = {"note": "rewritten"}
        db.flush()


def test_audit_payloads_are_redacted(db: Session, entry: AuditLog):
    logged = audit.record(
        db, entry.task_id, Actor.USER, "x", {"msg": "my api_key=sk-abc123456789xyz"}
    )
    assert "sk-abc" not in str(logged.payload)


def test_api_exposes_no_audit_mutation_routes():
    for route in create_app().routes:
        methods = getattr(route, "methods", set()) or set()
        assert not methods & {"PUT", "PATCH", "DELETE"}, route.path
