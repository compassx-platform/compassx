# One chat

Date: 2026-12-15

A workspace member can open a conversation that is not tied to one agent. For each question, Ask searches the assets that person can open, reads the ontology, chooses one source, and asks one agent when an agent fits. If that agent cannot reach its data, Ask runs the chosen dashboard's own dataset SQL, or a direct read-only query when no dashboard was chosen, and writes the answer from those results. The agent's own chats stay as they are.

This slice is the question path. Discover, documents, schedules, file upload, web search, Slack, and calling more than one agent for a single message wait.

## What the person sees

The page is Ask, at `/w/:workspaceSlug/ask` and `/w/:workspaceSlug/ask/:conversationId`. Any workspace member can open it. A person can read and send messages only in conversations they created.

Each turn shows a thought trail, then one result.

The thought trail, in this order:

1. How many dashboards, agents, tables, and notebooks matched, and the name of each match, up to 15 per type.
2. How many ontology snippets matched, and one line from each, up to 20.
3. One sentence naming the source it chose and why. The reason uses the snippets, such as a site being a wind site, so a wind dashboard is the source.
4. When it asks an agent: the agent name and the exact question it sent.
5. When the agent cannot answer: one sentence saying so, then the dashboard whose logic it will run.
6. Each warehouse statement, with the tables it used. The SQL text sits with the statement, not inside the choice sentence.

The result is then one of:

- **Agent.** The agent's final answer, unchanged, labeled with that agent's name. The agent's tool steps stay in the agent's session and are not drawn in the trail.
- **Clarify.** A question naming the candidate assets. Nothing runs until the person picks one.
- **Query.** A business-language answer, a line chart when the result is a date and one number, the result table, the SQL, the tables, and the snippets that supplied the definition or threshold.
- **Failure.** One plain sentence. That turn stops. This is only for a decision that cannot be parsed, an agent the person cannot use, or a query path that still fails after the fallback.

A later message searches again. Calling the same agent continues that agent's session, so the agent remembers its earlier tool work. The person still reads the answer inside Ask.

## Search

Before the decision, Ask searches only assets the caller can browse.

| Type | What is matched | What the decision receives |
| --- | --- | --- |
| Dashboard | name, dataset names | id, name, dataset names. At most 15 |
| Agent | name, description | id, name, description. At most 15 |
| Table | catalog, schema, name, comment | full name and comment. At most 15 |
| Notebook | name | id and name. At most 15 |
| Snippet | title, full name, body, through the existing snippet list | id, title, and the first line of the body. At most 20 |

A match is a case-insensitive token from the question appearing in one of those fields. Tokens of three characters or fewer are ignored, as are these words: data, last, days, day, over, the, what, how, for, with. The thought shows the match count and the names. Assets the caller cannot browse are omitted, not listed as locked.

The decision also receives the last 12 Ask messages in this conversation, each trimmed to 2,000 characters. The model is the workspace default gateway model.

## Decision

The reply is JSON with one action:

| Action | Fields | When |
| --- | --- | --- |
| `ask_agent` | `agent_id`, `dashboard_id`, `question` | One agent fits. `question` is a concrete question with the entity, the metric, and the time window. `dashboard_id` is the dashboard whose subject matches, or empty |
| `use_dashboard` | `dashboard_id` | No agent fits, and one dashboard's datasets cover the question |
| `query` | none | No agent and no dashboard fit |
| `clarify` | `asset_ids`, `prompt` | Two candidates still fit after the snippets are applied |

Snippets decide the domain before Ask asks the person. A wind definition selects the wind dashboard over the solar dashboard. When two dashboards are the same report at two versions, Ask prefers the higher version token in the name. `clarify` is used only when the snippets do not separate the candidates.

A decision that names an agent or dashboard the caller cannot browse stores "You don't have access to that source." and does not run SQL. A response that is not valid JSON, or that names an unknown action, is sent back once with the parse error. A second failure stores "Ask could not decide how to answer."

Choosing a clarify option sends a user message with that asset's name. The server then runs `ask_agent` or `use_dashboard` for that id without another decision. A typed follow-up searches again.

## Agent call

Ask stores its own conversation. `ai.chat_sessions.agent_id` is required, so an Ask thread is not a `ChatSession`.

Tables, schema `ai`:

- `ask_conversations`: `id`, `workspace_id`, `user_id`, `title`, `created_at`, `updated_at`
- `ask_messages`: `id`, `conversation_id`, `role` (`user` or `assistant`), `content`, `kind` (`agent`, `clarify`, `query`, or `error`), `agent_id`, `agent_name`, `child_session_id`, `sql`, `result` (JSON), `trace` (JSON), `created_at`
- `ask_agent_sessions`: `conversation_id`, `agent_id`, `chat_session_id`, unique on (`conversation_id`, `agent_id`)

The first call to an agent creates a normal `ChatSession` for that agent and the same user, and saves the link. A later call reuses it. The server appends the decision's `question` as the user message and runs the existing agent orchestrator to completion. The visible answer is that run's final assistant text. Ask does not rewrite it. The message stores the same `trace` as a query result, with an empty fallback and no statements. The existing `invoke_agent` tool is not used.

The agent uses its own model, persona, skills, and tools.

These outcomes are not a successful answer. Ask keeps the thought trail, says the agent could not answer, and continues to that turn's dashboard when `dashboard_id` is set. When no dashboard was chosen, it continues to the query path.

| Outcome | Trail sentence |
| --- | --- |
| The agent is paused | "{name} is paused." |
| The agent has no model | "{name} has no model configured." |
| The orchestrator returns an error | The error text |
| The run ends with no assistant text | "{name} finished without an answer." |

An agent is not retried. A source the caller cannot browse never reaches this fallback.

## Dashboard and query

`use_dashboard`, and an agent fallback that has a `dashboard_id`, load that dashboard's datasets. The caller must be able to browse the dashboard. Ask runs the dataset SQL through the existing dashboard SQL path, as the signed-in user. It may add a filter for the entity and the time window named in the question. It does not replace the dataset's measure. When the dataset SQL has no place for those filters, Ask runs it unchanged, then runs one following `SELECT` that applies the entity and the window.

The direct `query` action is the same warehouse path without a dataset. The writer receives the matched tables, up to 12 columns each (name, type, comment), the matched snippets, and the last 12 Ask messages. It writes the statements itself.

Either path runs at most 6 statements. Each statement is one `SELECT` or `WITH`. An empty statement, a second statement inside one string, or any other statement is rejected before it runs. The result of each statement is capped at 200 rows. The warehouse's existing timeout applies. The answer table and chart use the last statement. Earlier statements are the confirmation steps and appear in the trail with their tables.

`result` is `{columns: string[], rows: array[]}`. When the last result has one date or timestamp column, one numeric column, and at least two rows, `trace.chart` is `line` and the page draws that chart. Otherwise `trace.chart` is empty. `trace` also stores the search lists, the snippet lines, the choice sentence, the asked agent and question, the fallback sentence, and each statement with its tables.

A statement that returns zero rows is a successful query. The answer says the window had no rows.

A warehouse error is returned to the writer once, and only on the direct `query` path. Dataset SQL is not rewritten after an engine error. A second failure, a dataset error, an empty match list on the direct path, a missing default warehouse, or a stopped default warehouse stores one sentence: "Ask could not answer from the data." A missing default says "No SQL warehouse is set as the default." A stopped warehouse says "The SQL warehouse is stopped." Ask does not start it.

The answer sentence uses the snippets for definitions and thresholds. It names the grain, the window, and any day in the window that has no row. It ends with one sentence naming the path: the agent that answered, or the dashboard dataset that was run because the agent could not reach its data.

The tables are added in the next `alembic_system` revision. Applying that revision is part of deploying this slice.

## Page

Ask is a workspace navigation item. The page can show the trail as each step is stored, and it renders the result when the turn is stored. Opening Ask shows the person's conversations, newest first. The title is the first message trimmed to 80 characters.

## Tests

- A wind snippet selects the wind dashboard and its agent, and the solar dashboard is not asked.
- The higher version of two same-named dashboards is chosen.
- Two candidates that the snippets do not separate produce `clarify`, and no session is created until one is chosen.
- `ask_agent` continues the linked session and stores the agent's final text unchanged.
- A second message to the same agent uses the same `chat_session_id`.
- An agent error with a chosen dashboard stores the trail sentence and then runs that dashboard's dataset SQL, without replacing the measure.
- An agent error with no dashboard uses the direct query path.
- A decision that names a source the caller cannot browse stores the access sentence and runs no SQL.
- `INSERT`, two statements in one string, and an empty statement are rejected before the warehouse runs.
- The seventh statement is not run.
- A date-and-number result is marked for a line chart. A zero-row result is stored as `kind=query`.
