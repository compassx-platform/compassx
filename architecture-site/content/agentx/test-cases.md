# Test cases

These are product checks. Run them in a workspace that has at least one active AI Gateway model. Sign in as a workspace admin or a workspace developer unless a case says otherwise. Repeat the access cases as a second eligible user, and as a member or a viewer.

`tools.execute` currently returns a stub result. A read or an approved write does not change workspace catalog rows, jobs, or notebooks. When `execute` is wired to CompassX, run the later real-tools case.

## Switcher and access

Sign in as an account admin, a workspace admin, or a workspace developer and open a workspace.

The app switcher should offer Platform, Apps, Portal, and AgentX.

Sign in as a workspace member or a viewer.

The switcher should offer Portal only. Opening `/w/{slug}/agentx/home` should send you to Portal. `GET /api/v1/agentx/profile` should return HTTP 403 and `AgentX is available to workspace admins and developers.`

## Open the main thread

Choose AgentX, or open `/w/{slug}/agentx/home`.

The shell title should be `Thread`. The sidebar should show Thread, Channels, Tasks, Briefs, Routines, and Settings. The first open should create your profile and the main thread. The heading should be **Thread**.

## Private per-user state

Sign in as user A, send a message, and note a task. Sign in as user B in the same workspace.

User B should not see user A's thread, tasks, or memory. `GET /api/v1/agentx/memory` and the other list routes should return only user B's rows. Asking for user A's channel id should return HTTP 404 `channel not found`.

## Model picker

On the thread, open the **Model** picker.

You should see the active AI Gateway models for the workspace. Choosing one should keep that model on the next send. Settings should show the same model. A missing or inactive model should fail the turn with `The selected AgentX model is not available.`

## Send a message

Type a question, such as a catalog search, and choose **Send**.

You should see your message, then `AgentX is working…`, then the AgentX reply. If the model answers with text only, that is a pass. If the model calls a read tool such as `catalog.search`, the turn should not show an approval card. The tool currently returns a stub result and does not change the workspace catalog. An empty send should stay disabled. `POST` with a blank body should return HTTP 400 `Message is empty.`

## Approve or deny a write

Ask AgentX to change workspace state, such as updating a catalog asset or running a job.

If the model answers with text only and never calls a write tool, send a clearer write request. When the model calls a write tool such as `catalog.update` or `jobs.run`, the thread should show **Approval needed** with the action, the target, and the summary. The task should be **Waiting for approval**. The catalog asset or job should stay unchanged while the card is pending.

Choose **Approve**. The approval should resolve and the turn should continue. The stored tool currently returns a stub result. The catalog asset or job should still be unchanged.

On a second write, choose **Deny**. That action should stop and the task should show **Failed**. The catalog asset or job should stay unchanged.

## New message while approval is pending

Leave a write approval pending. Send another message on the same thread.

The new message should appear in the thread. The pending card should stay pending. The new message should not approve the waiting action.

## Pause background work

Open Settings, check **Pause background work**, and choose **Save settings**.

You should see `AgentX settings saved.` The thread should say `Background work is paused. The thread still accepts messages.` A due brief, check-in, or routine should not run while pause is on. Uncheck pause and save. Background work should resume.

`PATCH /api/v1/agentx/profile` with `brief_time` `8:00` should return HTTP 400 `brief_time must be HH:MM.` An unknown timezone should return `timezone must be a valid IANA name.` A check-in interval of `0` should return HTTP 422. A check-in interval of `10081` should return HTTP 400 `check_in_interval_minutes must be a positive integer.`

## Briefs and check-ins

Leave pause off. Wait until the brief time, or set the brief time to the current local time and wait for the worker tick.

**Briefs** should show a **Morning brief** or a **Check-in**. The body should name workspace activity and your own work when those signals exist, or `No new workspace or personal activity.` The same note should appear on the main thread.

## Routines

Create a routine titled `Weekday job summary` with instruction `Summarize failed jobs` and schedule `every day`.

You should see `Routine created.` The row should show `enabled` and a next run. After it runs, the instruction should appear on the chosen channel. **Disable** should show `paused`. **Delete** should ask `Delete routine "Weekday job summary"?` and then show `Routine deleted.`

## Channels

Open **Channels**, leave the name blank, and choose **Create**.

You should see `Channel name is required.` Enter `Launch notes` and create it. You should see `Created Launch notes.` and the topic thread. The main thread should still exist.

## No sandbox

Create a profile, send a message, wait for a brief, and run a routine.

The AgentX paths should not start a sandbox, a Docker container, or a Kubernetes pod. Compute sandboxes should stay unchanged.

## Connector

Call `POST /api/v1/agentx/connectors/mail/read`.

You should receive HTTP 501 and `Connected apps are not available in AgentX yet.`

## Real CompassX tools

Run this case after `tools.execute` calls CompassX instead of returning a stub.

Send a catalog search. The reply should use real catalog data from this workspace.

Ask AgentX to update a catalog asset or run a job, then choose **Approve**. The named catalog asset or job should change. Choose **Deny** on another write. That catalog asset or job should stay unchanged.
