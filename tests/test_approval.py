import pytest

from app.services.planner import Plan, PlannedStep, StepAction
from tests.conftest import fake_response


@pytest.fixture
def two_gate_plan(anthropic_client):
    anthropic_client.beta.messages.parse.return_value = fake_response(
        Plan(
            steps=[
                PlannedStep(
                    action=StepAction.NAVIGATE, description="Open billing", irreversible=False
                ),
                PlannedStep(
                    action=StepAction.MAKE_PAYMENT,
                    description="Pay final balance",
                    irreversible=True,
                ),
                PlannedStep(
                    action=StepAction.CANCEL_SUBSCRIPTION,
                    description="Cancel plan",
                    irreversible=True,
                ),
            ]
        )
    )


def _create(client, headers):
    return client.post("/tasks", json={"service_name": "Gym"}, headers=headers).json()


def _gated_ids(task):
    return [s["id"] for s in task["steps"] if s["status"] == "awaiting_approval"]


def test_approving_all_gated_steps_moves_task_to_running(client, auth_headers, two_gate_plan):
    task = _create(client, auth_headers)
    first, second = _gated_ids(task)

    resp = client.post(
        f"/tasks/{task['id']}/approve", json={"step_id": first}, headers=auth_headers
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "awaiting_approval"

    resp = client.post(
        f"/tasks/{task['id']}/approve", json={"step_id": second}, headers=auth_headers
    )
    body = resp.json()
    assert body["status"] == "running"
    assert {s["status"] for s in body["steps"] if s["requires_approval"]} == {"approved"}
    approvals = [a for a in body["audit_logs"] if a["event"] == "step_approved"]
    assert len(approvals) == 2 and all(a["actor"] == "user" for a in approvals)


def test_approving_non_gated_step_conflicts(client, auth_headers):
    task = _create(client, auth_headers)
    ungated = next(s["id"] for s in task["steps"] if not s["requires_approval"])
    resp = client.post(
        f"/tasks/{task['id']}/approve", json={"step_id": ungated}, headers=auth_headers
    )
    assert resp.status_code == 409


def test_approving_twice_conflicts(client, auth_headers):
    task = _create(client, auth_headers)
    (gated,) = _gated_ids(task)
    url = f"/tasks/{task['id']}/approve"
    assert client.post(url, json={"step_id": gated}, headers=auth_headers).status_code == 200
    assert client.post(url, json={"step_id": gated}, headers=auth_headers).status_code == 409


def test_reject_fails_task_and_skips_remaining(client, auth_headers, two_gate_plan):
    task = _create(client, auth_headers)
    first, second = _gated_ids(task)

    resp = client.post(
        f"/tasks/{task['id']}/reject",
        json={"step_id": first, "reason": "I changed my mind"},
        headers=auth_headers,
    )
    body = resp.json()
    assert resp.status_code == 200
    assert body["status"] == "failed"
    statuses = {s["id"]: s["status"] for s in body["steps"]}
    assert statuses[first] == "rejected"
    assert statuses[second] == "skipped"
    rejected = [a for a in body["audit_logs"] if a["event"] == "step_rejected"]
    assert rejected[0]["payload"]["reason"] == "I changed my mind"

    again = client.post(
        f"/tasks/{task['id']}/approve", json={"step_id": second}, headers=auth_headers
    )
    assert again.status_code == 409


def test_cannot_approve_another_users_task(client, make_user):
    alice = make_user("alice@example.com")
    mallory = make_user("mallory@example.com")
    task = _create(client, alice)
    (gated,) = _gated_ids(task)
    resp = client.post(f"/tasks/{task['id']}/approve", json={"step_id": gated}, headers=mallory)
    assert resp.status_code == 404
