# One chat

Date: 2026-12-15

A workspace member can open a conversation that is not tied to one agent. Each message does one thing. It calls one agent the person is allowed to see, asks which agent to use, or runs one read-only warehouse query. The agent's own chats stay as they are.

This slice is the question path. Discover, documents, schedules, file upload, web search, Slack, and calling more than one agent for a single message wait.

## What the person sees

The page is Ask, at `/w/:workspaceSlug/ask` and `/w/:workspaceSlug/ask/:conversationId`. It has its own list of conversations and a composer.

A user message is followed by one assistant result:

- **Agent.** The agent's final answer, unchanged, labeled with that agent's name. Tool steps stay in the agent's own session and are not drawn in Ask.
- **Clarify.** A question naming the candidate agents. Nothing runs until the person picks one.
- **Query.** One short sentence, the result table, the SQL, the tables used, and the ontology snippets used.
- **Failure.** One plain sentence. That turn stops.

A later message can call the same agent, a different agent, or the warehouse. Calling the same agent continues that agent's session, so the agent remembers its earlier tool work. The person still reads the answer inside Ask.

## Decision

Each user message makes one structured decision. The model is the workspace default gateway model. Any workspace member can open Ask. A person can read and send messages only in conversations they created.

The prompt receives:

- the new question
- the last 12 Ask messages in this conversation, each trimmed to 2,000 characters
- every agent the caller can browse, as id, name, and description

The reply is JSON with one action:

| Action | Fields | What happens |
| --- | --- | --- |
| `ask_agent` | `agent_id`, `question` | Continue that agent's session with `question` |
| `clarify` | `agent_ids`, `prompt` | Show the prompt and those agents. Do not call an agent or run SQL |
| `query` | none | Run the query path |

`clarify` is required when two or more agents both fit. `query` is required when none fit. A decision that names an agent the caller cannot browse is a failure for that turn, and the query path does not run in its place.

A decision response that is not valid JSON, or that names an unknown action, is sent back to the model once with the parse error. A second failure stores the sentence "Ask could not decide how to answer."

## Agent call

Ask stores its own conversation. `ai.chat_sessions.agent_id` is required, so an Ask thread is not a `ChatSession`.

Tables, schema `ai`:

- `ask_conversations`: `id`, `workspace_id`, `user_id`, `title`, `created_at`, `updated_at`
- `ask_messages`: `id`, `conversation_id`, `role` (`user` or `assistant`), `content`, `kind` (`agent`, `clarify`, `query`, or `error`), `agent_id`, `agent_name`, `child_session_id`, `sql`, `result` (JSON), `citations` (JSON), `created_at`
- `ask_agent_sessions`: `conversation_id`, `agent_id`, `chat_session_id`, unique on (`conversation_id`, `agent_id`)

The first call to an agent creates a normal `ChatSession` for that agent and the same user, and saves the link. A later call to that agent in the same Ask conversation reuses that session.

The server appends the decision's `question` as the user message on that session and runs the existing agent orchestrator to completion. The visible Ask content is that run's final assistant text. Ask does not call the model again to rewrite it. The existing `invoke_agent` tool is not used: it shares the caller's session and returns control to the caller.

The agent uses its own model, persona, skills, and tools. The child session records the tool steps.

These cases store `kind=error` and the sentence below. The name is the agent's name.

| Case | Sentence |
| --- | --- |
| The caller cannot browse the agent | "You don't have access to that agent." Ask does not call it. |
| The agent is paused | "{name} is paused." |
| The agent has no model | "{name} has no model configured." |
| The orchestrator returns an error | The error text, labeled with the agent name |
| The run ends with no assistant text | "{name} finished without an answer." |

An agent failure is not retried and does not fall through to SQL.

## Query

The query path runs when the decision is `query`. One call to the same default gateway model writes one SQL statement. It receives:

- the question and the last 12 Ask messages, each trimmed to 2,000 characters
- up to 20 ontology snippets the caller can already open, ranked for the question by the existing snippet list
- up to 40 tables, preferring names or comments that overlap the question or those snippets, then filling any remainder in name order. Each table includes at most 12 columns (name, type, comment)

An empty catalog list skips the warehouse and stores "Ask could not answer from the data."

The statement runs through the existing warehouse query path as the signed-in user, on the workspace default warehouse. Ask uses the same catalog access as the SQL editor. This slice does not add row filters. When no default warehouse is set, Ask stores "No SQL warehouse is set as the default." A stopped default warehouse stores "The SQL warehouse is stopped." Ask does not start it.

The statement must be one statement, and it must be `SELECT` or `WITH`. Any other statement, an empty statement, or more than one statement is rejected before it runs. The result is capped at 200 rows. The warehouse's existing timeout applies.

A warehouse error, including a statement the parser accepted and the engine rejected, is sent back to the SQL writer once. A second failure stores "Ask could not answer from the data."

A statement that returns zero rows is a successful query. The sentence, the empty table, and the SQL are shown.

The assistant message stores the sentence in `content`, the statement in `sql`, and the rows in `result` as `{columns: string[], rows: array[]}`. `citations` is `{tables: string[], snippets: [{id, text}]}`. A clarify message stores its prompt in `content` and `{agents: [{id, name}]}` in `citations`.

The tables are added in the next `alembic_system` revision. Applying that revision is part of deploying this slice.

## Page

Ask is a workspace navigation item. The page waits until the turn is stored, then renders that message. Opening Ask shows the person's conversations for this workspace, newest first. The first message creates the conversation. The title is the first message trimmed to 80 characters.

A clarify result renders the named agents as choices. Choosing one sends a user message containing that agent's name, and the server calls `ask_agent` for that id without another decision. A typed follow-up goes through the decision again.

Agent results show the agent name and the answer text. Query results show the sentence, a table of at most 200 rows, the SQL, and the citation list. Error results show the one sentence.

## Tests

- A decision of `ask_agent` continues the linked session and stores the agent's final text unchanged, with the agent name.
- A second message to the same agent uses the same `chat_session_id`.
- A decision that names an agent the caller cannot browse stores the access sentence and does not run SQL.
- Two fitting agents produce `clarify`, and no session is created until one is chosen.
- `INSERT`, two statements, and an empty statement are rejected before the warehouse runs.
- A warehouse error is returned to the writer once. The second failure stores the data sentence.
- A zero-row result is stored as `kind=query`.
