# Auto ontology

Date: 2026-12-12

CompassX ontology is a hand-drawn graph of organization, domain, subdomain, and element. This slice adds learned snippets beside that graph. A background pass reads tables, saved queries, dashboards, and notebooks and stores a short text taken from the asset itself. The ontology page shows those snippets in a side list. The graph stays the place where a person defines a concept, and a linked node outranks the snippet learned from the same asset.

Nova does not read these snippets. No model writes them. A person does not edit a snippet. Changing the asset changes the snippet on the next rebuild.

## Decisions

- Snippets are built on a timer, not when the page opens. The default interval is 60 minutes. An account admin sets it on Account Settings. The allowed range is 15 to 1440 minutes.
- The page reads stored rows. It does not compose snippet text.
- Open counts are stored. Snippet text is stored because the page does not rebuild it. Ad-hoc SQL warehouse runs are not counted.
- A caller sees a snippet only when they can open that asset. Tables, notebooks, and dashboards use `BROWSE`. Queries use `SELECT`, because the snippet can contain SQL.
- A hand-drawn node wins only when its `properties.source_asset` points at that asset. Title matching does not count.
- The side list stays on the ontology page. A row shows the snippet. Expanding it shows the full stored text, the catalog path, and focuses the linked node when one exists.

## Snippet text

The rebuild reads the live catalog row. A description that is missing or only whitespace is absent.

| Asset | Described text | Structural text |
| --- | --- | --- |
| Table | `description` | `Table {full_name}. Columns: ` plus up to 12 column names in ordinal order, then `…` when more remain. Column descriptions and sample rows are not included. |
| Query | `description` | `sql_text` |
| Dashboard | `comment` | `Dashboard {full_name}.` |
| Notebook | `comment` | `Notebook {full_name}.` |

`origin` is `described` when the described text is present, and `structural` otherwise. The stored body is the chosen text, trimmed, and cut at 2000 characters. The collapsed row shows the first 500 characters. The expanded row shows the stored body.

## Storage

Both tables live in the account database and are created with the existing ontology `create_all` list in `backend/app/main.py`.

`ontology_snippets`

- `id` string primary key
- `asset_kind` one of `table`, `query`, `dashboard`, `notebook`
- `catalog_name`, `schema_name`, `asset_name`
- `full_name` as `catalog.schema.name`
- `title`, the asset name
- `body` text
- `origin` one of `described`, `structural`
- `source_updated_at`, copied from the asset `updated_at`
- `built_at`
- unique on (`asset_kind`, `catalog_name`, `schema_name`, `asset_name`)

`ontology_asset_opens`

- `asset_kind`, `catalog_name`, `schema_name`, `asset_name`
- `open_count` integer, starting at 0
- `last_opened_at`
- unique on (`asset_kind`, `catalog_name`, `schema_name`, `asset_name`)

The open row stores no snippet text and no user id. The count is shared by everyone who can see the snippet.

A node links an asset by setting `properties.source_asset` to `{ "kind", "catalog", "schema", "name" }`. There is no new column on `ontology_nodes`. Clearing the field removes the link.

## Rebuild

A daemon thread, `ontology-snippet-worker`, starts beside the catalog embedding worker. It does not start when `SKIP_DB_INIT` is set or the account database is missing.

Each pass:

1. Read `settings.ontology.rebuild_interval_minutes` from the first `Account` row, the same row `update_account_settings` updates. A missing key uses 60.
2. Load tables, queries, dashboards, and notebooks.
3. Upsert one snippet per asset on the unique key. Replace `body`, `origin`, `full_name`, `title`, `source_updated_at`, and `built_at`.
4. Delete snippet rows whose asset no longer exists.
5. Sleep for the interval, then run again.

A failure while reading one asset is logged and skipped. The rest of the pass continues. A failure of the whole pass is logged, the previous rows stay in place, and the thread sleeps for the interval before trying again. The page can be as stale as one interval.

The worker uses a system session. It does not apply a caller's grants. Query bodies stored here can contain SQL. The read API is what hides them.

## Opens

The catalog tree calls the table detail route while it expands a schema, so a detail GET is not an open. The detail page records an open itself.

`POST /api/v1/ontology/opens` takes `asset_kind`, `catalog_name`, `schema_name`, and `asset_name`. The server requires the same privilege as opening that asset, then increments `open_count` by 1 and sets `last_opened_at`. A missing privilege returns 403 and does not write. List routes and detail GETs do not increment.

The table, query, dashboard, and notebook detail views call this once when the view mounts, after their own detail read has succeeded. The catalog tree does not call it. If the counter write fails, the detail page still shows the asset and the failure is logged.

## Read API

`GET /api/v1/ontology/snippets` takes an optional `q` string. A blank `q` applies no filter. The caller is the catalog `Guard`.

Drop a row unless the caller has the privilege required to open that asset: `BROWSE` for a table, notebook, or dashboard, and `SELECT` for a query. Join `ontology_asset_opens` on the four-part key. A missing open row counts as 0 opens and a null `last_opened_at`.

`defined_in_graph` is true when any node on the active graph (`graph_id` `default`) has `properties.source_asset` with the same kind, catalog, schema, and name. A partial object does not match. `linked_node_id` is the lexicographically smallest node id among those matches, or null.

`q` matches, case-insensitive, against `title`, `full_name`, and `body`, and it is applied before the cap. The response contains at most 200 rows, ordered by:

1. `defined_in_graph` false, then true
2. `open_count` descending
3. `source_updated_at` descending
4. `origin` `described`, then `structural`
5. `full_name` ascending

Each row returns `asset_kind`, `full_name`, `title`, `body`, `origin`, `open_count`, `last_opened_at`, `source_updated_at`, `built_at`, `defined_in_graph`, and `linked_node_id`.

## Ontology page

The canvas, toolbar, search, add-node, and configure drawer stay as they are. A side list titled Learned sits beside the canvas.

The list has a filter box bound to `q`. Each row shows the title, kind, open count, `source_updated_at` as a relative time, and the first 500 characters of `body`. A row with `defined_in_graph` shows Defined in the graph. Those rows are already last in the API order.

Expanding a row shows the full `body` and `full_name`. When `linked_node_id` is set, the expand also focuses that node with the page's existing select-node behavior. The list has no edit and no delete.

When the API returns no rows, the list says: Learned knowledge appears after the next rebuild.

The node drawer gains an optional source asset control. Saving it writes `properties.source_asset`. Clearing it removes that property. The kinds are table, query, dashboard, and notebook, identified by catalog, schema, and name.

## Account settings

Account Settings gains Ontology rebuild interval (minutes). It reads and writes `settings.ontology.rebuild_interval_minutes` through the existing account settings API. The page is already limited to account admins.

On save, a value that is not an integer from 15 to 1440 returns 400 and leaves the stored key unchanged. A missing key still means 60 for the worker. The worker reads the key at the start of each pass, so a saved change applies on the next sleep.

## Tests

Add `backend/tests/unit/test_ontology_snippets.py`.

- A present description or comment becomes `described`. Whitespace does not. The structural fallback is used when it is absent.
- A table structural body lists at most 12 column names and ends with `…` when a 13th exists.
- A body longer than 2000 characters is stored cut at 2000.
- Rank places a higher open count first, then a newer `source_updated_at`, then `described` ahead of `structural`, then `full_name`. A `defined_in_graph` row sorts after a row that is not linked.
- A caller who lacks `BROWSE` on a table, or `SELECT` on a query, does not receive that snippet.
- A rebuild deletes the snippet of an asset that is gone. One asset that raises does not stop the other assets in that pass.
- A POST without the required privilege returns 403 and leaves `open_count` unchanged. A POST with that privilege increments it by 1. A detail GET and a list route do not increment it.
- A missing interval setting uses 60. Saving 14 or 1441 returns 400 and keeps the previous value.
