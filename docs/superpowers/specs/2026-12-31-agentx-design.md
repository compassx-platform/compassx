# AgentX

Date: 2026-12-31

CompassX gets a new app, **AgentX**: a private, Duet-style assistant for each account admin, workspace admin, and workspace developer. AgentX comes to the user with briefs and check-ins, keeps a task list, and runs work in the CompassX backend process. It does not start Docker, Kubernetes, a sandbox, or a container.

## Goals

- Add **AgentX** to the app switcher beside Platform, Apps, and Portal.
- Give each eligible user one private AgentX per workspace: main thread, channels, tasks, briefs, routines, memory, and settings.
- Run every AgentX turn in the backend process. The user picks any available AI Gateway model.
- Watch workspace activity and the signed-in user's own work for the morning brief and periodic check-ins.
- Ask before writes and runs. Reads, searches, and drafts proceed.
- Leave a connector port so email, calendar, chat, and other connected apps can plug in later.

## Non-goals for this release

- Email, calendar, Slack, and other external connectors.
- A browser, Chromium, Playwright, or reuse of the Agent Runtime host browser.
- Docker, Kubernetes, sandbox, or container execution for AgentX.
- Access for workspace members or viewers.
- Changing Agent Runtime, Nova, or workspace Agents.
- Shared or multiplayer AgentX threads.
- Phone calls, SMS, purchases, or computer use on the user's machine.

## Architecture

AgentX is a first-class product module beside Agents and Agent Runtime.

```
Browser AgentX UI
  -> /w/:workspaceSlug/agentx/...
  -> /api/v1/agentx  (workspace JWT + X-Workspace-Slug)
    -> role check: account admin, workspace admin, or workspace developer
    -> per-user AgentX profile
    -> in-process turn loop
    -> AI Gateway (user-selected model)
    -> approval gate
    -> CompassX tools
    -> background worker (briefs, check-ins, routines)
    -> AgentXConnector port (no implementations in this release)
```

The UI never talks to a sandbox. The backend never calls `sandbox_service`, Docker, or Kubernetes for AgentX.

Workspace isolation uses the existing gate: `WorkspaceMiddleware`, `get_current_user`, and `X-Workspace-Slug`. Every query is filtered by `workspace_id` and `user_id`.

Frontend routes live under `/w/:workspaceSlug/agentx`. Backend tables live on the system database, schema `agentx`, with an Alembic revision in `alembic_system`.

## Access

The app switcher shows AgentX to the same people who already see Platform and Apps:

- account admin
- workspace admin
- workspace developer

A workspace member or viewer does not see AgentX. Direct URLs and APIs return HTTP 403 `AgentX is available to workspace admins and developers.`

Each eligible user sees only their own AgentX in that workspace. Workspace admins do not read another person's AgentX thread, tasks, or memory.

## App shell

`APP_IDS` becomes `platform`, `apps`, `portal`, `agentx`.

| Item | Value |
| --- | --- |
| App id | `agentx` |
| Label | AgentX |
| Default path | `/home` |
| Home | Main thread |

AgentX sidebar:

- Thread
- Channels
- Tasks
- Briefs
- Routines
- Settings

The existing CompassX top bar, workspace switcher, and app switcher stay. Opening AgentX does not open the Nova side panel as the AgentX home.

## Screens

**Thread.** Default home. One ongoing conversation. Briefs, check-ins, task results, and approval cards appear here. The composer includes a model picker fed by the workspace AI Gateway models.

**Channels.** Named work streams. They share the same private memory as the main thread. Creating a channel is optional. The main thread always exists.

**Tasks.** Shared to-do list: active, waiting for approval, saved, and history. Opening a task shows its steps. The user can steer a running task.

**Briefs.** Morning briefs and later check-ins. Each item can link to a notebook, job, dashboard, catalog asset, file, or document.

**Routines.** Repeating work the user asked for, such as `every weekday at 8, summarize failed jobs`.

**Settings.** Selected model, brief time, timezone, check-in interval, and pause for background work.

No browser pane and no connector screens in this release.

## Runtime

AgentX turns run in the CompassX backend process.

On first open, AgentX creates the user's profile and main channel if they do not exist. The default model is the workspace default AI Gateway model. The user can change it in the composer or Settings. The picker lists active gateway models for that workspace.

A turn:

1. Loads the profile, channel, recent messages, memory, and open tasks.
2. Calls the selected AI Gateway model.
3. Runs CompassX tools in-process.
4. Streams events to the UI.
5. Writes the assistant message, task updates, and any approval cards.

AgentX reuses existing CompassX tool implementations where they already run in-process: catalog, SQL warehouse reads, notebooks, jobs, dashboards, files, documents, search, and listing existing agents. It does not start Agent Runtime sessions and does not provision sandboxes.

If the selected model is missing or inactive, the turn fails with `The selected AgentX model is not available.` AgentX does not fall back to a sandbox, Agent Runtime, or a different runtime.

## Approvals

Reads, searches, and drafts proceed without a prompt.

These actions wait for approval:

- create, update, or delete
- SQL writes
- running or publishing a job
- starting or running a notebook
- any other tool that changes workspace state

AgentX creates an `agentx_approvals` row, posts a card in the thread with the action, target, and summary, and pauses that task. **Approve** resumes the turn. **Deny** records the denial and stops that action. Other tasks keep running.

A routine that needs a write still creates an approval. Background work does not skip the gate.

## Briefs, check-ins, and routines

A backend worker starts with the FastAPI app. It does not use Airflow.

Default brief time is 08:00 UTC. Default check-in interval is 3 hours. Both are editable in Settings. Settings also stores an optional IANA timezone; when it is empty, brief time uses UTC. Pause stops briefs, check-ins, and routines and keeps the data.

A due brief or check-in gathers:

- Workspace activity: failed jobs, notebook runs, dashboard changes, catalog updates, and agent sessions.
- The signed-in user's own work: their notebooks, jobs, dashboards, files, documents, and agent chats.

It writes an `agentx_briefs` row and posts a short note in the main thread. Connected-app signals are omitted until connectors exist.

A due routine runs as a turn on the main thread unless the routine names a channel.

## Connector port

`AgentXConnector` defines `id`, `label`, `list_signals`, and `read`. This release registers no connectors. A call to a connector tool returns HTTP 501 `Connected apps are not available in AgentX yet.`

Later connectors feed the same brief, check-in, and tool path. They do not change the runtime or the approval gate.

## Data model

All tables include `workspace_id` and `user_id`. Unique constraints are per workspace and user.

### `agentx_profiles`

- `id` (`axp_` plus 16 hex characters)
- `workspace_id`, `user_id`
- `model_endpoint_id`
- `brief_time` (HH:MM, default `08:00`)
- `timezone` (IANA name, nullable; empty means UTC)
- `check_in_interval_minutes` (default 180)
- `paused` (boolean, default false)
- `created_at`, `updated_at`

Unique on (`workspace_id`, `user_id`).

### `agentx_channels`

- `id` (`axc_` plus 16 hex characters)
- `workspace_id`, `user_id`, `profile_id`
- `kind` (`main` | `topic`)
- `name`
- `created_at`, `updated_at`

One `main` channel per profile.

### `agentx_messages`

- `id` (`axm_` plus 16 hex characters)
- `workspace_id`, `user_id`, `channel_id`
- `role` (`user` | `assistant` | `system`)
- `content`
- `task_id` nullable
- `approval_id` nullable
- `created_at`

### `agentx_tasks`

- `id` (`axt_` plus 16 hex characters)
- `workspace_id`, `user_id`, `profile_id`, `channel_id`
- `title`, `status` (`active` | `waiting` | `saved` | `done` | `failed`)
- `steps` JSON
- `created_at`, `updated_at`

### `agentx_approvals`

- `id` (`axa_` plus 16 hex characters)
- `workspace_id`, `user_id`, `task_id`
- `action`, `target`, `summary`
- `status` (`pending` | `approved` | `denied`)
- `created_at`, `resolved_at`

### `agentx_briefs`

- `id` (`axb_` plus 16 hex characters)
- `workspace_id`, `user_id`, `profile_id`
- `kind` (`morning` | `check_in`)
- `status` (`ready` | `failed`)
- `body`
- `created_at`

### `agentx_routines`

- `id` (`axr_` plus 16 hex characters)
- `workspace_id`, `user_id`, `profile_id`
- `title`, `instruction`
- `schedule` (cron or interval text)
- `channel_id` nullable
- `enabled`
- `next_run_at`, `last_run_at`
- `created_at`, `updated_at`

### `agentx_memory`

- `id` (`axn_` plus 16 hex characters)
- `workspace_id`, `user_id`, `profile_id`
- `note`
- `created_at`, `updated_at`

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

`POST /channels/{id}/messages` streams turn events as server-sent events, matching agent chat. The UI also reads task and approval state from the list endpoints.

## Error handling

- Caller is not an admin or developer: HTTP 403 `AgentX is available to workspace admins and developers.`
- Missing profile, channel, task, approval, brief, or routine for this user in this workspace: HTTP 404 with the object name.
- Selected model missing or inactive: HTTP 400 `The selected AgentX model is not available.`
- Empty message: HTTP 400 `Message is empty.`
- Connector tool: HTTP 501 `Connected apps are not available in AgentX yet.`
- Tool failure: record the failure on the task, post it in the thread, leave other work running.
- Brief or check-in failure: store `status=failed` and retry on the next interval.
- Approval pending: the task stays `waiting`. A new user message is accepted into the thread and does not auto-approve the pending action.

## Testing

Backend:

- Switcher-eligible roles can open AgentX. Members and viewers get 403.
- User A cannot read user B's profile, thread, tasks, or memory.
- Profile create on first open. Model list comes from AI Gateway.
- Read tools run without approval. Write and run tools create a pending approval.
- Approve resumes. Deny stops that action.
- Brief worker writes a morning brief from workspace and user signals.
- Pause stops briefs, check-ins, and routines.
- AgentX create, message, brief, and routine paths never call sandbox, Docker, or Kubernetes APIs.
- Connector tool returns 501.

Frontend:

- App switcher shows AgentX for admins and developers.
- `/w/:slug/agentx/home` opens the main thread.
- User can pick a gateway model, send a message, approve a write, and pause background work.

Architecture site: add an AgentX overview, screen, and test-case pages, and register them in `content/nav.json`. Update Platform screen and test cases so the switcher lists AgentX.

## Files

- `frontend/src/lib/appNavigation.ts` — add `agentx`
- `frontend/src/components/layout/AppShell.tsx` — switcher candidates
- `frontend/src/App.tsx` — AgentX routes
- `frontend/src/modules/agentx/` — pages, API, hooks
- `backend/app/agentx/` — routes, models, turn loop, worker, connector port
- `backend/app/main.py` — mount the AgentX router and start the worker
- `backend/alembic_system/versions/` — `agentx` schema and tables
- `architecture-site/content/agentx/` — overview, screen, test cases
