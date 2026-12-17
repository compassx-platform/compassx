"""Rewrite MEASURE queries against ontology metric views."""

from __future__ import annotations

from dataclasses import dataclass

from sqlglot import exp, parse, parse_one

from app.metrics.validate import (
    EXPRESSION_MESSAGE,
    MetricError,
    SCALAR_MESSAGE,
)
from app.ontology.context.models import OntologyMetricView

MULTI_VIEW_MESSAGE = "This query uses more than one metric view."
WORKSPACE_VIEW_MESSAGE = "That metric view is not in this workspace."
UNKNOWN_MEASURE_MESSAGE = "That measure is not on this metric view."
DIMENSION_GRAIN_MESSAGE = (
    "Filters and grouping on a metric view use its dimensions."
)

_FORBIDDEN_EMBED_ROOTS: tuple[type, ...] = (
    exp.Select,
    exp.Union,
    exp.With,
    exp.Copy,
    exp.Subquery,
)
if hasattr(exp, "Pragma"):
    _FORBIDDEN_EMBED_ROOTS = _FORBIDDEN_EMBED_ROOTS + (getattr(exp, "Pragma"),)


@dataclass(frozen=True)
class RewriteResult:
    sql: str
    used_materialization: bool
    reason: str


@dataclass
class _ParsedQuery:
    select_dimensions: list[str]
    select_measures: list[str]
    group_dimensions: list[str]
    where: exp.Expression | None
    having: exp.Expression | None
    all_dimension_names: set[str]


def rewrite_metric_sql(view: OntologyMetricView, sql: str) -> RewriteResult:
    parsed = _parse_query(sql, view)
    use_mat = _use_materialization(view, parsed)
    if use_mat:
        out = _build_materialization_sql(view, parsed)
        return RewriteResult(sql=out, used_materialization=True, reason="grain")
    out = _build_source_sql(view, parsed)
    return RewriteResult(sql=out, used_materialization=False, reason="source")


def _use_materialization(view: OntologyMetricView, parsed: _ParsedQuery) -> bool:
    if view.last_refreshed_at is None:
        return False
    grain = set(view.materialization_dimensions or [])
    if not parsed.all_dimension_names <= grain:
        return False
    measure_by_name = {m["name"]: m for m in view.measures or []}
    for name in parsed.select_measures:
        meta = measure_by_name.get(name)
        if meta is None or meta.get("kind") == "count_distinct":
            return False
    return True


def _reject_statement_semicolon(sql: str) -> None:
    in_single = False
    in_double = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch == "'" and not in_double:
            if in_single and i + 1 < len(sql) and sql[i + 1] == "'":
                i += 2
                continue
            in_single = not in_single
        elif ch == '"' and not in_single:
            if in_double and i + 1 < len(sql) and sql[i + 1] == '"':
                i += 2
                continue
            in_double = not in_double
        elif ch == ";" and not in_single and not in_double:
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        i += 1


def _parse_query(sql: str, view: OntologyMetricView) -> _ParsedQuery:
    _reject_statement_semicolon(sql)
    try:
        statements = parse(sql, read="duckdb")
    except Exception as exc:
        raise MetricError(DIMENSION_GRAIN_MESSAGE) from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise MetricError(DIMENSION_GRAIN_MESSAGE)
    select = statements[0]
    if select.find(exp.Union):
        raise MetricError(DIMENSION_GRAIN_MESSAGE)
    if select.args.get("with_"):
        raise MetricError(DIMENSION_GRAIN_MESSAGE)
    _reject_user_subqueries(select)

    from_ = select.args.get("from_")
    if from_ is None:
        raise MetricError(DIMENSION_GRAIN_MESSAGE)
    joins = select.args.get("joins") or []
    if joins:
        raise MetricError(MULTI_VIEW_MESSAGE)
    if from_.find(exp.Subquery):
        raise MetricError(DIMENSION_GRAIN_MESSAGE)
    table = from_.this
    if not isinstance(table, exp.Table):
        raise MetricError(DIMENSION_GRAIN_MESSAGE)
    if not _table_matches_view(table, view):
        raise MetricError(WORKSPACE_VIEW_MESSAGE)

    dim_names = {d["name"] for d in view.dimensions or []}
    measure_by_name = {m["name"]: m for m in view.measures or []}

    select_dimensions: list[str] = []
    select_measures: list[str] = []
    for projection in select.expressions:
        if isinstance(projection, exp.Star) or (
            isinstance(projection, exp.Column) and isinstance(projection.this, exp.Star)
        ):
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        measure_name = _measure_name_from_projection(projection)
        if measure_name is not None:
            if measure_name not in measure_by_name:
                raise MetricError(UNKNOWN_MEASURE_MESSAGE)
            select_measures.append(measure_name)
            continue
        dim_name = _dimension_name_from_projection(projection)
        if dim_name is None:
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        if dim_name not in dim_names:
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        select_dimensions.append(dim_name)

    group_dimensions = _parse_group_by(select, dim_names)
    where_expr = select.args.get("where")
    having_expr = select.args.get("having")
    filter_dims: set[str] = set()
    if where_expr is not None:
        _reject_measure_in_expr(where_expr.this)
        filter_dims |= _column_names_in_expr(where_expr.this, dim_names)
    if having_expr is not None:
        _reject_measure_in_expr(having_expr.this)
        filter_dims |= _column_names_in_expr(having_expr.this, dim_names)

    all_dimension_names = (
        set(select_dimensions) | set(group_dimensions) | filter_dims
    )

    return _ParsedQuery(
        select_dimensions=select_dimensions,
        select_measures=select_measures,
        group_dimensions=group_dimensions,
        where=where_expr.this if where_expr is not None else None,
        having=having_expr.this if having_expr is not None else None,
        all_dimension_names=all_dimension_names,
    )


def _reject_user_subqueries(select: exp.Select) -> None:
    for node in select.walk():
        if isinstance(node, exp.Subquery):
            raise MetricError(DIMENSION_GRAIN_MESSAGE)


def _table_matches_view(table: exp.Table, view: OntologyMetricView) -> bool:
    catalog = _identifier_value(table.catalog) or ""
    schema = _identifier_value(table.db) or ""
    name = _identifier_value(table.this) or ""
    return (
        catalog == view.catalog_name
        and schema == view.schema_name
        and name == view.name
    )


def _identifier_value(node: exp.Expression | None) -> str | None:
    if node is None:
        return None
    if isinstance(node, exp.Identifier):
        return node.name
    return str(node)


def _measure_name_from_projection(projection: exp.Expression) -> str | None:
    node = projection
    if isinstance(node, exp.Alias):
        node = node.this
    if isinstance(node, (exp.Anonymous, exp.Func)):
        name = (node.name or "").upper()
        if name != "MEASURE":
            return None
        expressions = node.expressions or []
        if len(expressions) != 1:
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        arg = expressions[0]
        if isinstance(arg, exp.Identifier):
            return arg.name
        if isinstance(arg, exp.Column) and not arg.table:
            name = _identifier_value(arg.this)
            if name is None:
                raise MetricError(DIMENSION_GRAIN_MESSAGE)
            return name
        raise MetricError(DIMENSION_GRAIN_MESSAGE)
    return None


def _dimension_name_from_projection(projection: exp.Expression) -> str | None:
    node = projection
    if isinstance(node, exp.Alias):
        node = node.this
    if isinstance(node, exp.Identifier):
        return node.name
    if isinstance(node, exp.Column) and not node.table:
        return _identifier_value(node.this)
    return None


def _parse_group_by(select: exp.Select, dim_names: set[str]) -> list[str]:
    group = select.args.get("group")
    if group is None:
        return []
    names: list[str] = []
    for expr in group.expressions:
        if isinstance(expr, exp.Identifier):
            name = expr.name
        elif isinstance(expr, exp.Column) and not expr.table:
            name = _identifier_value(expr.this)
        else:
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        if name not in dim_names:
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        names.append(name)
    return names


def _reject_measure_in_expr(expr: exp.Expression) -> None:
    for node in expr.walk():
        if isinstance(node, (exp.Anonymous, exp.Func)):
            if (node.name or "").upper() == "MEASURE":
                raise MetricError(DIMENSION_GRAIN_MESSAGE)


def _column_names_in_expr(expr: exp.Expression, dim_names: set[str]) -> set[str]:
    found: set[str] = set()
    for node in expr.walk():
        if isinstance(node, exp.Column):
            if node.table:
                raise MetricError(DIMENSION_GRAIN_MESSAGE)
            name = _identifier_value(node.this)
            if name is None:
                raise MetricError(DIMENSION_GRAIN_MESSAGE)
            if name not in dim_names:
                raise MetricError(DIMENSION_GRAIN_MESSAGE)
            found.add(name)
    return found


def _embed_dimension(expr: str) -> exp.Expression:
    return _embed_expression(expr, message=SCALAR_MESSAGE)


def _embed_allowed(expr: str) -> exp.Expression:
    return _embed_expression(expr, message=EXPRESSION_MESSAGE)


def _qualified_table(catalog: str, schema: str, table: str) -> exp.Table:
    return exp.Table(
        this=exp.to_identifier(table, quoted=True),
        db=exp.to_identifier(schema, quoted=True),
        catalog=exp.to_identifier(catalog, quoted=True),
    )


def _embed_expression(expr: str, *, message: str) -> exp.Expression:
    try:
        root = parse_one(expr, read="duckdb")
    except Exception as exc:
        raise MetricError(message) from exc
    if isinstance(root, _FORBIDDEN_EMBED_ROOTS):
        raise MetricError(message)
    for node in root.walk():
        if isinstance(node, exp.Subquery):
            raise MetricError(message)
    return root


def _build_source_sql(view: OntologyMetricView, parsed: _ParsedQuery) -> str:
    dim_by_name = {d["name"]: d for d in view.dimensions or []}
    measure_by_name = {m["name"]: m for m in view.measures or []}
    inner_dim_names = [
        d["name"] for d in view.dimensions or [] if d["name"] in parsed.all_dimension_names
    ]

    inner_exprs: list[exp.Expression] = []
    inner_group: list[exp.Expression] = []
    for dim_name in inner_dim_names:
        dim_expr = _embed_dimension(str(dim_by_name[dim_name]["expr"]))
        inner_exprs.append(
            exp.alias_(dim_expr, exp.to_identifier(dim_name), copy=False)
        )
        inner_group.append(dim_expr)

    for measure_name in parsed.select_measures:
        measure_expr = _embed_allowed(str(measure_by_name[measure_name]["expr"]))
        inner_exprs.append(
            exp.alias_(
                measure_expr, exp.to_identifier(measure_name), copy=False
            )
        )

    source_table = _qualified_table(
        view.source_catalog,
        view.source_schema,
        view.source_table,
    )
    inner = exp.Select(expressions=inner_exprs)
    inner.set("from_", exp.From(this=source_table))

    view_joins: list[exp.Join] = []
    for join in view.joins or []:
        if not isinstance(join, dict):
            continue
        join_table = _qualified_table(
            str(join["catalog"]),
            str(join["schema"]),
            str(join["table"]),
        )
        alias = join.get("alias")
        if alias:
            join_table.set(
                "alias", exp.TableAlias(this=exp.to_identifier(str(alias)))
            )
        on_sql = join.get("on_sql")
        view_joins.append(
            exp.Join(
                this=join_table,
                on=_embed_allowed(str(on_sql)) if on_sql else None,
            )
        )
    if view_joins:
        inner.set("joins", view_joins)

    if view.filters:
        inner.set("where", exp.Where(this=_embed_allowed(str(view.filters))))

    if inner_group:
        inner.set("group", exp.Group(expressions=inner_group))

    subquery = exp.Subquery(
        this=inner,
        alias=exp.TableAlias(this=exp.to_identifier("_cx")),
    )

    outer_exprs: list[exp.Expression] = []
    for dim_name in parsed.select_dimensions:
        outer_exprs.append(
            exp.column(dim_name, table="_cx", quoted=True)
        )
    for measure_name in parsed.select_measures:
        kind = str(measure_by_name[measure_name].get("kind") or "sum")
        col = exp.column(measure_name, table="_cx", quoted=True)
        agg = _source_outer_measure(kind, col, grouped=bool(parsed.group_dimensions))
        outer_exprs.append(
            exp.alias_(agg, exp.to_identifier(measure_name), copy=False)
        )

    outer = exp.Select(expressions=outer_exprs)
    outer.set("from_", exp.From(this=subquery))
    if parsed.where is not None:
        outer.set("where", exp.Where(this=parsed.where.copy()))
    if parsed.having is not None:
        outer.set("having", exp.Having(this=parsed.having.copy()))
    if parsed.group_dimensions:
        outer.set(
            "group",
            exp.Group(
                expressions=[
                    exp.to_identifier(name) for name in parsed.group_dimensions
                ]
            ),
        )
    return outer.sql(dialect="duckdb")


def _source_outer_measure(
    kind: str, col: exp.Expression, *, grouped: bool
) -> exp.Expression:
    if kind in ("sum", "count"):
        return exp.Sum(this=col.copy())
    if kind == "min":
        return exp.Min(this=col.copy())
    if kind == "max":
        return exp.Max(this=col.copy())
    if kind == "count_distinct":
        return exp.Max(this=col.copy()) if grouped else exp.Sum(this=col.copy())
    if kind == "avg":
        return exp.Avg(this=col.copy()) if grouped else col.copy()
    return col.copy()


def _build_materialization_sql(view: OntologyMetricView, parsed: _ParsedQuery) -> str:
    measure_by_name = {m["name"]: m for m in view.measures or []}
    mat_table = _qualified_table(
        view.catalog_name,
        view.schema_name,
        f"{view.name}__mat",
    )

    outer_exprs: list[exp.Expression] = []
    for dim_name in parsed.select_dimensions:
        outer_exprs.append(exp.column(dim_name, quoted=True))
    for measure_name in parsed.select_measures:
        kind = str(measure_by_name[measure_name].get("kind") or "sum")
        rolled = _mat_measure_expr(kind, measure_name)
        outer_exprs.append(
            exp.alias_(rolled, exp.to_identifier(measure_name), copy=False)
        )

    outer = exp.Select(expressions=outer_exprs)
    outer.set("from_", exp.From(this=mat_table))
    if parsed.where is not None:
        outer.set("where", exp.Where(this=parsed.where.copy()))
    if parsed.having is not None:
        outer.set("having", exp.Having(this=parsed.having.copy()))
    if parsed.group_dimensions:
        outer.set(
            "group",
            exp.Group(
                expressions=[
                    exp.to_identifier(name) for name in parsed.group_dimensions
                ]
            ),
        )
    return outer.sql(dialect="duckdb")


def _mat_measure_expr(kind: str, measure_name: str) -> exp.Expression:
    if kind in ("sum", "count"):
        return exp.Sum(this=exp.column(measure_name, quoted=True))
    if kind == "min":
        return exp.Min(this=exp.column(measure_name, quoted=True))
    if kind == "max":
        return exp.Max(this=exp.column(measure_name, quoted=True))
    if kind == "avg":
        sum_col = exp.Sum(
            this=exp.column(f"{measure_name}_sum", quoted=True)
        )
        count_col = exp.Nullif(
            this=exp.Sum(this=exp.column(f"{measure_name}_count", quoted=True)),
            expression=exp.Literal.number(0),
        )
        return exp.Div(this=sum_col, expression=count_col)
    return exp.Sum(this=exp.column(measure_name, quoted=True))