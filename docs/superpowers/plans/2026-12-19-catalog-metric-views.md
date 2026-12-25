# Catalog metric views Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make metric views first-class catalog objects with Databricks-style Catalog Explorer UX, Cube Core as the headless engine, and `MEASURE()` queries through the SQL warehouse.

**Architecture:** CompassX stores Databricks-style YAML on `catalog_v2_metric_views` and compiles it to a Cube model per workspace. The warehouse detects metric SQL, checks `SELECT` on the metric view, and sends the query to one Cube service. Cube reads source tables through an internal warehouse endpoint that runs as the metric view owner. Pre-aggregations live in Cube Store. Ontology metric views migrate onto this path, then the custom rewrite service is removed.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, sqlglot, PyYAML, Cube Core (`cubejs/cube`), React Catalog Explorer, existing governance grants, pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-catalog-metric-views-design.md`

**Commit rule:** Do not commit unless the user asks. Skip every Commit step until then.

---

## File map

| Path | Responsibility |
| --- | --- |
| `backend/alembic_account/versions/0011_catalog_metric_views.py` | Create `catalog_v2_metric_views` |
| `backend/app/catalog/models.py` | `UnifiedCatalogMetricView` |
| `backend/app/catalog/asset_type.py` | `MetricViewAssetType` |
| `backend/app/catalog/metric_views/errors.py` | User-facing sentences |
| `backend/app/catalog/metric_views/yaml_validate.py` | Parse and validate YAML |
| `backend/app/catalog/metric_views/compile.py` | YAML → Cube YAML files |
| `backend/app/catalog/metric_views/service.py` | Create, update, list, delete, default YAML |
| `backend/app/catalog/metric_views/routes.py` | Catalog HTTP API |
| `backend/app/catalog/metric_views/internal.py` | Cube model + schema_version endpoints |
| `backend/app/governance/privileges.py` | `METRIC_VIEW` securable |
| `backend/app/governance/securable.py` | `Securable.metric_view` |
| `backend/app/sql_warehouse/query/metric_gate.py` | Detect metric SQL, call Cube, fail closed |
| `backend/app/sql_warehouse/internal_cube.py` | Owner-run source SQL for Cube driver |
| `backend/cube/cube.py` | Cube config: repository, app id, driver |
| `backend/cube/driver.js` | CompassX warehouse driver |
| `deployments/docker-compose/docker-compose.yml` | `cube` service |
| `frontend/src/modules/data/metricViews/` | Catalog Explorer metric view UI |
| `frontend/src/modules/dashboards/` | Metric-view datasets |
| `backend/sandbox_nova/tools/platform.py` | Nova metric view tools |

Keep `DataCatalog.tsx` from growing: metric view list, detail, and editor live under `frontend/src/modules/data/metricViews/`. `DataCatalog.tsx` only adds the schema group, create actions, selection kind, and route wiring.

---

### Task 1: Governance and catalog table

**Files:**
- Modify: `backend/app/governance/privileges.py`
- Modify: `backend/app/governance/securable.py`
- Modify: `backend/app/catalog/models.py`
- Modify: `backend/app/catalog/asset_type.py`
- Create: `backend/alembic_account/versions/0011_catalog_metric_views.py`
- Modify: `frontend/src/modules/governance/governanceTypes.ts`
- Test: `backend/tests/unit/test_catalog_metric_view_governance.py`

- [ ] **Step 1: Write the failing test**

```python
from app.governance.privileges import APPLICABLE_PRIVILEGES, Privilege, SecurableType
from app.governance.securable import Securable

def test_metric_view_is_catalog_path_securable():
    assert SecurableType.METRIC_VIEW.value == "metric_view"
    assert APPLICABLE_PRIVILEGES[SecurableType.METRIC_VIEW] == frozenset({
        Privilege.BROWSE, Privilege.SELECT, Privilege.EDIT, Privilege.MANAGE,
    })
    securable = Securable.metric_view("sales", "public", "orders_kpis")
    assert securable.asset == "orders_kpis"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/unit/test_catalog_metric_view_governance.py -v`
Expected: FAIL with `METRIC_VIEW` missing

- [ ] **Step 3: Add securable, model, asset type, migration**

In `privileges.py` add `METRIC_VIEW = "metric_view"` to `SecurableType` and `CATALOG_PATH_SECURABLES`. Add applicable privileges `BROWSE`, `SELECT`, `EDIT`, `MANAGE`. Cascade already grants catalog/schema `SELECT` to descendants once the type is a catalog-path securable; confirm `resolver.py` iterates `CATALOG_PATH_SECURABLES` rather than a hard-coded list.

In `securable.py`:

```python
@classmethod
def metric_view(cls, catalog: str, schema: str, name: str) -> "Securable":
    return cls(SecurableType.METRIC_VIEW, catalog=catalog, schema=schema, asset=name)
```

In `models.py`:

```python
class UnifiedCatalogMetricView(Base):
    __tablename__ = "catalog_v2_metric_views"
    __table_args__ = (
        UniqueConstraint("catalog_name", "schema_name", "name", name="uq_catalog_v2_metric_view_name"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    catalog_name: Mapped[str] = mapped_column(String(255), nullable=False)
    schema_name: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    yaml_definition: Mapped[str] = mapped_column(Text, nullable=False)
    compiled_ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    compile_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
```

Migration `0011_catalog_metric_views` revises `0010_workspace_ontology` and creates that table plus the unique constraint.

`MetricViewAssetType.kind = "metric_view"`, storage sub-path `metric_views/<name>`, `on_delete` no-op. Register it in `asset_type.py`.

Add `'metric_view'` to frontend `SecurableType`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/unit/test_catalog_metric_view_governance.py -v`
Expected: PASS

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 2: YAML validation

**Files:**
- Create: `backend/app/catalog/metric_views/__init__.py`
- Create: `backend/app/catalog/metric_views/errors.py`
- Create: `backend/app/catalog/metric_views/yaml_validate.py`
- Test: `backend/tests/unit/test_metric_view_yaml.py`

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml, MetricViewYamlError

VALID = """
version: "1.1"
source: sales.public.orders
fields:
  - name: status
    expr: source.o_orderstatus
measures:
  - name: order_count
    expr: COUNT(*)
"""

def test_parse_valid_yaml():
    doc = parse_metric_view_yaml(VALID)
    assert doc.source_table == ("sales", "public", "orders")
    assert doc.fields[0].name == "status"
    assert doc.measures[0].name == "order_count"

def test_reject_select_star_source_subquery_in_field():
    bad = VALID.replace("source.o_orderstatus", "(SELECT 1)")
    with pytest.raises(MetricViewYamlError, match="scalar"):
        parse_metric_view_yaml(bad)

def test_reject_missing_version():
    with pytest.raises(MetricViewYamlError, match="version"):
        parse_metric_view_yaml("source: sales.public.orders\nfields:\n  - name: a\n    expr: a\n")

def test_dimensions_synonym():
    text = VALID.replace("fields:", "dimensions:")
    doc = parse_metric_view_yaml(text)
    assert doc.fields[0].name == "status"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/unit/test_metric_view_yaml.py -v`
Expected: FAIL with import error

- [ ] **Step 3: Implement parser**

`errors.py` holds sentences from the spec, including `"A field expression must be scalar."` and `"That expression is not allowed on a metric view."`

`yaml_validate.py` uses PyYAML `safe_load`. Rules:

- `version` must be `"1.1"`
- `source` is `catalog.schema.table` or a `SELECT` that does not mention a metric view
- `fields` or `dimensions`; at least one of fields/measures
- field/filter expressions parse with sqlglot duckdb and contain no subquery/DDL/DML
- measure expressions may be aggregates or composed aggregates
- names for the metric view itself are validated by the service, not the YAML `name` key (YAML has no object name)

Return a dataclass `MetricViewDocument` with `source_table`, `source_sql`, `joins`, `filter`, `fields`, `measures`, `parameters`, `materialization`, `comment`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/unit/test_metric_view_yaml.py -v`
Expected: PASS

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 3: Compile YAML to Cube models

**Files:**
- Create: `backend/app/catalog/metric_views/compile.py`
- Test: `backend/tests/unit/test_metric_view_compile.py`

- [ ] **Step 1: Write the failing test**

```python
from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml
from app.catalog.metric_views.compile import cube_name, compile_metric_view

YAML = """
version: "1.1"
source: sales.public.orders
joins:
  - name: customer
    source: sales.public.customer
    on: source.o_custkey = customer.c_custkey
filter: source.o_orderdate > '1990-01-01'
fields:
  - name: Order Status
    expr: source.o_orderstatus
measures:
  - name: Order Count
    expr: COUNT(1)
  - name: Total Revenue
    expr: SUM(source.o_totalprice)
"""

def test_cube_name():
    assert cube_name("sales", "public", "orders_kpis") == "sales__public__orders_kpis"

def test_compile_maps_fields_measures_join_filter():
    files = compile_metric_view("sales", "public", "orders_kpis", parse_metric_view_yaml(YAML))
    text = files[0]["content"]
    assert "name: sales__public__orders_kpis" in text
    assert "sql_table:" in text
    assert "Order Status" in text or "order_status" in text
    assert "count" in text.lower() or "Order Count" in text
```

Cube member names cannot contain spaces. Compile slugifies member names (`order_status`) and sets `title` to the YAML name so SQL can still use the display name if Cube exposes titles; the warehouse rewrite maps YAML field names to Cube members before sending SQL. Document that mapping in `compile.py` as `member_name(label: str) -> str`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/unit/test_metric_view_compile.py -v`
Expected: FAIL

- [ ] **Step 3: Implement compiler**

`compile_metric_view(...)` returns `[{"fileName": "sales__public__orders_kpis.yml", "content": "..."}]`.

Table source → `sql_table: sales.public.orders` (Cube driver will receive SQL using warehouse-qualified names later; compilation stores the three-part name and the driver/warehouse resolves it).

Simple measures:

- `COUNT(*)` / `COUNT(1)` → `type: count`
- `SUM(x)` → `type: sum`, `sql: x`
- `AVG`/`MIN`/`MAX` similarly
- `COUNT(DISTINCT x)` → `type: count_distinct`

Composed measures → `type: number` with SQL referencing `{measure}`.

Joins → Cube joins, `relationship: many_to_one`.

If compilation throws, raise `MetricViewYamlError` with the exception text stored as `compile_error`.

Window measures: if `window` is present and cannot be mapped to Cube `rolling_window`, raise `"That window measure cannot be compiled."`

Parameters: emit Cube SQL that references `{FILTER_PARAMS.cube.param}`.

Materialization: emit `pre_aggregations` rollups.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/unit/test_metric_view_compile.py -v`
Expected: PASS

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 4: Catalog service and HTTP routes

**Files:**
- Create: `backend/app/catalog/metric_views/service.py`
- Create: `backend/app/catalog/metric_views/routes.py`
- Create: `backend/app/catalog/metric_views/internal.py`
- Modify: `backend/app/main.py` — include routers
- Modify: `backend/app/catalog/models.py` if schemas relationship is needed
- Test: `backend/tests/unit/test_catalog_metric_view_service.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_default_yaml_from_columns():
    yaml_text = default_yaml_for_table("sales", "public", "orders", ["o_orderkey", "o_totalprice"])
    assert "source: sales.public.orders" in yaml_text
    assert "COUNT(*)" in yaml_text
    assert "o_orderkey" in yaml_text

def test_name_collision_with_table(db_with_table):
    with pytest.raises(MetricViewYamlError, match="already"):
        create_metric_view(...)
```

Use an in-memory SQLite account session with `UnifiedCatalog`, `UnifiedCatalogSchema`, `UnifiedCatalogTable`, and `UnifiedCatalogMetricView` tables, matching `test_metric_rewrite.py`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/unit/test_catalog_metric_view_service.py -v`
Expected: FAIL

- [ ] **Step 3: Implement service and routes**

`service.py`:

- `IDENT = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}\Z")`
- `default_yaml_for_table(...)` writes version 1.1, source, one field per column (`expr: source.col`), measure `count`
- `create_metric_view` checks schema exists, name free in tables and metric views, parses YAML, compiles, stores row, records lineage edges on `catalog_v2_lineage` when source tables exist
- `update_metric_view` replaces YAML, recompiles
- `list_metric_views`, `get_metric_view`, `delete_metric_view`
- Owner `SELECT` on sources is checked by the route via `guard.can(Privilege.SELECT, Securable.table(...))`

Routes under `/api/v1/catalog`:

- `GET /catalogs/{catalog}/schemas/{schema}/metric-views`
- `POST /catalogs/{catalog}/schemas/{schema}/metric-views` body: `{name, yaml_definition?, source_catalog?, source_schema?, source_table?}`
- `GET .../metric-views/{name}`
- `PUT .../metric-views/{name}` body: `{yaml_definition, description?}`
- `DELETE .../metric-views/{name}`
- `POST .../metric-views/{name}/preview` body: `{kind: field|measure, name}` runs a Cube query with limit 20
- `POST .../metric-views/{name}/refresh` triggers Cube pre-aggregation refresh

Create: `guard.require(CREATE, schema)`, source `SELECT`, `claim_ownership(Securable.metric_view(...))`.
List: filter `BROWSE`.
Get: require `BROWSE`.
Update: require `EDIT`.
Delete: require `MANAGE`.

Internal routes, bearer `CUBE_SERVICE_TOKEN`:

- `GET /internal/cube/models?workspace_id=`
- `GET /internal/cube/schema-version?workspace_id=`

Workspace visibility: include metric views whose catalog is bound to the workspace or `all_workspaces`.

Include routers in `main.py`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/unit/test_catalog_metric_view_service.py tests/unit/test_metric_view_yaml.py tests/unit/test_metric_view_compile.py -v`
Expected: PASS

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 5: Cube service, driver, and warehouse source endpoint

**Files:**
- Create: `backend/cube/cube.py`
- Create: `backend/cube/driver.js`
- Create: `backend/cube/package.json`
- Create: `backend/app/sql_warehouse/internal_cube.py`
- Modify: `backend/app/main.py`
- Modify: `deployments/docker-compose/docker-compose.yml`
- Modify: `deployments/helm/compassx/values.yaml` and add `deployments/helm/compassx/templates/cube/`
- Modify: `backend/compassx/launchers/docker_compose.py` so backend compose mapping includes `cube` (keep `metrics` until Task 11)
- Test: `backend/tests/unit/test_cube_source_sql.py`

- [ ] **Step 1: Write the failing test**

```python
from app.sql_warehouse.query.metric_gate import MetricGateError
from app.sql_warehouse.internal_cube import reject_metric_source_sql

def test_inner_sql_cannot_use_measure():
    with pytest.raises(MetricGateError, match="MEASURE"):
        reject_metric_source_sql("SELECT MEASURE(x) FROM sales.public.orders_kpis")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/unit/test_cube_source_sql.py -v`
Expected: FAIL

- [ ] **Step 3: Implement Cube runtime wiring**

`internal_cube.py`:

- `POST /internal/cube/source-query` with bearer `CUBE_SERVICE_TOKEN`
- Body: `{sql, owner_id, workspace_id, warehouse_id?}`
- Reject SQL that mentions `MEASURE` or a known metric view
- Resolve a DuckDB warehouse in the workspace; if none, 400 `"Metric views need a DuckDB warehouse to read source tables."`
- Check owner still has `SELECT` on referenced tables; else `"The metric view owner cannot read a source table."`
- Execute with the existing DuckDB catalog plan as that owner
- Return columns and rows

`backend/cube/cube.py` (Cube Python config):

```python
from cube import config
import os, json, urllib.request

config.pg_sql_port = False  # HTTP SQL API only

@config("context_to_app_id")
def context_to_app_id(ctx):
    return f"CUBE_APP_{ctx['securityContext']['workspace_id']}"

@config("repository_factory")
def repository_factory(ctx):
    workspace_id = ctx["securityContext"]["workspace_id"]
    req = urllib.request.Request(
        os.environ["COMPASSX_API_INTERNAL_URL"] + f"/internal/cube/models?workspace_id={workspace_id}",
        headers={"Authorization": f"Bearer {os.environ['COMPASSX_CUBE_TOKEN']}"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))["files"]
```

`driver.js` posts SQL to `/internal/cube/source-query`.

Compose `cube` service: image `cubejs/cube:v1.3`, mount `backend/cube` to `/cube/conf`, env `CUBEJS_DEV_MODE=true` for local so refresh runs in-process, `COMPASSX_API_INTERNAL_URL=http://backend:8000`, token, volume `cube-store-data`. Backend env: `CUBE_SERVICE_URL=http://cube:4000`, `CUBE_SERVICE_TOKEN`.

Helm: Deployment + Service + PVC, ClusterIP only.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/unit/test_cube_source_sql.py -v`
Expected: PASS

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 6: Warehouse gate sends metric SQL to Cube

**Files:**
- Modify: `backend/app/sql_warehouse/query/metric_gate.py`
- Modify: `backend/app/sql_warehouse/query/executor.py`
- Test: `backend/tests/unit/test_metric_cube_gate.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_non_metric_sql_unchanged():
    sql = "SELECT 1"
    assert gate_sql(engine="duckdb", sql=sql, metric_views=set(), catalog="c", schema="s", workspace_id="w") == sql

def test_metric_sql_calls_cube_and_returns_rows_marker():
    def fake_cube(**kwargs):
        return {"columns": ["n"], "rows": [[1]], "sql": kwargs["sql"]}
    # gate for Cube path returns a CubeQuery marker or executor branches before adapter.execute
```

The executor currently replaces SQL with rewritten SQL and runs DuckDB. Change it so metric SQL does not go to the adapter. `execute_metric_query(...)` calls Cube `/cubejs-api/v1/cubesql` with a JWT or security context headers Cube accepts (`workspace_id`, `user_id`, `owner_id`). Timeout 30s. Failure sentence: `"The metric engine could not run this query."`

Also test:

- `SELECT *` → `"Metric view queries cannot use SELECT *."`
- missing SELECT → `"You need SELECT on this metric view."`
- Cube down → engine sentence
- `GROUP BY ALL` expands to selected fields
- three-part name rewrites to `catalog__schema__name`
- YAML field `Order Status` rewrites to compiled member name

Keep `__mat` rejection until Task 11.

Stop requiring DuckDB for the *outer* warehouse. Source execution still needs a DuckDB warehouse.

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/unit/test_metric_cube_gate.py -v`
Expected: FAIL

- [ ] **Step 3: Implement gate and executor branch**

Replace rewrite-client usage in `gate_sql` with validation + Cube execution helper. `executor.run` if metric query: skip adapter, call Cube, store rows on the query record, return the same result shape as today (`columns`, `rows`, `rows_returned`).

Load metric views from `catalog_v2_metric_views` for catalogs visible to the workspace, not `ontology_metric_views`. During the transition before Task 11, if a catalog row exists use it; ontology names that have not migrated still need the old path until Task 11. Spec says switch the gate at migration. Until Task 11, keep the old rewrite path for ontology views and use Cube for catalog metric views. If a name exists in both, catalog wins.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/unit/test_metric_cube_gate.py tests/unit/test_metric_rewrite.py -v`
Expected: PASS

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 7: Catalog Explorer UI

**Files:**
- Create: `frontend/src/modules/data/metricViews/metricViewApi.ts`
- Create: `frontend/src/modules/data/metricViews/MetricViewDetail.tsx`
- Create: `frontend/src/modules/data/metricViews/MetricViewEditor.tsx`
- Create: `frontend/src/modules/data/metricViews/yamlCodec.ts`
- Modify: `frontend/src/modules/data/pages/DataCatalog.tsx` — selection kind, schema group, create actions, deep link
- Modify: `frontend/src/App.tsx` — route `data-catalog/:catalog/:schema/metric-view/:metricView`
- Test: `frontend/src/modules/data/metricViews/yamlCodec.test.ts`

- [ ] **Step 1: Write the failing frontend test**

```typescript
import { parseMetricYaml, toMetricYaml } from './yamlCodec';

test('round trip fields and measures', () => {
  const doc = parseMetricYaml(`version: "1.1"\nsource: sales.public.orders\nfields:\n  - name: status\n    expr: source.status\nmeasures:\n  - name: n\n    expr: COUNT(*)\n`);
  expect(doc.fields[0].name).toBe('status');
  expect(toMetricYaml(doc)).toContain('COUNT(*)');
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- yamlCodec.test.ts`
Expected: FAIL

- [ ] **Step 3: Implement UI**

Schema page lists Metric views. Table hero Create menu: Metric view. Schema Create menu: Metric view.

Detail tabs: Overview, Fields and measures, YAML, Permissions (`securableType="metric_view"`), Lineage.

Editor: UI / YAML toggle, Save, Preview. Create from table calls POST with source table so the API fills default YAML.

Query button opens SQL warehouse with the starter `MEASURE()` statement from the spec.

Do not add the Nova side panel until Task 9.

- [ ] **Step 4: Run tests and typecheck**

Run: `cd frontend && npm test -- yamlCodec.test.ts`
Expected: PASS

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 8: Pre-aggregations

**Files:**
- Modify: `backend/app/catalog/metric_views/compile.py`
- Modify: `backend/app/catalog/metric_views/routes.py` refresh endpoint
- Modify: `frontend/src/modules/data/metricViews/MetricViewDetail.tsx`
- Test: `backend/tests/unit/test_metric_view_compile.py` add materialization case

- [ ] **Step 1: Write the failing test**

```python
def test_materialization_compiles_to_pre_aggregation():
    yaml_text = VALID + """
materialization:
  schedule: 60 minutes
  pre_aggregations:
    - name: by_status
      dimensions: [status]
      measures: [order_count]
"""
    files = compile_metric_view("sales", "public", "orders_kpis", parse_metric_view_yaml(yaml_text))
    assert "pre_aggregations" in files[0]["content"]
    assert "by_status" in files[0]["content"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/unit/test_metric_view_compile.py::test_materialization_compiles_to_pre_aggregation -v`
Expected: FAIL

- [ ] **Step 3: Compile materialization and show refresh on Overview**

Refresh endpoint calls Cube pre-aggregation API or recompiles schema version so the refresh worker rebuilds. Store last refresh error on the metric view row: add nullable `last_refresh_error` and `last_refreshed_at` in a follow-up migration `0012_metric_view_refresh.py` if Task 1 did not include them. Prefer adding those columns in Task 1 if this task has not shipped; otherwise add `0012`.

- [ ] **Step 4: Run tests**

Expected: PASS

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 9: Dashboards and Nova

**Files:**
- Modify: dashboard dataset editor and query path in `frontend/src/modules/dashboards/` and `backend/app/dashboards/shared/support.py`
- Modify: `backend/sandbox_nova/tools/platform.py`
- Modify: `backend/app/agent_runtime/sandbox_tools.py` and catalog editor tool
- Modify: `frontend/src/modules/data/metricViews/MetricViewEditor.tsx` Nova panel
- Test: `backend/tests/unit/test_metric_view_dataset_sql.py`
- Test: `backend/tests/unit/test_nova_metric_view_tools.py`

- [ ] **Step 1: Write failing tests**

```python
from app.dashboards.metric_dataset import metric_dataset_sql

def test_metric_dataset_sql():
    sql = metric_dataset_sql({
        "kind": "metric_view",
        "catalog": "sales",
        "schema": "public",
        "name": "orders_kpis",
        "fields": ["status"],
        "measures": ["order_count"],
    })
    assert "MEASURE(order_count)" in sql
    assert "FROM sales.public.orders_kpis" in sql
    assert "GROUP BY ALL" in sql
```

- [ ] **Step 2: Run tests to verify they fail**

- [ ] **Step 3: Implement dataset SQL generation, widget binding without extra SUM, Nova tools `list_metric_views`, `describe_metric_view`, `draft_metric_view`, `save_metric_view`, `query_metric_view`. Save requires confirm. `answer_from_data` looks up metric views first.**

- [ ] **Step 4: Run tests** Expected: PASS

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 10: Parameters and window measures

**Files:**
- Modify: `backend/app/catalog/metric_views/yaml_validate.py`
- Modify: `backend/app/catalog/metric_views/compile.py`
- Modify: `backend/app/sql_warehouse/query/metric_gate.py`
- Test: `backend/tests/unit/test_metric_view_yaml.py` and `test_metric_cube_gate.py`

- [ ] **Step 1: Write failing tests** for parameter YAML parse, TVF rewrite `orders_kpis(discount => 0.1)`, and window compile failure sentence.

- [ ] **Step 2: Run to fail**

- [ ] **Step 3: Implement parse, compile, query rewrite**

- [ ] **Step 4: Run to pass**

- [ ] **Step 5: Commit** — skip unless the user asks.

---

### Task 11: Migrate ontology metric views and remove the old engine

**Files:**
- Create: `backend/alembic_account/versions/0012_migrate_ontology_metric_views.py` (or `0013` if refresh columns used `0012`)
- Create: `backend/app/catalog/metric_views/migrate.py`
- Modify: Ontology Manager UI to remove metric editor
- Modify: `backend/app/ontology/context/routes.py` remove metric view routes
- Modify: warehouse gate to Cube only
- Modify: compose, helm, `docker_compose.py`, `test_deployment_mode.py` — replace `metrics` with `cube`
- Modify: `backend/app/main.py` drop `internal_metrics_router`
- Test: `backend/tests/unit/test_migrate_ontology_metric_views.py`

- [ ] **Step 1: Write the failing test**

```python
def test_ontology_row_becomes_catalog_yaml():
    yaml_text = ontology_row_to_yaml(row)
    assert "source: sales.public.orders" in yaml_text
    assert "fields:" in yaml_text
```

- [ ] **Step 2: Run to fail**

- [ ] **Step 3: Migration copies rows, grants, domain asset ids; drops `__mat` tables when warehouse is reachable; drops `ontology_metric_views`. Remove metrics service files only after gate no longer imports rewrite.**

Keep `backend/app/metrics/` deletion for last. Update tests that imported rewrite.

- [ ] **Step 4: Run**

`cd backend && python -m pytest tests/unit/test_migrate_ontology_metric_views.py tests/unit/test_metric_cube_gate.py tests/unit/test_catalog_metric_view_service.py -v`

- [ ] **Step 5: Commit** — skip unless the user asks.

---

## Spec coverage

| Spec section | Task |
| --- | --- |
| Catalog object, YAML, compile | 1–4 |
| Permissions | 1, 4, 6 |
| Catalog Explorer | 7 |
| Query path, Cube driver, owner-run sources | 5–6 |
| Pre-aggregations | 8 |
| Dashboards | 9 |
| Nova | 9 |
| Parameters, windows | 10 |
| Migration, retire rewrite service | 11 |
| Deployment | 5, 11 |

## Execution notes

Run backend tests from `backend/`. Run frontend tests from `frontend/`. After UI work, verify Catalog Explorer in the browser: create from a table, save YAML, query `MEASURE()`, open permissions.
