from sqlalchemy import select

from app.models import Task


def test_create_task_plans_and_awaits_approval(client, auth_headers):
    resp = client.post("/tasks", json={"service_name": "Netflix"}, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    task = resp.json()

    assert task["service_name"] == "Netflix"
    assert task["status"] == "awaiting_approval"
    assert [s["order"] for s in task["steps"]] == [1, 2, 3, 4, 5]
    gated = [s for s in task["steps"] if s["requires_approval"]]
    assert [s["action"] for s in gated] == ["cancel_subscription"]
    assert gated[0]["status"] == "awaiting_approval"

    events = [a["event"] for a in task["audit_logs"]]
    assert events[0] == "task_created"
    assert "plan_created" in events


def test_create_task_requires_auth(client):
    assert client.post("/tasks", json={"service_name": "Netflix"}).status_code == 401


def test_create_task_validates_input(client, auth_headers):
    resp = client.post("/tasks", json={"service_name": ""}, headers=auth_headers)
    assert resp.status_code == 422


def test_list_and_get_only_own_tasks(client, make_user):
    alice = make_user("alice@example.com")
    bob = make_user("bob@example.com")
    task_id = client.post("/tasks", json={"service_name": "Spotify"}, headers=alice).json()["id"]

    assert [t["id"] for t in client.get("/tasks", headers=alice).json()] == [task_id]
    assert client.get("/tasks", headers=bob).json() == []

    detail = client.get(f"/tasks/{task_id}", headers=alice)
    assert detail.status_code == 200
    assert detail.json()["steps"] and detail.json()["audit_logs"]
    assert client.get(f"/tasks/{task_id}", headers=bob).status_code == 404


def test_notes_are_redacted_before_storage_and_prompt(client, auth_headers, db, anthropic_client):
    notes = "I signed up via the website. password: hunter2-supersecret"
    resp = client.post(
        "/tasks", json={"service_name": "Hulu", "notes": notes}, headers=auth_headers
    )
    assert resp.status_code == 201

    stored = db.scalar(select(Task).where(Task.id == resp.json()["id"]))
    assert "hunter2" not in (stored.notes or "")

    prompt = str(anthropic_client.beta.messages.parse.call_args.kwargs["messages"])
    assert "hunter2" not in prompt
    assert "[REDACTED]" in prompt
    assert "alice@example.com" not in prompt  # no user PII in prompts
    assert "hunter2" not in resp.text  # nor in the audit log / response
