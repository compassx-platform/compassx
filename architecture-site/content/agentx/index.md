# AgentX

AgentX is a private assistant for one signed-in user in one workspace. Each eligible user gets their own profile, main thread, channels, tasks, briefs, routines, memory, and settings. A workspace admin does not read another person's AgentX rows.

Every turn runs in the CompassX backend process. `run_turn` loads the profile, the channel, recent messages, memory, and open tasks, then calls the selected AI Gateway model through `AgentXGateway` and `GatewayService.chat_complete`. The UI never talks to a sandbox. The AgentX package does not import `sandbox_service`, Docker, or Kubernetes, and it does not start a container.

The HTTP surface is `/api/v1/agentx`. `main.py` includes `app.agentx.routes.router`. Tables live on the system database, schema `agentx`, created by Alembic revision `0019_agentx_module`. A background worker starts with the FastAPI app and ticks every 60 seconds. It does not use Airflow.

This module does not register a workspace agent tool. There is no Tools page. The turn loop offers in-process tool definitions such as `catalog.search`, `sql.read`, `jobs.run`, `dashboards.list`, `files.list`, `documents.list`, `agents.list`, `search.workspace`, and `memory.write`. `needs_approval` classifies those names. `tools.execute` currently returns a stub result for CompassX tools and does not start a container or a remote runtime. `memory.write` stores a private AgentX note.

## HTTP

Prefix: `/api/v1/agentx`.

- `GET /profile` — get or create the caller's profile
- `PATCH /profile` — model, brief time, timezone, check-in interval, pause
- `GET /models` — active AI Gateway models for the workspace
- `GET /channels`, `POST /channels`
- `GET /channels/{id}/messages`, `POST /channels/{id}/messages`
- `GET /tasks`, `POST /tasks`, `PATCH /tasks/{id}`
- `GET /approvals`, `POST /approvals/{id}/approve`, `POST /approvals/{id}/deny`
- `GET /briefs`
- `GET /routines`, `POST /routines`, `PATCH /routines/{id}`, `DELETE /routines/{id}`
- `GET /memory`
- `POST /connectors/{connector_id}/{method}`

`POST /channels/{id}/messages` streams turn events as server-sent events. `GET /memory` lists the caller's notes. There is no get-by-id memory route.

## Access

Every route calls `require_agentx_user`. An account admin, or a workspace role `admin`, `workspace_admin`, or `workspace_developer`, may use AgentX. Anyone else receives HTTP 403 `AgentX is available to workspace admins and developers.`

Every query is filtered by `workspace_id` and `user_id`. A missing channel, task, approval, or routine for this user in this workspace is HTTP 404 with the object name, such as `channel not found`. `PATCH /profile` returns HTTP 404 `profile not found` when the profile is absent. `GET /profile`, `GET /briefs`, and `GET /memory` list or create; they do not look up a memory or brief id.

On first open, `GetProfile` creates the profile and a main channel named `Thread`. The default model is the workspace default active AI Gateway endpoint, then an account-wide default, then the first active endpoint. `GET /models` lists those active endpoints.

## Runtime

`POST /channels/{id}/messages` streams turn events as server-sent events. An empty message is HTTP 400 `Message is empty.` A missing or inactive selected model is HTTP 400 `The selected AgentX model is not available.` AgentX does not fall back to a sandbox, Agent Runtime, or a different runtime.

A turn may take up to four model steps. The turn loop classifies tool names with `needs_approval`. Reads, searches, and drafts run without a prompt. Create, update, delete, write, run, publish, start, cancel, and any other tool that is not a known read wait for approval. `tools.execute` currently returns a stub result such as `ok`, `stub`, `tool`, and `arguments`. It does not change workspace catalog rows, jobs, or notebooks.

When a write waits, AgentX writes an `agentx_approvals` row, sets the task to `waiting`, and posts an approval card. **Approve** runs the stored tool, which is still the stub today, and resumes the turn. **Deny** records the denial, denies sibling pending approvals on that task, and sets the task to `failed`. Other tasks keep running.

A new user message is accepted into the thread while an approval is pending. That message does not auto-approve the waiting action.

If the client disconnects, the worker thread keeps the turn so writes already persisted stay.

## Briefs, check-ins, and routines

Default brief time is `08:00`. Default check-in interval is 180 minutes. An empty timezone means UTC. Pause stops briefs, check-ins, and routines and keeps the data. The thread still accepts messages.

A due brief or check-in gathers workspace activity and the signed-in user's own work, writes an `agentx_briefs` row, and posts a system note on the main thread. A failed brief is stored with `status` `failed` and is retried on the check-in interval.

A due routine runs as a turn on the main thread unless the routine names a channel. A write still creates an approval. A failed routine posts `Routine failed [{id}]:` and retries after the check-in interval.

## Connector port

`AgentXConnector` defines `id`, `label`, `list_signals`, and `read`. The registry is empty. `POST /connectors/{connector_id}/{method}` returns HTTP 501 `Connected apps are not available in AgentX yet.`

## Files

- `app/agentx/routes.py` — HTTP facade. The logger is `app.agentx.routes`
- `app/agentx/access.py` — `require_agentx_user` and `load_owned`
- `app/agentx/errors.py` — 403, 404, 400, and 501 detail strings
- `app/agentx/ids.py` — `new_id`
- `app/agentx/models.py` — system tables
- `app/agentx/schemas.py` — request and response models
- `app/agentx/profile/application/` — get profile, patch profile, list models
- `app/agentx/channels/application/` — list and create channels, list messages
- `app/agentx/tasks/application/` — list, create, and patch tasks
- `app/agentx/approvals/application/` — list approvals
- `app/agentx/briefs/application/` — list briefs
- `app/agentx/routines/application/` — list, create, patch, and delete routines
- `app/agentx/routines/schedule.py` — cron and interval next-run
- `app/agentx/memory/application/` — list memory
- `app/agentx/runtime/turn.py` — `run_turn`
- `app/agentx/runtime/approvals.py` — `needs_approval`
- `app/agentx/runtime/resolve_approval.py` — approve and deny
- `app/agentx/runtime/gateway.py` — AI Gateway call
- `app/agentx/runtime/tools.py` — in-process tool stubs
- `app/agentx/worker.py` — briefs, check-ins, and routines
- `app/agentx/signals.py` — workspace and user signals
- `app/agentx/connectors.py` — `AgentXConnector` port
- `backend/alembic_system/versions/0019_agentx_module.py` — `agentx` schema
- `frontend/src/modules/agentx` — pages, hooks, and API
- `frontend/src/lib/appNavigation.ts` — app id `agentx`
- `frontend/src/components/layout/AppShell.tsx` — switcher
- `frontend/src/App.tsx` — AgentX routes

## Pages

- [Screen](screen.md)
- [Test cases](test-cases.md)
