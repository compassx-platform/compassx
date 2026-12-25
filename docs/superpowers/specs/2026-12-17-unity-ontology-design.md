# Workspace ontology

Date: 2026-12-17

Each workspace gets its own governed context layer for agents. People model the concepts that must be exact. The system keeps learning snippets from the assets that workspace can see. A published Page outranks a snippet. Nova searches that context, and its only write is a draft Page.

The entity graph stays on `/ontology`. Ontology Manager is a new section beside it, at `/ontology/manager`, in the same workspace shell. Learned snippet rebuild stays as it is. This build adds domains, Pages, metric views, certification, three grants, the manager, five Nova tools, and a separate metric service.

Power BI, Workday, Unity Search, page comments, suggestion batches, bulk import, and a generative suggestion model wait. Suggestions in the manager are rules.

## Architecture

Two processes share the account database.

The API stores domains, Pages, grants, certification, metric view definitions, and feedback. A metric service process owns query rewrite and materialization refresh. It does not store Pages and it does not open catalog credentials. It reads and updates metric view rows in the account database.

The warehouse sends SQL that mentions a metric view to the metric service. The service returns ordinary SQL. The warehouse runs that SQL with the credentials it already has. On the refresh interval, the service builds a refresh statement and asks the warehouse to replace the materialization table. A warehouse whose engine is not DuckDB returns "Metric views run on the DuckDB warehouse." and does not call the service. When the engine is DuckDB and `METRIC_SERVICE_URL` is empty, or the service does not answer within 3 seconds, the warehouse stops and returns "The metric service could not rewrite this query." It does not run the metric statement as written.

## Grants

Three grants, stored per workspace, separate from workspace admin, analyst, and business viewer:

| Grant | Workspace scope | Domain scope |
| --- | --- | --- |
| `manage_domain` | Every domain, and metric views that are not linked to a domain | That domain, its subdomains, and metric views linked to them |
| `manage_pages` | Publish, unpublish, and delete Pages in every domain | The same, limited to that domain and its subdomains |
| `certify` | Set certification on any asset or Page in the workspace | Set certification on assets and Pages in that domain |

A row with a null domain covers the workspace. A workspace admin has all three without a stored row. Any workspace member can create a draft Page. Publishing, unpublishing, and deleting a Page requires `manage_pages` or `manage_domain` on that domain. A workspace-level `manage_domain` grant can create, edit, and delete every metric view in the workspace. A domain-scoped `manage_domain` grant can do that for a metric view linked to that domain. A metric view linked to no domain requires the workspace-level grant. Certification requires workspace-level `certify`, or `certify` on any domain that contains the asset or Page.

## Data model

All new tables live in the account database. Every row has `workspace_id`. Identifiers are UUID strings. Snippet tables stay account-wide. Search keeps a snippet only when its asset is visible in the current workspace and the caller can already open it.

### Domains

`ontology_domains`: id, workspace_id, parent_id, name, display_name, subtitle, description, status (`draft` or `published`), technical_owner_id, business_owner_id, is_general, depth, created_by, created_at, updated_at.

Names match `^[A-Za-z][A-Za-z0-9_]{0,62}$` and are unique among siblings, ignoring case. Display name is optional and at most 80 characters. `General` is reserved. Depth is at most 5. Deleting a domain deletes its subdomains and their Pages.

The first read of the domain list creates the General domain when the workspace does not have one. It is published. It cannot be renamed, deleted, set to draft, or given a subdomain.

`ontology_domain_assets`: id, workspace_id, domain_id, asset_kind (`table`, `dashboard`, `notebook`, `query`, `agent`, `metric_view`), asset_id. Unique on domain, kind, and asset. An asset can be in many domains. A subdomain's assets are included when the direct parent is read. They are not copied into the parent as rows, and they are not included on grandparents.

A draft domain, and the assets and Pages inside it, are visible to people with `manage_domain` on it. Other members do not see it.

### Pages

`ontology_pages`: id, workspace_id, domain_id, title, synonyms, description, body, status (`draft` or `published`), owner_id, created_by, published_at, created_at, updated_at.

The body is markdown, at most 100,000 characters. The manager renders markdown and does not execute HTML. Synonyms are a list of at most 20 strings, each at most 80 characters. The creator is the owner.

`ontology_page_assets`: id, page_id, role (`related` or `source`), asset_kind, asset_id, external_url. A source may be an external URL instead of an asset id. Unique on page, role, kind, and asset id.

A Page is readable by every workspace member when the Page and its domain are both published. A draft Page is readable by its owner and by someone with `manage_pages` or `manage_domain` on that domain. There is no separate Page grant and no comment thread.

Creating a Page with the same title as a published Page in that domain returns the existing Page and does not insert a second row. The comparison ignores case.

### Certification

`ontology_certifications`: id, workspace_id, asset_kind, asset_id, status (`certified` or `deprecated`). Unique on workspace, kind, and asset. No row means no status. Kinds are the domain asset kinds plus `page`. Setting or clearing it requires workspace-level `certify`, or `certify` on any domain that contains the asset or Page.

### Metric views

`ontology_metric_views`: id, workspace_id, catalog_name, schema_name, name, description, source_catalog, source_schema, source_table, joins, filters, dimensions, measures, materialization_dimensions, refresh_interval_minutes, materialization_name, last_refreshed_at, last_error, owner, created_by, created_at, updated_at.

Unique on workspace, catalog, schema, and name. This row is the definition. It is not a `catalog_v2_tables` row. `joins` is a list of `{alias, catalog, schema, table, on_sql}`. `dimensions` is a list of `{name, expr}`. `measures` is a list of `{name, expr}`. `materialization_dimensions` is a list of dimension names, the grain. `refresh_interval_minutes` is at least 5 and defaults to 60. `materialization_name` is `{catalog}.{schema}.{name}__mat`.

Each expression is parsed with sqlglot and must be a single expression. A dimension expression is scalar. A measure expression is one of `SUM`, `COUNT`, `AVG`, `MIN`, `MAX`, or `COUNT DISTINCT`. Semicolons, subqueries, and data-changing statements are rejected. The caller must have `SELECT` on every source table.

### Feedback

`ontology_feedback`: id, workspace_id, session_id, user_id, question, retrieved, cited, useful, created_at.

`retrieved` and `cited` are lists of `{kind, id}`. Search inserts the row with `retrieved` filled and `cited` empty. Feedback updates `cited` and `useful` on a row from the same user and session. The row does not change snippet text.

## Metric service

The service is a separate process. Compose and Kubernetes run it next to the API. It uses the account database URL and `METRIC_SERVICE_TOKEN`. The warehouse and the service send `Authorization: Bearer <token>` on every call. A missing or wrong token is 401. The listen port is 8090. `METRIC_SERVICE_URL` points the warehouse at it.

### Rewrite

`POST /v1/rewrite` with `workspace_id`, `sql`, and the current catalog and schema. The response is `sql`, `metric_view_id`, `used_materialization`, and `reason` (`grain` or `source`).

The accepted statement references one metric view in the current workspace:

```sql
SELECT region, MEASURE(revenue)
FROM catalog.schema.metric_name
WHERE region = 'EMEA'
GROUP BY region
```

The select list contains dimensions and `MEASURE(name)`. Filters and grouping use dimensions. A query can select measures with no grouping, which aggregates the whole view. A query can select only dimensions. The parser rejects a second metric view, a join, a subquery, `SELECT *`, an unknown measure, a filter on a measure, and grouping by anything other than a dimension.

User-facing sentences:

| Condition | Sentence |
| --- | --- |
| More than one metric view | This query uses more than one metric view. |
| Name missing in this workspace | That metric view is not in this workspace. |
| Unknown measure | That measure is not on this metric view. |
| Bad shape, filter, or grouping | Filters and grouping on a metric view use its dimensions. |
| Service missing or slow | The metric service could not rewrite this query. |
| Warehouse engine is not DuckDB | Metric views run on the DuckDB warehouse. |

Source rewrite inlines the view's joins, filters, dimensions, and measure expressions. `MEASURE(revenue)` becomes the measure expression with the measure name as the alias.

Materialization rewrite is used when every selected and grouped dimension is in the stored grain, every filter dimension is in that grain, and every selected measure can roll up. `SUM` and `COUNT` roll up with `SUM`. `AVG` is stored as a sum and a count and rewritten as their ratio. `MIN` and `MAX` roll up with `MIN` and `MAX`. `COUNT DISTINCT` always reads the source. When the grain does not cover the query, or the materialization has no successful refresh, the service returns source SQL and `used_materialization` false.

The caller still needs `SELECT` on every source table. The materialization does not widen access. A direct query against a table whose name ends in `__mat` is rejected with "That table is a metric materialization." Catalog listing hides those names.

### Refresh

A scheduler inside the service finds views whose interval has elapsed. For each, it calls the warehouse `POST /internal/metrics/refresh` with the refresh SQL and the metric view id. The statement is `CREATE OR REPLACE TABLE {catalog}.{schema}.{name}__mat AS SELECT <grain>, <partial aggregates> ... GROUP BY <grain>`. `AVG` writes its sum and its count. `COUNT DISTINCT` is omitted from the table.

On success the service sets `last_refreshed_at` and clears `last_error`. On failure it stores the warehouse's failure sentence in `last_error` and leaves the previous table in place. The manager can call the same refresh path once. The service logs the metric view id and the error code. It does not log the statement text.

## Ontology Manager

The page is `/ontology/manager`. The graph remains `/ontology`.

With no domain selected, the map shows published domains and, for someone with `manage_domain`, draft domains. The right panel shows health, what agents used, and the review queue.

Health uses the last 30 days in this workspace:

- Finished Nova and Ask turns.
- Turns that retrieved the ontology, which are turns with a feedback row.
- Turns whose feedback row has a non-empty `cited` list.

With a domain selected, the map shows its subdomains, Pages, snippets for its assets, linked metric views, and linked agents. The panel shows the description, the people who hold `manage_domain` on it, retrieved turns, and cited turns. Opening a type lists those items. Opening an item shows its details.

Detail, for the workspace or the selected domain:

- Top contributors: owners of cited Pages, and owners of assets behind cited snippets.
- Pages cited most often.
- Snippets cited most often.

The review queue lists suggestions the current person can act on:

- An asset that is in no domain, and that was opened or cited in the last 30 days. Action: add it to a domain. Requires `manage_domain`.
- A snippet cited at least once, with no published Page whose title or synonym shares an Ask-search token with the snippet title. Action: write a Page. Requires the ability to draft.
- A domain retrieved at least 5 times whose cited turns are under a quarter of its retrieved turns. Action: review its Pages or add a metric view. Requires `manage_domain`.

Create makes a domain, a subdomain, a Page, or an asset link. A new domain is a draft until someone with `manage_domain` publishes it. The Page editor edits markdown, synonyms, the description, related assets, and sources. The metric editor edits the source, joins, filters, dimensions, measures, grain, and interval, and can refresh once.

Empty state: a member with `manage_domain` sees Create. Another member sees "This workspace has no domains yet." General is always present, so this sentence is used when General is the only published domain and the member cannot see drafts.

Certification is an action on a Page or a linked asset: Certified, Deprecated, or None. The manager shows the mark. Search ranks a certified hit above an unmarked hit, and a deprecated hit last within its kind.

Sentences:

| Condition | Sentence |
| --- | --- |
| Missing grant | You cannot change this domain. |
| Page hidden | That page is not available. |
| Duplicate published title | A page with this title is already published in this domain. |
| Domain missing | Choose a domain in this workspace. |
| Sixth level | A domain can be nested five levels deep. |
| General changed | The General domain stays as it is. |
| Sibling name taken | A domain with this name already exists here. |
| Measure shape rejected | A measure must be SUM, COUNT, AVG, MIN, MAX, or COUNT DISTINCT. |

## Agent tools

The tools run on the host, in the same place as `answer_from_data`. Ask mode and plan mode can search, read, and list. Agent mode can also create a draft and send feedback. Debug mode keeps the three read tools.

| Tool | Result |
| --- | --- |
| `ontology_search` | Up to 20 snippets the caller can open, plus the title, description, and synonyms of matching Pages. Inserts a feedback row. |
| `ontology_get_asset_info` | A Page body, a table's columns and comment, or a notebook's name. |
| `ontology_list_domains` | Published domains, plus drafts the caller can manage. |
| `ontology_create_page` | A draft Page. Checks for an existing published title first. |
| `ontology_submit_feedback` | Sets `cited` and `useful` on this turn's feedback row. |

Search returns a Page to a workspace member when the Page and its domain are both published. It also returns a draft Page to its owner, and it returns draft domains and their Pages to someone with `manage_domain` or `manage_pages` on that domain. Rank, highest first: certified published Pages, other published Pages, certified snippets, other snippets, deprecated Pages, deprecated snippets. Inside a band, more token overlap comes first, then the title. Token rules match Ask search: a token of three characters or fewer is ignored. `answer_from_data` uses this same order when it builds an answer.

`ontology_create_page` takes a domain, title, description, body, and synonyms. Any workspace member can call it. The draft's owner is the caller. The body follows the Page limits. A published title match returns that Page's id and does not create a row.

## Tests

- Sibling domain names collide ignoring case. A sixth level is rejected. General cannot be deleted, renamed, drafted, or given a child.
- A draft domain and a draft Page are hidden from a member who is not the owner and has no grant. A published Page in a published domain is returned.
- Publishing without `manage_pages` or `manage_domain` returns 403 with "You cannot change this domain."
- Certifying without `certify` returns 403.
- Search ranks a published Page above a snippet on the same tokens, and writes a feedback row. Feedback then sets `cited` and does not change the snippet.
- Ask mode does not receive `ontology_create_page` or `ontology_submit_feedback`. Agent mode does.
- A `SUM` grouped by a subset of the grain rewrites to the materialization. A `COUNT DISTINCT`, or a dimension outside the grain, rewrites to the source. An unknown measure is rejected.
- `AVG` is stored as a sum and a count. A coarser query rewrites as their ratio.
- A direct `__mat` query is rejected. Catalog listing omits those names.
- An asset with an open and no domain produces an add-to-domain suggestion for someone with `manage_domain`.
- When the metric service is not configured, the warehouse returns the fixed sentence and does not execute the metric statement.
