# Screen

AgentX is the app id `agentx` in `frontend/src/lib/appNavigation.ts`. A workspace URL is `/w/{slug}/agentx/...`. The default path is `/home`. The AgentX home is the thread. The Agent Copilot button stays in the top bar.

## Switcher

`AppShell` shows the app switcher from the current role. An account admin, a workspace admin, or a workspace developer sees Platform, Apps, Portal, and AgentX. Any other member sees only Portal.

`canAccessAgentX` uses the same roles. A member or a viewer who opens `/w/{slug}/agentx/...` is sent to Portal. While identity is still loading, the page shows a spinner.

The CompassX top bar, workspace switcher, and app switcher stay. The profile menu item **Workspace Settings** opens `/workspace-settings` while AgentX is active. The sidebar **Settings** item opens the AgentX settings page at `/settings`.

## Sidebar

The AgentX sidebar is one group:

- Thread
- Channels
- Tasks
- Briefs
- Routines
- Settings

The shell title is `Thread` on home, then `Channels`, `Tasks`, `Briefs`, `Routines`, and `Settings`. A path that is not allowed for AgentX returns to `/home`. Channels, Tasks, Briefs, and Routines opened under another app return to that app's default path.

## Home

`/w/{slug}/agentx/home` renders `AgentXHomePage`. With no `channel` query, the page opens the main thread. The heading is **Thread**. The subtitle is `Your ongoing AgentX conversation.` A topic channel uses `?channel={id}`. Its heading is the channel name. The subtitle is `A named AgentX work stream that shares private memory with the main thread.`

While the profile, channels, messages, approvals, or tasks load, the text is `Loading thread…`. A load failure shows **Could not load the thread** and the API error. An unknown channel id shows **Channel not found** and `Open Channels and pick a work stream.`

An empty thread shows **No messages yet** and `Briefs, check-ins, and task results will appear in this thread.` User bubbles are labeled `You`. Assistant bubbles are labeled `AgentX`. System notes are labeled `System`. A tool event during a send shows `Used {name}`. While a turn is in flight, the text is `AgentX is working…`.

When the profile is paused, the page shows `Background work is paused. The thread still accepts messages.`

Home refetches the profile, messages, tasks, approvals, and briefs every 5 seconds so briefs, check-ins, and routine notes appear without a reload. The channels query does not poll.

## Composer

The placeholder is `Message AgentX… (Enter to send, Shift+Enter for newline)`. **Send** posts `POST /api/v1/agentx/channels/{id}/messages` and reads the event stream. Send stays disabled until a model is selected and the message is not empty.

The **Model** picker lists active AI Gateway models. A default model is marked `(default)`. An empty list shows `No gateway models`. Choosing a model patches the profile.

## Approvals

A pending card is titled **Approval needed**. It shows the summary, then the action and the target. **Approve** calls `POST /approvals/{id}/approve`. **Deny** calls `POST /approvals/{id}/deny`. After either choice the thread reloads.

## Channels

The heading is **Channels**. The subtitle is `Named work streams that share the same private memory as the main thread.` The name placeholder is `New channel name`. **Create** with a blank name toasts `Channel name is required.` A successful create toasts `Created {name}.` and opens that channel on the thread.

The main channel is listed first as `Thread` or the stored name, with the caption `Main thread`. Topic channels show `Topic channel`. With no topic channels, the page shows **No channels yet** and `Create a channel when you want a separate work stream. The main thread always exists.`

## Tasks

The heading is **Tasks**. The subtitle is `Active, waiting, saved, and completed AgentX work.` Groups are Active, Waiting for approval, Saved, Done, and Failed. An empty list shows **No tasks yet** and `Tasks AgentX is working on will show up here.`

Opening a task shows its steps, or `No steps recorded yet.` An active or waiting task can be saved. **Save** toasts `Task saved.` **Open thread** returns to that task's channel. An active, waiting, or saved task can be steered. An empty steer toasts `Enter a steering message.` A successful steer toasts `Steering message sent.` and opens the thread.

## Briefs

The heading is **Briefs**. The subtitle is `Morning briefs and later check-ins.` An empty list shows **No briefs yet** and `Morning briefs and check-ins will appear here.` Each card is titled `Morning brief` or `Check-in` and shows `ready` or `failed`. An empty body shows `No brief text.`

## Routines

The heading is **Routines**. The subtitle is `Repeating work you asked AgentX to run.` The form asks for Title, Instruction, Schedule, and Channel. The schedule default is `0 8 * * 1-5`. The schedule placeholder is `0 8 * * 1-5 or every day`. Channel defaults to **Main thread**. **Create routine** with a blank title, instruction, or schedule toasts `Title, instruction, and schedule are required.` Success toasts `Routine created.`

An empty list shows **No routines yet** and `Repeating requests such as weekday job summaries will appear here.` A row shows the schedule, `enabled` or `paused`, the instruction, and `Next run` and `Last run`. **Disable** and **Enable** patch the routine. **Delete** asks `Delete routine "{title}"?` Success toasts `Routine deleted.`

## Settings

The heading is **Settings**. The subtitle is `Model, brief time, timezone, check-in interval, and background pause.` Fields are Model, Brief time, Timezone, Check-in interval (minutes), and **Pause background work**. The timezone placeholder is `UTC if empty, e.g. Asia/Kolkata`. A check-in interval that is not a positive integer toasts `Check-in interval must be a positive number of minutes.` **Save settings** toasts `AgentX settings saved.` The API rejects a bad brief time with `brief_time must be HH:MM.` and an unknown timezone with `timezone must be a valid IANA name.` A check-in interval of `0` is HTTP 422. An interval that passes the schema check but is outside 1 to 10080, such as `10081`, is HTTP 400 `check_in_interval_minutes must be a positive integer.`
