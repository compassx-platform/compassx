import hashlib
import logging
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException

from app.sql_warehouse.engine.router import get_adapter
from app.sql_warehouse.query.metric_gate import (
    MetricGateError,
    gate_sql,
    requires_metric_gate_before_cache,
)
from app.sql_warehouse.catalog.duckdb_resolver import build_duckdb_catalog_plan
from app.sql_warehouse.query.json_values import to_json_value
from app.sql_warehouse.query.query_record import QueryRecordStore
from app.sql_warehouse.query.result_cache import result_cache
from app.sql_warehouse.warehouse.resource_policy import enforce_policy

logger = logging.getLogger(__name__)


def _sql_cache_hash(
    sql: str,
    *,
    max_rows: int,
    catalog: str | None,
    schema_name: str | None,
) -> str:
    cache_key_content = f"{sql}__limit={max_rows}__cat={catalog}__sch={schema_name}"
    return hashlib.sha256(cache_key_content.encode("utf-8")).hexdigest()


class QueryExecutor:
    def __init__(self, db, data_db=None):
        self.db = db
        self.data_db = data_db or db
        self.records = QueryRecordStore(self.data_db)
        self.cache = result_cache

    async def _return_cache_hit(
        self,
        *,
        query_id: str,
        warehouse,
        user_id: str,
        session_id: str | None,
        sql_text: str,
        sql_hash: str,
        source: str,
        dashboard_id: str | None,
        dataset_id: str | None,
        run_by_user_id: str | None,
        run_by_user_name: str | None,
        cached: dict,
    ) -> dict:
        logger.info(
            "query_cache_hit",
            extra={"sql_hash": sql_hash, "warehouse_id": warehouse.id},
        )
        self.records.create(
            id=query_id,
            warehouse_id=warehouse.id,
            user_id=user_id,
            session_id=session_id,
            sql_text=sql_text,
            sql_hash=sql_hash,
            status="succeeded",
            engine=warehouse.engine,
            source=source,
            dashboard_id=dashboard_id,
            dataset_id=dataset_id,
            run_by_user_id=run_by_user_id,
            run_by_user_name=run_by_user_name,
            cache_hit=True,
            rows_returned=cached.get("rows_returned", 0),
            duration_ms=0,
        )
        return {
            **cached,
            "query_id": query_id,
            "warehouse_id": str(warehouse.id),
            "cache_hit": True,
        }

    async def run(
        self,
        warehouse,
        sql: str,
        user_id: str,
        session_id: str | None = None,
        max_rows: int = 10000,
        catalog: str | None = None,
        schema_name: str | None = None,
        source: str = "sql_editor",
        dashboard_id: str | None = None,
        dataset_id: str | None = None,
        run_by_user_id: str | None = None,
        run_by_user_name: str | None = None,
        workspace_id: str | None = None,
        metric_views: set[tuple[str, str, str]] | None = None,
        account_db=None,
        can_select_metric=None,
    ) -> dict:
        original_sql = sql
        views = metric_views or set()
        catalog_value = catalog or ""
        schema_value = schema_name or ""
        original_sql_hash = _sql_cache_hash(
            original_sql,
            max_rows=max_rows,
            catalog=catalog,
            schema_name=schema_name,
        )
        needs_gate_before_cache = requires_metric_gate_before_cache(
            original_sql,
            metric_views=views,
            catalog=catalog_value,
            schema=schema_value,
        )
        enforce_policy(warehouse, self.records)

        if not session_id and not needs_gate_before_cache:
            cached = await self.cache.get(original_sql_hash, str(warehouse.id))
            if cached:
                return await self._return_cache_hit(
                    query_id=str(uuid.uuid4()),
                    warehouse=warehouse,
                    user_id=user_id,
                    session_id=session_id,
                    sql_text=original_sql,
                    sql_hash=original_sql_hash,
                    source=source,
                    dashboard_id=dashboard_id,
                    dataset_id=dataset_id,
                    run_by_user_id=run_by_user_id,
                    run_by_user_name=run_by_user_name,
                    cached=cached,
                )

        query_id = str(uuid.uuid4())
        self.records.create(
            id=query_id,
            warehouse_id=warehouse.id,
            user_id=user_id,
            session_id=session_id,
            sql_text=original_sql,
            sql_hash=original_sql_hash,
            status="queued",
            engine=warehouse.engine,
            source=source,
            dashboard_id=dashboard_id,
            dataset_id=dataset_id,
            run_by_user_id=run_by_user_id,
            run_by_user_name=run_by_user_name,
            cache_hit=False,
        )
        self.records.register_active(query_id, warehouse.id, query_id)
        cube_result = None
        sql = original_sql
        try:
            cube_result = self._maybe_run_catalog_metric_query(
                sql=original_sql,
                views=views,
                catalog=catalog_value,
                schema=schema_value,
                workspace_id=workspace_id or "",
                user_id=user_id,
                warehouse=warehouse,
                account_db=account_db,
                can_select_metric=can_select_metric,
            )
            if cube_result is None:
                sql = gate_sql(
                    engine=warehouse.engine,
                    sql=original_sql,
                    metric_views=views,
                    catalog=catalog_value,
                    schema=schema_value,
                    workspace_id=workspace_id or "",
                )
        except MetricGateError as exc:
            self.records.set_status(
                query_id,
                "failed",
                error_message=exc.sentence,
                completed_at=datetime.now(timezone.utc),
            )
            self.records.deregister_active(query_id)
            raise HTTPException(status_code=400, detail=exc.sentence) from exc

        executed_sql_hash = _sql_cache_hash(
            sql,
            max_rows=max_rows,
            catalog=catalog,
            schema_name=schema_name,
        )
        if not session_id:
            cached = await self.cache.get(executed_sql_hash, str(warehouse.id))
            if cached:
                self.records.set_status(
                    query_id,
                    "succeeded",
                    rows_returned=cached.get("rows_returned", 0),
                    duration_ms=0,
                    completed_at=datetime.now(timezone.utc),
                    result_payload=cached,
                    cache_hit=True,
                )
                self.records.deregister_active(query_id)
                logger.info(
                    "query_cache_hit",
                    extra={
                        "sql_hash": executed_sql_hash,
                        "warehouse_id": warehouse.id,
                    },
                )
                return {
                    **cached,
                    "query_id": query_id,
                    "warehouse_id": str(warehouse.id),
                    "cache_hit": True,
                }

        if cube_result is not None:
            rows = to_json_value(cube_result.get("rows") or [])
            payload = {
                **cube_result,
                "rows": rows[:max_rows],
                "rows_returned": min(len(rows), max_rows),
                "row_count": min(len(rows), max_rows),
            }
            self.records.set_status(
                query_id,
                "succeeded",
                rows_returned=payload["rows_returned"],
                duration_ms=payload.get("duration_ms", 0),
                completed_at=datetime.now(timezone.utc),
                result_payload=payload,
            )
            self.records.deregister_active(query_id)
            return {**payload, "query_id": query_id, "warehouse_id": str(warehouse.id), "cache_hit": False}

        policy = warehouse.resource_policy or {}
        adapter = get_adapter(warehouse)
        self.records.set_status(query_id, "running", started_at=datetime.now(timezone.utc))
        try:
            setup_sql = None
            if warehouse.engine == "duckdb":
                setup_sql = build_duckdb_catalog_plan(self.records.db, sql=sql).setup_sql
                if catalog:
                    if catalog.lower() in {"main", "temp", "system", "memory"}:
                        if schema_name:
                            setup_sql.append(f'USE "{schema_name}";')
                    else:
                        if schema_name:
                            setup_sql.append(f'USE "{catalog}"."{schema_name}";')
                        else:
                            setup_sql.append(f'USE "{catalog}";')
            result = await adapter.execute(
                sql=sql,
                query_id=query_id,
                timeout_sec=int(policy.get("query_timeout_sec", 300)),
                max_threads=policy.get("max_threads"),
                max_memory_mb=policy.get("max_memory_mb"),
                setup_sql=setup_sql,
            )
        except Exception as exc:
            self.records.set_status(query_id, "failed", error_message=str(exc), completed_at=datetime.now(timezone.utc))
            self.records.deregister_active(query_id)
            logger.info("query_completed", extra={"query_id": query_id, "warehouse_id": warehouse.id, "user_id": user_id, "engine": warehouse.engine, "status": "failed"})
            raise

        rows = to_json_value(result.rows[:max_rows])
        payload = {
            "columns": result.columns,
            "rows": rows,
            "rows_returned": len(rows),
            "row_count": len(rows),
            "truncated": len(result.rows) > max_rows,
            "bytes_scanned": result.bytes_scanned,
            "duration_ms": result.duration_ms,
            "execution_time_ms": result.duration_ms,
            "query_analysis": result.query_analysis,
        }
        if rows and len(rows) <= 10000:
            await self.cache.set(executed_sql_hash, str(warehouse.id), payload)
        self.records.set_status(
            query_id,
            "succeeded",
            rows_returned=len(rows),
            bytes_scanned=result.bytes_scanned,
            duration_ms=result.duration_ms,
            completed_at=datetime.now(timezone.utc),
            result_payload=payload,
            query_analysis=result.query_analysis,
        )
        self.records.deregister_active(query_id)
        logger.info(
            "query_completed",
            extra={"query_id": query_id, "warehouse_id": warehouse.id, "user_id": user_id, "engine": warehouse.engine, "status": "succeeded", "duration_ms": result.duration_ms, "rows_returned": len(rows), "cache_hit": False},
        )
        return {**payload, "query_id": query_id, "warehouse_id": str(warehouse.id), "cache_hit": False}

    def _maybe_run_catalog_metric_query(
        self,
        *,
        sql: str,
        views: set[tuple[str, str, str]],
        catalog: str,
        schema: str,
        workspace_id: str,
        user_id: str,
        warehouse,
        account_db,
        can_select_metric,
    ):
        from app.catalog.metric_views.service import get_metric_view, workspace_metric_views
        from app.sql_warehouse.cube_client import execute_cube_sql
        from app.sql_warehouse.query.metric_gate import (
            ENGINE_MESSAGE,
            JOIN_MESSAGE,
            MEASURE_REQUIRES_VIEW,
            SELECT_VIEW_MESSAGE,
            UNKNOWN_VIEW_MESSAGE,
            catalog_views_in_sql,
            mentions_metric_view,
            prepare_cube_sql,
        )

        if account_db is None:
            return None
        catalog_views = {
            (view.catalog_name, view.schema_name, view.name)
            for view in workspace_metric_views(account_db, workspace_id)
        }
        found = catalog_views_in_sql(
            sql, catalog_views=catalog_views, catalog=catalog, schema=schema
        )
        if not found:
            if "measure(" in sql.lower():
                ontology_only = views - catalog_views
                if mentions_metric_view(
                    sql, metric_views=ontology_only, catalog=catalog, schema=schema
                ):
                    return None
                raise MetricGateError(MEASURE_REQUIRES_VIEW)
            return None
        if len(found) != 1:
            raise MetricGateError(JOIN_MESSAGE)
        view_ref = found[0]
        if can_select_metric is None or not can_select_metric(*view_ref):
            raise MetricGateError(SELECT_VIEW_MESSAGE)
        view = get_metric_view(account_db, *view_ref)
        if view is None:
            raise MetricGateError(UNKNOWN_VIEW_MESSAGE)
        if not view.compiled_ok:
            raise MetricGateError(view.compile_error or ENGINE_MESSAGE)
        cube_sql = prepare_cube_sql(
            sql,
            catalog=catalog,
            schema=schema,
            view_ref=view_ref,
            yaml_definition=view.yaml_definition,
        )
        return execute_cube_sql(
            cube_sql,
            workspace_id=workspace_id,
            user_id=user_id,
            owner_id=view.owner,
            warehouse_id=str(warehouse.id),
        )