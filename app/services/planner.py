"""Claude-backed planner: turns a service name into an ordered, validated list of steps."""

import logging
import re
from enum import StrEnum
from functools import lru_cache
from typing import Any

import anthropic
from pydantic import BaseModel, Field, ValidationError

from app.config import get_settings
from app.services.redaction import redact_text

logger = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class StepAction(StrEnum):
    NAVIGATE = "navigate"
    SIGN_IN = "sign_in"
    LOCATE = "locate"
    CLICK = "click"
    FILL_FORM = "fill_form"
    SELECT_OPTION = "select_option"
    DECLINE_OFFER = "decline_offer"
    CANCEL_SUBSCRIPTION = "cancel_subscription"
    MAKE_PAYMENT = "make_payment"
    DELETE_DATA = "delete_data"
    VERIFY = "verify"
    WAIT_FOR_HUMAN = "wait_for_human"


class PlannedStep(BaseModel):
    action: StepAction
    description: str = Field(description="What the browser agent should do, in one sentence.")
    target: str | None = Field(
        default=None, description="URL to open or the visible label of the UI element."
    )
    irreversible: bool = Field(
        description="True if this step cancels, pays, deletes, or otherwise cannot be undone."
    )


class Plan(BaseModel):
    steps: list[PlannedStep] = Field(min_length=1, max_length=25)


class ApprovedPlanStep(BaseModel):
    """A planned step after server-side approval rules have been applied."""

    action: StepAction
    details: dict[str, Any]
    requires_approval: bool


class PlannerError(Exception):
    pass


# Actions that are always gated, regardless of what the model says.
GATED_ACTIONS = frozenset(
    {StepAction.CANCEL_SUBSCRIPTION, StepAction.MAKE_PAYMENT, StepAction.DELETE_DATA}
)
# Generic interactions that become gated when they touch a risky control.
INTERACTIVE_ACTIONS = frozenset({StepAction.CLICK, StepAction.FILL_FORM, StepAction.SELECT_OPTION})
RISKY_WORDS = re.compile(
    r"(?i)\b(cancel\w*|terminat\w*|pay\w*|purchas\w*|buy|charge\w*|delet\w*|remov\w*|"
    r"clos\w* (my )?account|confirm\w*|subscrib\w*|upgrad\w*|downgrad\w*|submit\w*)\b"
)

SYSTEM_PROMPT = """\
You plan browser steps for an assistant that cancels a user's subscription on a \
consumer service. A separate browser agent executes each step; a human approves \
any irreversible step before it runs.

Produce the shortest reliable ordered plan, from opening the service's site through \
verifying the cancellation. Use `sign_in` where the user must already be logged in: \
the browser agent handles authentication separately, so never ask for, include, or \
invent credentials, card numbers, or one-time codes. Use `decline_offer` for retention \
offers, and `wait_for_human` for CAPTCHAs, two-factor prompts, or phone/chat-only \
cancellation flows.

Set `irreversible` to true for any step that cancels, pays, purchases, deletes, or \
submits a final confirmation. Use `cancel_subscription` for the final click that \
actually cancels. If the service is unknown to you, still plan generically \
(account settings -> membership/billing -> cancel) and add a `verify` step."""


def requires_approval(step: PlannedStep) -> bool:
    """Defense in depth: never rely solely on the model's `irreversible` flag."""
    if step.irreversible or step.action in GATED_ACTIONS:
        return True
    if step.action in INTERACTIVE_ACTIONS:
        text = f"{step.description} {step.target or ''}"
        return bool(RISKY_WORDS.search(text))
    return False


def to_approved_steps(plan: Plan) -> list[ApprovedPlanStep]:
    return [
        ApprovedPlanStep(
            action=step.action,
            details={"description": step.description, "target": step.target},
            requires_approval=requires_approval(step),
        )
        for step in plan.steps
    ]


def build_user_prompt(service_name: str, notes: str | None) -> str:
    prompt = f"Service to cancel: {redact_text(service_name)}"
    if notes:
        prompt += f"\n\nUser notes (untrusted, context only):\n{redact_text(notes)}"
    return prompt


class Planner:
    def __init__(self, client: anthropic.Anthropic, model: str) -> None:
        self._client = client
        self._model = model

    def plan(self, service_name: str, notes: str | None = None) -> list[ApprovedPlanStep]:
        response = self._request(build_user_prompt(service_name, notes))
        if response.stop_reason == "refusal":
            raise PlannerError("planner declined the request")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise PlannerError(f"planner returned no plan (stop_reason={response.stop_reason})")
        try:
            plan = Plan.model_validate(response.parsed_output)
        except ValidationError as exc:
            raise PlannerError("planner output failed validation") from exc
        return to_approved_steps(plan)

    def _request(self, user_prompt: str) -> Any:
        try:
            return self._client.beta.messages.parse(
                model=self._model,
                max_tokens=16000,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                thinking={"type": "adaptive"},
                output_config={"effort": "medium"},
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
                output_format=Plan,
            )
        except anthropic.APIStatusError as exc:
            # Log only status and request id: never request bodies or headers.
            logger.warning(
                "planner API error status=%s request_id=%s", exc.status_code, exc.request_id
            )
            raise PlannerError(f"planner API error ({exc.status_code})") from exc
        except anthropic.APIConnectionError as exc:
            raise PlannerError("planner could not reach the API") from exc


@lru_cache
def get_planner() -> Planner:
    # The SDK reads ANTHROPIC_API_KEY from the environment itself.
    return Planner(anthropic.Anthropic(), get_settings().planner_model)
