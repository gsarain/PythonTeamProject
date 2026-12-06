import anthropic
import httpx
import pytest

from app.services.planner import (
    Plan,
    PlannedStep,
    PlannerError,
    StepAction,
    requires_approval,
)
from tests.conftest import fake_response


def step(action: StepAction, description: str, irreversible: bool = False, target=None):
    return PlannedStep(
        action=action, description=description, target=target, irreversible=irreversible
    )


@pytest.mark.parametrize(
    ("planned", "expected"),
    [
        (step(StepAction.NAVIGATE, "Open account settings"), False),
        (step(StepAction.LOCATE, "Find the cancel button", target="Cancel plan"), False),
        (step(StepAction.DECLINE_OFFER, "Decline the 50% off offer"), False),
        (step(StepAction.CANCEL_SUBSCRIPTION, "Finish cancellation"), True),  # model said False
        (step(StepAction.MAKE_PAYMENT, "Pay outstanding balance"), True),
        (step(StepAction.DELETE_DATA, "Delete profile"), True),
        (step(StepAction.CLICK, "Click", target="Confirm cancellation"), True),
        (step(StepAction.CLICK, "Click Pay now"), True),
        (step(StepAction.CLICK, "Open the Membership tab"), False),
        (step(StepAction.VERIFY, "Check the plan shows cancelled", irreversible=True), True),
    ],
)
def test_requires_approval_rules(planned, expected):
    assert requires_approval(planned) is expected


def test_plan_calls_claude_with_structured_output(planner, anthropic_client):
    steps = planner.plan("Spotify")

    assert [s.action for s in steps][-2:] == [StepAction.CANCEL_SUBSCRIPTION, StepAction.VERIFY]
    assert sum(s.requires_approval for s in steps) == 1
    kwargs = anthropic_client.beta.messages.parse.call_args.kwargs
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["output_format"] is Plan
    assert "Spotify" in kwargs["messages"][0]["content"]


def test_plan_refusal_raises(planner, anthropic_client):
    anthropic_client.beta.messages.parse.return_value = fake_response(None, "refusal")
    with pytest.raises(PlannerError):
        planner.plan("Netflix")


def test_plan_truncated_raises(planner, anthropic_client):
    anthropic_client.beta.messages.parse.return_value = fake_response(None, "max_tokens")
    with pytest.raises(PlannerError):
        planner.plan("Netflix")


def test_plan_api_error_marks_task_failed_and_audits(client, auth_headers, anthropic_client):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    anthropic_client.beta.messages.parse.side_effect = anthropic.InternalServerError(
        "boom", response=httpx.Response(500, request=request), body=None
    )
    resp = client.post("/tasks", json={"service_name": "Netflix"}, headers=auth_headers)

    assert resp.status_code == 201
    task = resp.json()
    assert task["status"] == "failed"
    assert task["steps"] == []
    failed = [a for a in task["audit_logs"] if a["event"] == "plan_failed"]
    assert failed and failed[0]["actor"] == "agent"


def test_every_plan_writes_audit_entry(client, auth_headers):
    task = client.post("/tasks", json={"service_name": "Disney+"}, headers=auth_headers).json()
    plan_logs = [a for a in task["audit_logs"] if a["event"] == "plan_created"]
    assert len(plan_logs) == 1
    assert plan_logs[0]["actor"] == "agent"
    assert len(plan_logs[0]["payload"]["steps"]) == len(task["steps"])


def test_ungated_plan_goes_straight_to_running(client, auth_headers, anthropic_client):
    anthropic_client.beta.messages.parse.return_value = fake_response(
        Plan(steps=[step(StepAction.NAVIGATE, "Open account page")])
    )
    task = client.post("/tasks", json={"service_name": "Example"}, headers=auth_headers).json()
    assert task["status"] == "running"
