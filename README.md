# Subscription Cancellation Agent — Backend

FastAPI backend for an AI agent that cancels subscriptions (Netflix, Spotify, …) on a
user's behalf. Users submit a request, a Claude-backed planner produces ordered browser
steps, irreversible steps wait for explicit user approval, and everything is written to an
append-only audit log.

**Status:** foundation only. The browser execution agent is not built yet.

## Layout

```
app/
  api/        FastAPI routers (auth, tasks), request/response schemas, auth dependency
  models/     SQLAlchemy 2 models: User, Task, TaskStep, AuditLog
  services/   security (argon2 + JWT), planner (Claude), tasks (lifecycle),
              audit (append), redaction (credential scrubbing), oauth (STUB)
  agents/     browser executor interface (STUB)
alembic/      migrations (0001 creates schema + audit-log append-only triggers)
tests/        pytest suite (runs against real Postgres; Anthropic is mocked)
```

## Running locally

Requires Python 3.12, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cp .env.example .env            # then set JWT_SECRET (32+ chars) and ANTHROPIC_API_KEY
docker compose up -d db         # Postgres 16 on :5432 (also creates subcancel_test)
uv sync                         # installs runtime + dev dependencies into .venv
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

Open http://localhost:8000/docs for the interactive API.

### Tests and lint

```bash
uv run pytest                   # uses TEST_DATABASE_URL (defaults to subcancel_test)
uv run ruff check . && uv run ruff format --check .
```

The test suite **drops and recreates the `public` schema** of the test database, then runs
the Alembic migration, so never point `TEST_DATABASE_URL` at a database you care about.

## API

| Method | Path | Notes |
|---|---|---|
| POST | `/auth/signup` | `{email, password}` → JWT |
| POST | `/auth/login` | `{email, password}` → JWT |
| GET | `/auth/me` | current user |
| GET | `/auth/oauth/{google,microsoft}/{start,callback}` | **stub, returns 501** |
| POST | `/tasks` | `{service_name, notes?}` → creates and plans the task |
| GET | `/tasks` | your tasks |
| GET | `/tasks/{id}` | task with steps and audit log |
| POST | `/tasks/{id}/approve` | `{step_id}` |
| POST | `/tasks/{id}/reject` | `{step_id, reason?}` |

All `/tasks` routes require `Authorization: Bearer <token>` and only expose the caller's tasks.

## Task lifecycle

```
pending → planning → awaiting_approval → running → (succeeded | failed | needs_human)
                   ↘ failed (planner error)       ↑ no gated steps: straight to running
```

- `POST /tasks` plans synchronously. Each step gets `requires_approval`; gated steps start
  as `awaiting_approval`.
- A step is gated if the model marks it `irreversible`, **or** its action is
  `cancel_subscription` / `make_payment` / `delete_data`, **or** it is a click/form/select
  whose text mentions cancel, pay, purchase, delete, confirm, subscribe, etc. The server rules
  apply even when the model says a step is safe.
- Approving the last gated step moves the task to `running` (queued for the future executor).
  Rejecting any gated step fails the task and marks the remaining steps `skipped`.

## Audit log

`audit_logs` is append-only. The API has no update or delete routes, and migration 0001
installs Postgres triggers that raise on `UPDATE`, `DELETE` and `TRUNCATE`, whatever
code path tries them. Entries are written for task creation, every status change, every
plan created or failed, and every approval or rejection. Payloads go through the
credential redactor first.

## Secrets handling

- Passwords are hashed with argon2; plaintext is never stored or logged.
- `ANTHROPIC_API_KEY` and `JWT_SECRET` come from the environment only.
- User notes are scrubbed of password/token/card-number patterns before they are stored,
  sent to the planner, or written to the audit log. The planner prompt never includes the
  user's email or any credentials, and tells the model never to ask for them.
- Planner API errors are logged with status code and request id only.

## Planner

`app/services/planner.py` calls Claude (`PLANNER_MODEL`, default `claude-opus-5-5`) through
`client.beta.messages.parse` with a Pydantic `Plan` schema (structured outputs), adaptive
thinking, and server-side refusal fallbacks (`fallbacks="default"`). The result is
validated again with Pydantic. A refusal, a truncated reply, or an API error marks the task
`failed` and logs `plan_failed`.

## Stubbed / not yet built

- **Browser execution agent** (`app/agents/browser.py`): only the interface. It must
  re-check that each gated step is `approved` before running it.
- **Gmail/Outlook OAuth** (`app/services/oauth.py`, `/auth/oauth/*`): returns 501. The
  planned flow is documented in the module. `users.password_hash` is nullable for it.
- Planning runs inside the request. Move it to a background worker before production.
