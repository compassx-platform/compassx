# Catalog metric views

Date: 2026-12-19

Metric views become first-class CompassX catalog objects, with a Databricks-style Catalog Explorer experience. Authors define measures once and fields for grouping and filtering. Consumers query those objects with `MEASURE()`. Headless Cube Core compiles the definition, runs the query, and serves optional pre-aggregations. CompassX owns catalog storage, permissions, the editor, dashboards, and Nova.

This replaces the ontology metric-view path: `ontology_metric_views`, the Ontology Manager JSON editor, the custom metrics rewrite service, and `__mat` warehouse tables.

## Goals

- A metric view lives at `catalog.schema.name` and is governed like other catalog objects.
- Authors create and edit it in Catalog Explorer with a visual editor and Databricks-style YAML.
- SQL, notebooks, dashboards, and Nova query it through the SQL warehouse.
- Cube Core is the metric engine. Users never edit Cube YAML.
- Existing ontology metric views migrate onto this path, then the old engine is removed.

## Non-goals

- Metric view as the source of another metric view.
- Query-time joins between a metric view and another table or metric view.
- OpenSharing, JDBC/ODBC publication of Cube, and Databricks `CREATE VIEW ... WITH METRICS` DDL.
- Embedding Cube inside the Python backend process. Cube Core is a Node runtime.
- A Cube process per workspace, or a full Cube Store cluster in the first deployment.

## Architecture

Three processes share the work.

The CompassX API stores metric view rows, YAML, ownership, and grants. It validates YAML, compiles a Cube model document for a workspace, and serves Catalog Explorer.

One Cube service runs beside the backend. In local and default deployments it is a single Cube process: API, refresh, and embedded Cube Store. The warehouse sends metric SQL to Cube over HTTP (`POST /cubejs-api/v1/cubesql`). Cube loads that workspace’s compiled model and executes the query.

Cube does not open catalog credentials. Its data source is a CompassX Cube driver that posts ordinary SQL to an internal warehouse endpoint. That endpoint runs the SQL as the metric view owner, using the same DuckDB catalog plan the warehouse already uses for Postgres and Iceberg tables. Inner SQL must not mention a metric view or `MEASURE()`. The warehouse rejects that, so the Cube → warehouse hop cannot recurse.

```
User SQL
  -> SQL warehouse
       -> no metric view: run as today
       -> metric view: check SELECT, send SQL to Cube
            -> Cube compiles workspace model
            -> Cube driver runs source SQL on warehouse as owner
            -> Cube returns rows
       -> warehouse returns rows to the caller
```

If Cube is down or slower than 30 seconds, the query fails. The warehouse does not run metric SQL as ordinary table SQL, and it does not fall back to the old rewrite service.

ClickHouse and Postgres warehouse engines still accept metric queries. The outer warehouse authenticates the user and forwards to Cube. Source SQL runs on a DuckDB warehouse in the same workspace, because Cube’s driver uses the DuckDB catalog plan. If the workspace has no DuckDB warehouse, the query fails with "Metric views need a DuckDB warehouse to read source tables."

## Catalog object

Table `catalog_v2_metric_views` in the account database:

- `id`, `catalog_name`, `schema_name`, `name`
- `description`
- `yaml_definition` (text, the stored Databricks-style YAML)
- `compiled_ok` (boolean), `compile_error` (text, nullable)
- `owner`, `created_by`, `created_at`, `updated_at`

Unique on `(catalog_name, schema_name, name)`. The same schema cannot also contain a table with that name. Create checks both tables.

Names match `^[A-Za-z][A-Za-z0-9_]{0,62}$`. Field and measure names may contain spaces and are stored as written in YAML.

A metric view is not a `catalog_v2_tables` row. Catalog listing, search, browse, and asset-open recording treat `metric_view` as its own kind. Register `MetricViewAssetType` with storage sub-path `metric_views/<name>` and no blob cleanup.

Lineage records an edge from each source table, including join sources and tables read by a SQL `source`, to the metric view. Dashboard, query, and notebook lineage is recorded when those assets save SQL or a metric-view dataset that references the view.

### YAML

Stored YAML uses this subset of the Databricks metric view spec, version `1.1`:

| Key | Rule |
| --- | --- |
| `version` | Required. `1.1`. |
| `comment` | Optional description. |
| `source` | Required. Either a three-part table name `catalog.schema.table`, or a SQL `SELECT` used as the cube query. A SQL source must not reference a metric view. |
| `joins` | Optional list of `{name, source, on}`. `source` is a three-part table name. `on` is a SQL boolean expression. Nested joins are allowed one level deep, star or snowflake. |
| `filter` | Optional SQL boolean expression applied to every query. |
| `fields` | Required if `measures` is empty. Each item has `name`, `expr`, optional `comment`, `display_name`, `synonyms`, `format`. `dimensions` is accepted as a synonym of `fields`. |
| `measures` | Required if `fields` is empty. Each item has `name`, `expr`, and the same optional metadata. `expr` is an aggregate or a composed expression over aggregates. |
| `parameters` | Optional list of `{name, data_type, default}`. Queried as a table-valued function: `FROM catalog.schema.view(name => value)`. |
| `materialization` | Optional. `schedule` plus `pre_aggregations`: each item names dimensions, measures, and optional time grain. |

Window measures are in scope. YAML uses a `window` block on a measure: `{order, range, offset}` matching Databricks trailing, leading, and cumulative windows. Save fails with "That window measure cannot be compiled." when Cube cannot represent it.

`fields.*.expr` and `filter` must be scalar SQL. Measure `expr` may use `SUM`, `COUNT`, `AVG`, `MIN`, `MAX`, `COUNT DISTINCT`, arithmetic over those, and `MEASURE()` of another measure on the same view. Subqueries, DDL, and DML are rejected.

On create from a table, CompassX writes YAML that lists every source column as a field and adds measure `count` with `expr: COUNT(*)`.

### Compilation

The API compiles YAML to a Cube model for one metric view:

- Cube name: `catalog__schema__name`. Before the warehouse sends SQL to Cube, it rewrites `catalog.schema.name` to that Cube name. Users still write the three-part catalog name.
- A table `source` becomes `sql_table` using the warehouse’s qualified DuckDB name. A SQL `source` becomes Cube `sql`.
- Each field becomes a dimension. Time-like expressions get `type: time`.
- Each measure becomes a Cube measure. Simple aggregates map to `sum`, `count`, `avg`, `min`, `max`, `count_distinct`. Composed measures become `type: number` with SQL that references other measures.
- Joins become Cube joins. Cardinality defaults to `many_to_one`.
- `filter` becomes a cube SQL filter.
- `materialization.pre_aggregations` become Cube rollup pre-aggregations.
- Parameters become Cube filter params used in the cube SQL.
- Window measures become Cube rolling-window measures when the mapping is exact.

The workspace model is the list of compiled files for every metric view in catalogs visible to that workspace. Cube `repository_factory` loads that list from `GET /internal/cube/models?workspace_id=...`. `schema_version` is a hash of those metric views’ ids and `updated_at` values. `context_to_app_id` is the workspace id.

A failed compile sets `compiled_ok` false and stores `compile_error`. The catalog object still exists. Queries against it fail with that sentence.

## Permissions

Add securable type `metric_view` to catalog-path securables.

Applicable privileges: `BROWSE`, `SELECT`, `EDIT`, `MANAGE`.

Create requires `USE` on the catalog, `USE` and `CREATE` on the schema, and the creator must hold `SELECT` on every source table, including joins. A SQL `source` requires `SELECT` on every table that SQL reads. The creator becomes owner.

After create:

- `BROWSE` shows the object, YAML, fields, and measures.
- `SELECT` is enough to query. The querying user does not need `SELECT` on source tables.
- Source SQL runs as the owner. If the owner has lost `SELECT` on a source, queries fail with "The metric view owner cannot read a source table."
- `EDIT` or ownership can change YAML.
- `MANAGE` or ownership can grant, transfer owner, and delete.

Transferring ownership to a group lets every member of that group edit, matching Databricks collaborative editing. The group must hold `SELECT` on every source table.

Schema-level and catalog-level `SELECT` cascade to metric views, the same way they cascade to tables.

## Catalog Explorer

Each schema lists a **Metric views** group. Deep links use `/data-catalog` with kind `metric_view`.

Create paths:

1. Open a table, **Create > Metric view**, choose name and destination catalog/schema.
2. Open a schema, **Create > Metric view**, then pick the source table in the editor.

Detail tabs:

- **Overview**: description, owner, source, compile status, last pre-aggregation refresh.
- **Fields and measures**: names, expressions, comments.
- **YAML**: stored definition, read-only unless the user can edit.
- **Permissions**: existing grant panel.
- **Lineage**: sources and downstream dashboards, queries, and notebooks.

Edit opens the editor. UI mode has Joins, Filter, Fields, and Measures. Expressions use a builder for column, operator, and aggregate, or custom SQL. Preview runs the field or measure through Cube with a small limit. YAML mode edits the same document. Switching modes round-trips through stored YAML. Save validates, checks owner `SELECT` on sources, writes the row, and bumps schema version.

The detail page can open the SQL warehouse with:

```sql
SELECT field_name, MEASURE(measure_name)
FROM catalog.schema.metric_view
GROUP BY ALL
```

Nova authoring is available from the editor: a side panel where the user describes a change, Nova proposes YAML, and Save still requires `EDIT`.

## Query

The warehouse remains the only SQL entry point for users, notebooks, dashboards, and Nova.

A statement is a metric query when sqlglot finds `MEASURE` or a table that matches a metric view in a catalog visible to the workspace.

Accepted shape:

- One metric view in `FROM`, or that view called with parameters. Parameter calls use `FROM catalog.schema.name(param => value)`. The warehouse rewrites that call into Cube filter params.
- Select list: fields and `MEASURE(measure)`.
- `WHERE` and `GROUP BY` use fields. `GROUP BY ALL` is allowed; the warehouse expands it to the selected fields before Cube runs the query.
- `HAVING` may filter `MEASURE(...)`.
- `ORDER BY` and `LIMIT` are allowed.
- A query may select only measures, which aggregates the whole view, or only fields.

Rejected:

| Condition | Sentence |
| --- | --- |
| `SELECT *` | Metric view queries cannot use SELECT *. |
| Unknown metric view | That metric view is not in this workspace. |
| No `SELECT` privilege | You need SELECT on this metric view. |
| Unknown measure | That measure is not on this metric view. |
| Filter or group by a measure | Filters and grouping on a metric view use its fields. |
| Cube missing or slow | The metric engine could not run this query. |
| Owner lost source access | The metric view owner cannot read a source table. |
| No DuckDB warehouse for sources | Metric views need a DuckDB warehouse to read source tables. |
| `MEASURE()` with no metric view | MEASURE() requires a metric view. |
| Direct `__mat` table | That table is a metric materialization. |

The last sentence remains until migration drops leftover `__mat` tables. After that, those names are ordinary missing tables.

Joins, subqueries, and a second metric view in the same statement are rejected with "This query uses more than one metric view or a join." Outer CTEs that first aggregate one metric view and then join the result are allowed, because the inner query is a valid metric query and the outer query reads ordinary columns.

The warehouse sends Cube the original SQL, workspace id, querying user id, warehouse id, and current catalog and schema. Cube’s security context carries those values. The Cube driver uses the owner id of the referenced metric view when it runs source SQL.

## Pre-aggregations

`materialization` is optional. When present, Cube’s refresh worker builds the listed pre-aggregations into Cube Store on the given schedule. Queries still target the metric view. Cube uses a matching pre-aggregation when it can, otherwise it reads sources.

Authors with `EDIT` can trigger a refresh from Overview. Refresh status and the last error show on that tab.

Pre-aggregations are not catalog tables and never appear in Catalog Explorer.

Local Cube Store data lives on a Docker volume. Helm mounts a persistent volume for the Cube service.

## Dashboards

A dataset may be `kind: sql` (today’s behavior) or `kind: metric_view`.

A metric-view dataset stores `catalog`, `schema`, `name`, selected fields, selected measures, optional filters, and optional parameter values. CompassX generates:

```sql
SELECT field, MEASURE(measure)
FROM catalog.schema.name
WHERE ...
GROUP BY ALL
```

and runs it through the warehouse. Widgets bind to returned columns. Display names and formats from the metric view are the default widget labels and number formats. Client-side `SUM`/`AVG` transforms stay available for SQL datasets. Metric-view datasets already return aggregated measures, so widgets use those columns as values and do not wrap them in another `SUM` unless the author chooses a transform.

SQL datasets that contain `MEASURE()` keep working, because they run on the warehouse path above.

## Nova

Nova tools:

- `list_metric_views`: metric views the user can `BROWSE` in this workspace.
- `describe_metric_view`: YAML, fields, measures, synonyms, compile status.
- `draft_metric_view`: propose YAML from natural language or from an existing view. Does not save.
- `save_metric_view`: save YAML when the user can `EDIT` or is creating with the create privileges above. Nova shows the draft and saves only after the user confirms.
- `query_metric_view`: run a `MEASURE()` query through the warehouse.

`answer_from_data` prefers a metric view when the question matches its name, field, measure, synonym, or comment. It does not invent a measure that is not on the view.

Catalog editor tools treat metric views as catalog objects.

## Migration

1. Add `catalog_v2_metric_views` and governance type `metric_view`.
2. For each `ontology_metric_views` row, write a catalog metric view with equivalent YAML: `source`, `joins`, `filter`, `fields` from dimensions, `measures`, and `materialization` from grain plus `refresh_interval_minutes`.
3. Copy ownership. The old path required source `SELECT` to query, so migration grants `SELECT` on the new metric view to each principal who currently has `SELECT` on every source table. Principals who can `BROWSE` a source but cannot `SELECT` it receive `BROWSE` on the metric view. Workspace admins receive `MANAGE`.
4. Point `ontology_domain_assets` rows of kind `metric_view` at the new catalog ids.
5. Switch the warehouse gate from rewrite-to-SQL to Cube execution.
6. Remove the Ontology Manager metric editor, `/api/v1/ontology/metric-views`, the metrics rewrite service, Helm metrics deployment, and Compose `metrics` service.
7. Drop `__mat` tables and `ontology_metric_views` after the warehouse no longer reads them.

Queries that used the old three-part names keep working, because migration preserves `catalog.schema.name`.

## Deployment

Compose and Helm add one `cube` service from `cubejs/cube`, with CompassX `cube.py`, the Cube driver, and env:

- `CUBEJS_API_SECRET`
- `CUBE_SQL_HTTP` enabled
- `COMPASSX_WAREHOUSE_INTERNAL_URL`
- `COMPASSX_CUBE_TOKEN`
- account database is not mounted into Cube; Cube loads models over the internal API

The backend and warehouse receive `CUBE_SERVICE_URL` and `CUBE_SERVICE_TOKEN`. The old `METRIC_SERVICE_URL` is removed after migration.

Cube listens on the Compose network only. It is not published to the host in production Helm. Local Compose may publish the Cube HTTP port for debugging.

## Error handling

Validation errors return 400 with the sentence from the tables above. Missing privilege returns 403. Unknown object returns 404. Cube or warehouse source failure returns 400 with the engine sentence, and Overview shows `compile_error` or refresh `last_error`. Logs include metric view id, workspace id, and status. Logs do not include source SQL or YAML bodies.

## Testing

- YAML validation: required keys, rejected subqueries, field/measure rules, window and parameter compile failures.
- Compiler: source, join, filter, simple measures, composed measures, materialization, parameters.
- Governance: create privileges, consumer `SELECT` without source `SELECT`, owner source check, cascade from schema `SELECT`.
- Warehouse gate: non-metric SQL unchanged; metric SQL goes to Cube; Cube down fails closed; inner source SQL cannot reference a metric view.
- Catalog API and Explorer: create from table, list in schema, tabs, save YAML, delete.
- Dashboards: metric-view dataset generates `MEASURE()` SQL and widgets read measure columns.
- Nova: describe, draft, confirm-save, query.
- Migration: ontology row becomes a catalog metric view with the same three-part name; old rewrite service is unused.

## Implementation order

One spec, built in this order:

1. Catalog table, governance, YAML validation, Cube service, compiler, warehouse-to-Cube query path.
2. Catalog Explorer list, create, detail, visual editor, YAML editor.
3. Pre-aggregations, refresh, Overview status.
4. Dashboard metric-view datasets.
5. Nova tools and editor panel.
6. Parameters, window measures, migration, removal of the ontology metric engine.

Each step leaves the product usable. Step 1 can be exercised with API and SQL before the visual editor exists. Step 6 is last so migration does not cut over until Cube execution works.
