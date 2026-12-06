"""STUB: browser execution agent (not built yet).

The executor will pick up tasks in `running`, execute steps in order, and must
re-check `requires_approval` before any gated step: a step whose status is not
`approved` must never run. It writes an AuditLog entry (actor=agent) per step.
"""

from typing import Protocol

from app.models import TaskStep


class StepExecutor(Protocol):
    def execute(self, step: TaskStep) -> None: ...
