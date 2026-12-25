# Workspace ontology implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give each workspace domains, Pages, certification, a metric view engine, Ontology Manager, and Nova tools that search that context and can save only a draft Page.

**Architecture:** Definitions live in the account database and are scoped by `workspace_id`. The API serves the manager and the Nova tools. A separate metric process rewrites `MEASURE()` SQL and asks the DuckDB warehouse to refresh a `__mat` table. Published Pages outrank learned snippets. The entity graph on `/ontology` stays.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, sqlglot, DuckDB warehouse, React, the existing Nova host-tool path.

**Spec:** `docs/superpowers/specs/2026-12-17-unity-ontology-design.md`

---

### Task 1: Account tables

**Files:**
- Create: `backend/app/ontology/context/models.py`
- Modify: `backend/app/main.py` (the ontology `create_all` table list)
- Modify: `backend/alembic_account/env.py` (import the models)
- Create: `backend/alembic_account/versions/0010_workspace_ontology.py`
- Test: `backend/tests/unit/test_workspace_ontology.py`

- [ ] **Step 1: Write the failing test**

```python
def test_context_tables_exist():
    from app.ontology.context.models import OntologyDomain, OntologyPage, OntologyMetricView
    assert OntologyDomain.__tablename__ == "ontology_domains"
    assert OntologyPage.__tablename__ == "ontology_pages"
    assert OntologyMetricView.__tablename__ == "ontology_metric_views"
```

- [ ] **Step 2: Run it and see it fail**

Run: `backend\.venv\Scripts\python.exe -m pytest backend/tests/unit/test_workspace_ontology.py::test_context_tables_exist -v`

Expected: FAIL, `app.ontology.context.models` missing.

- [ ] **Step 3: Add the models**

Create `backend/app/ontology/context/models.py` with `AccountBase` tables. Every table has `workspace_id` as `String(36)`, not null. Primary keys are `String(36)` UUIDs.

`ontology_domains`: parent_id self-FK nullable, name `String(63)`, display_name `String(80)` nullable, subtitle, description, status `String(16)` default `draft`, technical_owner_id, business_owner_id, is_general `Boolean` default false, depth `Integer`, created_by, created_at, updated_at. Unique constraint `uq_ontology_domain_sibling` on `workspace_id, parent_id, name`.

`ontology_domain_assets`: domain_id FK cascade, asset_kind `String(32)`, asset_id `String(36)`. Unique `uq_ontology_domain_asset` on `domain_id, asset_kind, asset_id`.

`ontology_pages`: domain_id FK cascade, title `String(200)`, synonyms JSON default list, description, body Text, status `String(16)` default `draft`, owner_id, created_by, published_at nullable, timestamps.

`ontology_page_assets`: page_id FK cascade, role `String(16)`, asset_kind, asset_id nullable, external_url Text nullable.

`ontology_grants`: principal_id `String(36)`, permission `String(32)`, domain_id nullable. Unique `uq_ontology_grant` on `workspace_id, principal_id, permission, domain_id`.

`ontology_certifications`: asset_kind, asset_id, status `String(16)`. Unique `uq_ontology_certification` on `workspace_id, asset_kind, asset_id`.

`ontology_metric_views`: catalog_name, schema_name, name, description, source_catalog, source_schema, source_table, joins JSON, filters Text nullable, dimensions JSON, measures JSON, materialization_dimensions JSON, refresh_interval_minutes Integer default 60, materialization_name `String(765)`, last_refreshed_at, last_error Text, owner, created_by, timestamps. Unique `uq_ontology_metric_view` on `workspace_id, catalog_name, schema_name, name`.

`ontology_feedback`: session_id, user_id, question Text, retrieved JSON, cited JSON, useful Boolean nullable, created_at.

Add these eight tables to the `create_all` list in `backend/app/main.py`. Import the module from `backend/alembic_account/env.py`.

Migration `0010_workspace_ontology` revises `0009_managed_postgres_table_type` and creates the same tables. `downgrade` drops them in reverse FK order: feedback, certifications, grants, page assets, pages, domain assets, metric views, domains.

- [ ] **Step 4: Run the test**

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add backend/app/ontology/context/models.py backend/app/main.py backend/alembic_account/env.py backend/alembic_account/versions/0010_workspace_ontology.py backend/tests/unit/test_workspace_ontology.py
git commit -m @"
feat(ontology): add workspace context tables

"@
```

### Task 2: Domains

**Files:**
- Create: `backend/app/ontology/context/domains.py`
- Test: `backend/tests/unit/test_workspace_ontology.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_general_domain_is_created_once(db):
    from app.ontology.context.domains import ensure_general, DomainError
    first = ensure_general(db, "ws")
    second = ensure_general(db, "ws")
    assert first.id == second.id
    assert first.name == "General"
    assert first.is_general is True
    with pytest.raises(DomainError, match="The General domain stays as it is."):
        rename_domain(db, first, "Finance")

def test_sibling_names_ignore_case(db):
    parent = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    create_domain(db, "ws", name="Tax", parent_id=parent.id, actor="u")
    with pytest.raises(DomainError, match="A domain with this name already exists here."):
        create_domain(db, "ws", name="tax", parent_id=parent.id, actor="u")

def test_sixth_level_is_rejected(db):
    parent_id = None
    for name in ("A", "B", "C", "D", "E"):
        parent_id = create_domain(db, "ws", name=name, parent_id=parent_id, actor="u").id
    with pytest.raises(DomainError, match="A domain can be nested five levels deep."):
        create_domain(db, "ws", name="F", parent_id=parent_id, actor="u")
```

Use the sqlite fixture pattern from `backend/tests/unit/test_ontology_snippets.py`, creating the new context tables.

- [ ] **Step 2: Run and see FAIL**

`backend\.venv\Scripts\python.exe -m pytest backend/tests/unit/test_workspace_ontology.py -k domain -v`

- [ ] **Step 3: Implement `domains.py`**

`NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}$")`. Reject any other name with "A domain with this name already exists here." is wrong for a bad pattern. Use "Choose a domain name that starts with a letter." for a bad pattern.

`ensure_general` inserts `name="General"`, `is_general=True`, `status="published"`, `depth=1` when missing.

`create_domain` sets depth to 1 at the root and `parent.depth + 1` otherwise. Depth greater than 5 raises the five-level sentence. A parent that `is_general` raises the General sentence. Sibling check compares `name.lower()` inside the same `workspace_id` and `parent_id`. New domains have `status="draft"`.

`rename_domain`, `set_draft`, and `delete_domain` raise the General sentence when `is_general`. `delete_domain` deletes the row. The FK cascade removes subdomains and Pages.

`list_domain_assets(db, domain)` returns rows linked to that domain plus rows linked to its direct children. It does not include grandchildren.

- [ ] **Step 4: Run the tests**

Expected: PASS.

- [ ] **Step 5: Commit** with message `feat(ontology): enforce domain depth and the General domain`.

### Task 3: Grants

**Files:**
- Create: `backend/app/ontology/context/grants.py`
- Test: `backend/tests/unit/test_workspace_ontology.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_workspace_admin_has_every_grant():
    assert has_grant(db, workspace_id="ws", user_id="u", role="workspace_admin",
                     permission="manage_pages", domain_id="d") is True

def test_domain_grant_does_not_cover_another_domain(db):
    grant(db, "ws", "u", "manage_pages", domain_id="finance")
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", "finance") is True
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", "sales") is False

def test_workspace_grant_covers_every_domain(db):
    grant(db, "ws", "u", "certify", domain_id=None)
    assert has_grant(db, "ws", "u", "analyst", "certify", "finance") is True
```

- [ ] **Step 2: Run and see FAIL.**

- [ ] **Step 3: Implement**

`has_grant` returns True when `role == "workspace_admin"`. Otherwise it looks for a row with the same workspace, user, and permission, whose `domain_id` is null or equal to the requested domain. A null requested domain matches only a workspace-wide row.

`require_grant` raises `GrantError("You cannot change this domain.")` when `has_grant` is false. Routes map `GrantError` to HTTP 403 with that sentence.

- [ ] **Step 4: PASS. Commit** `feat(ontology): add workspace and domain grants`.

### Task 4: Pages

**Files:**
- Create: `backend/app/ontology/context/pages.py`
- Test: `backend/tests/unit/test_workspace_ontology.py`

- [ ] **Step 1: Tests**

A member can `create_page` and the row is `draft` with `owner_id` equal to the caller. Body longer than 100_000 characters raises `PageError` with "A page body is at most 100000 characters." More than 20 synonyms, or a synonym longer than 80 characters, raises "A page can have 20 synonyms of 80 characters."

`publish_page` without `manage_pages` or `manage_domain` raises `GrantError`. With the grant, status becomes `published` and `published_at` is set.

`create_page` whose title matches a published Page in the same domain, ignoring case, returns that Page and does not insert a row.

`visible_page` returns a published Page in a published domain to any member. It returns a draft to its owner. It returns a draft, and a Page in a draft domain, to someone with `manage_pages` or `manage_domain` on that domain. Anyone else gets `PageError("That page is not available.")`.

- [ ] **Step 2: FAIL, then implement those rules in `pages.py`.**

`publish_page` calls `has_grant` for `manage_pages` first, then `manage_domain`. `unpublish_page` and `delete_page` use the same check.

- [ ] **Step 3: PASS. Commit** `feat(ontology): draft and publish pages`.

### Task 5: Certification

**Files:**
- Create: `backend/app/ontology/context/certification.py`
- Test: `backend/tests/unit/test_workspace_ontology.py`

- [ ] **Step 1: Tests**

`set_certification(db, ws, user, role, kind, asset_id, "certified", domain_ids)` inserts one row. Calling it again with `"deprecated"` updates that row. `"none"` deletes it. A user without `certify` on the workspace or on any id in `domain_ids` raises `GrantError`. A status other than `certified`, `deprecated`, or `none` raises `CertError("Choose certified, deprecated, or none.")`.

- [ ] **Step 2: FAIL, implement, PASS. Commit** `feat(ontology): certify and deprecate workspace assets`.

### Task 6: Search, feedback, and suggestions

**Files:**
- Create: `backend/app/ontology/context/search.py`
- Create: `backend/app/ontology/context/suggestions.py`
- Test: `backend/tests/unit/test_workspace_ontology.py`

- [ ] **Step 1: Tests**

`rank_context` places a certified published Page ahead of a snippet that shares the token `revenue`. A deprecated snippet is last. Tokens of three characters or fewer do not match. Use `app.ask.search.tokens`.

`search_context` writes an `OntologyFeedback` row whose `retrieved` list contains the Page id and whose `cited` list is empty. A second call to `submit_feedback` on that row sets `cited` and `useful` and leaves `OntologySnippet.body` unchanged.

`suggestions_for` returns an add-to-domain item when an asset open exists and the asset is in no domain, for a caller with `manage_domain`. It returns nothing for a caller without that grant.

A snippet cited once, with no published Page sharing an Ask token with its title, produces a write-a-page suggestion for any member.

A domain with 5 retrieved feedback hits and 0 cited hits produces a review suggestion for `manage_domain`. A domain with 4 retrieved hits does not.

- [ ] **Step 2: FAIL, then implement.**

Bands in order: certified published page, published page, certified snippet, snippet, deprecated page, deprecated snippet. Inside a band, sort by overlap descending, then title. Cap at 20 snippets. Page visibility uses `visible_page` rules before ranking.

`health_counts` reads the last 30 days. A finished turn is an `ai.ask_messages` row with `role="assistant"` whose conversation is in the workspace, plus an `agent_runtime_sessions` row in the workspace whose `messages` list contains a role of `assistant` and whose `updated_at` is in the window. Retrieved is `ontology_feedback` rows in the window. Cited is those rows whose `cited` list is non-empty. With a domain id, a hit counts when its page or asset is linked to that domain or to a direct child. A draft domain is omitted from `list_domains` unless the caller has `manage_domain` on it.

- [ ] **Step 3: PASS. Commit** `feat(ontology): rank pages ahead of snippets`.

### Task 7: Context routes

**Files:**
- Create: `backend/app/ontology/context/routes.py`
- Modify: `backend/app/main.py` (include the router)
- Test: `backend/tests/unit/test_workspace_ontology.py`

- [ ] **Step 1: Tests with FastAPI `TestClient` and a dependency override for `current_workspace_id` and the user.**

`GET /api/v1/ontology/domains` creates General and returns it. `POST /api/v1/ontology/domains` as an analyst returns 403 `"You cannot change this domain."`. The same call as `workspace_admin` returns 201 and `status="draft"`. `POST /api/v1/ontology/pages` as an analyst returns 201 draft. `POST /api/v1/ontology/pages/{id}/publish` as that analyst returns 403. `PUT /api/v1/ontology/certifications` without the grant returns 403.

Routes:

| Method | Path | Rule |
| --- | --- | --- |
| GET | `/api/v1/ontology/domains` | `ensure_general`, then domains the caller can see |
| POST | `/api/v1/ontology/domains` | `manage_domain` |
| POST | `/api/v1/ontology/domains/{id}/publish` | `manage_domain` |
| DELETE | `/api/v1/ontology/domains/{id}` | `manage_domain` |
| POST | `/api/v1/ontology/domains/{id}/assets` | `manage_domain` |
| GET | `/api/v1/ontology/pages` | visible pages |
| POST | `/api/v1/ontology/pages` | any member, draft |
| POST | `/api/v1/ontology/pages/{id}/assets` | page owner, or `manage_pages` or `manage_domain` |
| POST | `/api/v1/ontology/pages/{id}/publish` | `manage_pages` or `manage_domain` |
| PUT | `/api/v1/ontology/certifications` | `certify` |
| GET | `/api/v1/ontology/health` | counts for the workspace or `domain_id` |
| GET | `/api/v1/ontology/suggestions` | `suggestions_for` |
| POST | `/api/v1/ontology/grants` | workspace admin only |

Workspace id comes from `current_workspace_id`. Role comes from `request.state.workspace.principal_role`. Map `DomainError`, `PageError`, and `CertError` to 400 with their sentence. Map `GrantError` to 403.

- [ ] **Step 2: FAIL, implement, PASS. Commit** `feat(ontology): serve domains, pages, and grants`.

### Task 8: Metric view definitions

**Files:**
- Create: `backend/app/metrics/validate.py`
- Create: `backend/app/ontology/context/metric_views.py`
- Modify: `backend/app/ontology/context/routes.py`
- Test: `backend/tests/unit/test_metric_rewrite.py`

- [ ] **Step 1: Tests**

`validate_measure("SUM(amount)")` returns kind `sum`. `validate_measure("AVG(amount)")` returns kind `avg`. `validate_measure("COUNT(DISTINCT customer_id)")` returns kind `count_distinct`. `validate_measure("amount")` raises `MetricError("A measure must be SUM, COUNT, AVG, MIN, MAX, or COUNT DISTINCT.")`. `validate_measure("SUM(amount); DROP TABLE t")` raises the same sentence.

`save_metric_view` sets `refresh_interval_minutes` below 5 to a `MetricError` of "Refresh interval is at least 5 minutes." The default is 60. `materialization_name` is `sales.public.revenue__mat` for catalog `sales`, schema `public`, name `revenue`. Saving requires workspace `manage_domain` when `domain_id` is omitted, and domain `manage_domain` when it is present. The save also inserts an `ontology_domain_assets` row of kind `metric_view` when `domain_id` is present. Routes are `GET /api/v1/ontology/metric-views`, `POST /api/v1/ontology/metric-views`, and `POST /api/v1/ontology/metric-views/{id}/refresh`. Refresh calls the same SQL the metric service builds and returns 202 when the warehouse accepts it.

- [ ] **Step 2: FAIL, implement, PASS.**

`validate_measure` parses with `sqlglot.parse_one(expr, read="duckdb")`. The root must be an `Anonymous` or `AggFunc` whose name is `SUM`, `COUNT`, `AVG`, `MIN`, or `MAX`. `COUNT` with a distinct flag is `count_distinct`. Walk rejects `Subquery`, `Insert`, `Update`, `Delete`, `Drop`, `Create`, and `Command`.

- [ ] **Step 3: Commit** `feat(ontology): validate metric view definitions`.

### Task 9: Rewrite

**Files:**
- Create: `backend/app/metrics/rewrite.py`
- Test: `backend/tests/unit/test_metric_rewrite.py`

- [ ] **Step 1: Tests**

Given a view with dimension `region`, measure `revenue` as `SUM(amount)`, grain `["region"]`, and a fresh materialization:

`SELECT region, MEASURE(revenue) FROM sales.public.revenue GROUP BY region` rewrites to a select from `sales.public.revenue__mat` with `used_materialization` true.

`SELECT region, MEASURE(buyers) FROM sales.public.revenue GROUP BY region`, where `buyers` is `COUNT(DISTINCT customer_id)`, rewrites to the source select and `used_materialization` false.

`SELECT region, MEASURE(revenue) FROM sales.public.revenue GROUP BY region, month` rewrites to the source when `month` is not in the grain.

`AVG(amount)` stored as `revenue_sum` and `revenue_count` rewrites a coarser query to `SUM(revenue_sum) / SUM(revenue_count)`.

Two `FROM` metric views raise "This query uses more than one metric view." An unknown `MEASURE` name raises "That measure is not on this metric view." `WHERE MEASURE(revenue) > 1` raises "Filters and grouping on a metric view use its dimensions."

- [ ] **Step 2: FAIL, then implement `rewrite_metric_sql(view, sql)`.**

Parse one DuckDB select. Collect `MEASURE` calls by an `Anonymous` or function named `MEASURE` with one identifier argument. The single table must match `catalog.schema.name` of the view. Grouping and filters may reference dimension names only.

Source SQL selects the dimension expressions and the measure expressions from the source table, applies `joins` and `filters`, then the query's filters and group by.

Materialization SQL is used only when every grouped and filtered dimension is in `materialization_dimensions`, `last_refreshed_at` is set, and no selected measure has kind `count_distinct`. Rollup functions: `sum` and `count` use `SUM`, `min` uses `MIN`, `max` uses `MAX`, `avg` uses `SUM(name_sum) / NULLIF(SUM(name_count), 0)`.

- [ ] **Step 3: PASS. Commit** `feat(metrics): rewrite MEASURE queries`.

### Task 10: Metric service process

**Files:**
- Create: `backend/app/metrics/app.py`
- Create: `backend/app/metrics/__main__.py`
- Test: `backend/tests/unit/test_metric_rewrite.py`

- [ ] **Step 1: Test the HTTP contract with `TestClient`.**

`POST /v1/rewrite` without `Authorization: Bearer test-token` returns 401. With the token, a known view returns `sql`, `metric_view_id`, `used_materialization`, and `reason`. An unknown view returns 422 and "That metric view is not in this workspace."

`POST /v1/refresh` returns the refresh SQL. For an `AVG` measure the select list contains `SUM(amount) AS revenue_sum` and `COUNT(amount) AS revenue_count`. It does not contain a `COUNT DISTINCT` measure. The statement starts with `CREATE OR REPLACE TABLE sales.public.revenue__mat AS`.

- [ ] **Step 2: Implement `app.py`.**

Read `METRIC_SERVICE_TOKEN` from the environment. Compare it to the bearer token. Load the view from the account database by workspace and `catalog.schema.name`. Call `rewrite_metric_sql`. On `MetricError`, return 422 with the sentence.

`refresh_sql(view)` builds the create-table statement. The scheduler function `due_views(db, now)` returns views whose `last_refreshed_at` is null or older than `refresh_interval_minutes`. The refresh caller posts that SQL to `{WAREHOUSE_INTERNAL_URL}/internal/metrics/refresh` with the same bearer token. On a non-200 response it stores `last_error` and does not change `last_refreshed_at`. On 200 it sets `last_refreshed_at` and clears `last_error`. Log `metric_view_id` and the status code. Do not log the SQL.

`python -m app.metrics` serves port 8090.

- [ ] **Step 3: PASS. Commit** `feat(metrics): serve rewrite and refresh`.

### Task 11: Warehouse gate

**Files:**
- Create: `backend/app/sql_warehouse/query/metric_gate.py`
- Modify: `backend/app/sql_warehouse/query/executor.py` (before `adapter.execute`)
- Modify: `backend/app/sql_warehouse/catalog/application/list_tables.py`
- Test: `backend/tests/unit/test_metric_rewrite.py`

- [ ] **Step 1: Tests**

`gate_sql` on a postgres warehouse engine returns the sentence "Metric views run on the DuckDB warehouse." and does not call the client.

`gate_sql` on DuckDB with an empty `METRIC_SERVICE_URL` returns "The metric service could not rewrite this query."

`gate_sql` replaces the SQL with the service response when the client returns rewritten SQL.

A statement whose table name ends with `__mat` returns "That table is a metric materialization."

`visible_table_name("revenue__mat")` is false. `visible_table_name("revenue")` is true.

- [ ] **Step 2: Implement**

`mentions_metric_view` is true when sqlglot finds a table that matches a metric view name in the workspace, or a function named `MEASURE`. The HTTP client uses a 3 second timeout. `executor.run` calls `gate_sql` after the query record is created and before `adapter.execute`. A gate error marks the query failed with that sentence and raises `HTTPException(400, sentence)`.

`list_tables` drops names that `visible_table_name` rejects.

Add `POST /internal/metrics/refresh` on the API. It requires the metric bearer token, runs the supplied SQL through the DuckDB warehouse as a system refresh, and returns 200. It rejects SQL that does not start with `CREATE OR REPLACE TABLE` and end in `__mat`.

- [ ] **Step 3: PASS. Commit** `feat(warehouse): rewrite metric queries before execution`.

### Task 12: Run the metric process

**Files:**
- Modify: `deployments/docker-compose/docker-compose.yml`
- Modify: `deployments/helm/compassx/values.yaml`
- Create: `deployments/helm/compassx/templates/metrics/deployment.yaml`
- Create: `deployments/helm/compassx/templates/metrics/service.yaml`
- Modify: `backend/compassx/launchers/docker_compose.py` only if a service map must include `metrics` for the profiles that start the backend

- [ ] **Step 1: Add the compose service `metrics`.**

Use the backend image and command `python -m app.metrics`. Set `METRIC_SERVICE_TOKEN`, `WAREHOUSE_INTERNAL_URL=http://backend:8000`, and the same `PG_*` variables as the backend. Publish no host port. On the backend service set `METRIC_SERVICE_URL=http://metrics:8090` and the same token.

- [ ] **Step 2: Add the Helm deployment and service.**

Copy the backend deployment's Postgres env. Container port 8090. Command `python -m app.metrics`. Values key `metrics.enabled` default true. `values-app.yaml` sets `metrics.enabled` false. The backend env gets `METRIC_SERVICE_URL` only when metrics is enabled.

- [ ] **Step 3: Render the chart and the compose config.**

`helm template` includes a Deployment named with `metrics`. `docker compose config` includes the `metrics` service. Commit `feat(metrics): run the metric service beside the API`.

### Task 13: Nova tools

**Files:**
- Modify: `backend/sandbox_nova/tools/platform.py`
- Modify: `backend/sandbox_nova/modes.py`
- Modify: `backend/app/agent_runtime/sandbox_tools.py`
- Modify: `backend/sandbox_nova/prompt.py`
- Test: `backend/tests/test_sandbox_nova.py`
- Test: `backend/tests/unit/test_workspace_ontology.py`

- [ ] **Step 1: Tests**

Ask mode tool names include `ontology_search`, `ontology_get_asset_info`, and `ontology_list_domains`. They exclude `ontology_create_page` and `ontology_submit_feedback`. Agent mode includes all five. Debug mode includes the three read tools and excludes the two write tools.

`execute_platform_tool` for `ontology_create_page` calls `create_page` and returns the draft id.

- [ ] **Step 2: Add the five specs to `PLATFORM_TOOL_SPECS`.**

Dispatch them in `sandbox_tools.py` next to `answer_from_data`. `ontology_search` calls `search_context`. `ontology_get_asset_info` returns a Page body, or a table's columns and comment, or a notebook name, and uses the visibility rules. `ontology_list_domains` returns published domains plus drafts the caller can manage. `ontology_create_page` calls `create_page`. `ontology_submit_feedback` calls `submit_feedback`.

Add one prompt line: when a question uses a business term, call `ontology_search`, then `ontology_get_asset_info` for a Page you will cite. Call `ontology_create_page` only when the person asks to save a rule. Call `ontology_submit_feedback` after an agent-mode answer.

In `modes.py`, add the three read names to ask, plan, and debug. Leave the two write names off those sets so only agent mode, whose allowed set is `None`, receives them.

- [ ] **Step 3: PASS. Commit** `feat(nova): search ontology and save draft pages`.

### Task 14: Data answers use Pages

**Files:**
- Modify: `backend/app/ask/service.py`
- Modify: `backend/app/ask/search.py`
- Test: `backend/tests/unit/test_ask.py`

- [ ] **Step 1: Test**

`_snippet_hits` is joined with published Pages. A Page titled "Net revenue" outranks a snippet titled "Net revenue" in the bundle order. The answer prompt lists the Page line before the snippet line.

- [ ] **Step 2: Implement by calling `rank_context` from the ask search path and putting Page hits first in the existing snippet list the prompt already prints.**

Do not add a new Ask page. PASS. Commit `feat(ask): prefer published pages over snippets`.

### Task 15: Ontology Manager

**Files:**
- Create: `frontend/src/modules/ontology/manager/api.ts`
- Create: `frontend/src/modules/ontology/manager/OntologyManagerPage.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/lib/appNavigation.ts`

- [ ] **Step 1: Add the route `ontology/manager` under `w/:workspaceSlug`, and the nav item Ontology Manager next to Ontology.**

- [ ] **Step 2: Build the page from the existing API client style in `frontend/src/modules/ontology/api/ontologyApi.ts`.**

`api.ts` calls `/ontology/domains`, `/ontology/pages`, `/ontology/health`, `/ontology/suggestions`, `/ontology/metric-views`, and `/ontology/certifications`.

The page shows the domain list. Selecting none shows workspace health: finished turns, retrieved turns, cited turns. Selecting a domain shows its description, subdomains, Pages, snippets, metric views, and retrieved versus cited counts. The detail lists top contributors, most cited Pages, and most cited snippets.

The review queue renders the three suggestion kinds and only those the API returned. Create domain, subdomain, Page, and metric view call the POST routes. A new domain shows the draft state until Publish. The Page editor is a markdown textarea with synonym, description, related asset, and source fields. The metric editor has source, joins, filters, dimensions, measures, grain, and interval, plus Refresh.

Empty copy when General is the only visible domain and the caller has no `manage_domain`: "This workspace has no domains yet." A caller who can manage domains sees Create instead of that sentence.

Certification control offers Certified, Deprecated, and None.

- [ ] **Step 3: Check the page in the browser at `/w/<slug>/ontology/manager`.**

Confirm the graph at `/w/<slug>/ontology` still opens. Confirm a member without a grant who opens Publish sees "You cannot change this domain." Confirm the empty sentence for a workspace whose only domain is General.

- [ ] **Step 4: Commit** `feat(ontology): add the workspace ontology manager`.

### Task 16: Spec checks that span tasks

- [ ] Run `backend\.venv\Scripts\python.exe -m pytest backend/tests/unit/test_workspace_ontology.py backend/tests/unit/test_metric_rewrite.py backend/tests/unit/test_ask.py backend/tests/test_sandbox_nova.py -q`
- [ ] Expected: PASS, including the direct `__mat` rejection, the unconfigured metric service sentence, the Ask-mode tool exclusion, and the Page-over-snippet rank.
- [ ] Open Ontology Manager and the entity graph in the browser. The graph is unchanged. The manager shows General, and a published Page is listed ahead of a snippet in a Nova `ontology_search` result.
