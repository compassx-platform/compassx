from __future__ import annotations

import logging

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query, Form, UploadFile, File, BackgroundTasks, Request, Header
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session


from app.catalog.schemas import (
    CatalogCreate,
    CatalogRead,
    CatalogSummary,
    CatalogTableRead,
    LineageEdgeCreate,
    LineageGraphRead,
    RemoteDatabaseRead,
    RemoteSchemaRead,
    RemoteTableRead,
    SampleDataRead,
    SchemaCreate,
    SchemaRead,
    TableCreate,
    VolumeCreate,
    VolumeRead,
    VolumeResolveRequest,
    VolumeResolveResponse,
    NotebookCreate,
    NotebookRead,
    NotebookUpdate,
    NotebookMove,
    DashboardCreate,
    DashboardRead,
    DashboardUpdate,
    DashboardMove,
    QueryCreate,
    QueryRead,
    QueryUpdate,
    QueryMove,
    QueryVersionRead,
    QueryCreateVersion,
    NotebookTableCreateRequest,
    NotebookTableWriteRequest,
    NotebookTableColumnDef,
    TableOptimizeRequest,
)
from app.catalog.service import (
    _to_table_read,
    browse_connection_databases,
    browse_connection_schemas,
    browse_connection_tables,
    create_catalog,
    create_schema,
    create_table,
    create_table_from_file,
    create_volume,
    delete_catalog,
    delete_schema,
    delete_table,
    ensure_default_catalog,
    get_lineage,
    get_sample_data,
    get_table,
    list_catalogs,
    list_tables,
    refresh_columns,
    register_lineage,
    list_notebooks,
    get_notebook,
    create_notebook,
    update_notebook,
    move_notebook,
    delete_notebook,
    list_dashboards,
    get_dashboard,
    create_dashboard,
    update_dashboard,
    move_dashboard,
    delete_dashboard,
    list_queries,
    get_query,
    create_query,
    update_query,
    move_query,
    delete_query,
    create_query_version,
    list_query_versions,
    get_query_version,
    restore_query_version,
)
from app.database import get_account_db as get_db
from app.database import get_system_db
from app.dependencies import get_current_user
from app.governance.dependencies import Guard, get_guard
from app.governance.privileges import Privilege
from app.governance.resolver import Principal as GovernancePrincipal
from app.governance.resolver import load_permission_set
from app.governance.securable import Securable
from app.workspace.auth import validate_bearer_token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/catalog", tags=["Catalog"])


def _volume_securable(db: Session, volume_id: str) -> Securable:
    """Address a volume by its catalog path, given only its surrogate id.

    The file endpoints below take a volume id, but grants are made against
    ``catalog.schema.volume``. Resolving here — and raising 404 for an unknown
    id — keeps the id from becoming a way to bypass the catalog path.
    """
    from app.catalog.models import UnifiedCatalog, UnifiedCatalogSchema, UnifiedCatalogVolume

    row = (
        db.query(UnifiedCatalogVolume.name, UnifiedCatalogSchema.name, UnifiedCatalog.name)
        .join(UnifiedCatalogSchema, UnifiedCatalogVolume.schema_id == UnifiedCatalogSchema.id)
        .join(UnifiedCatalog, UnifiedCatalogSchema.catalog_id == UnifiedCatalog.id)
        .filter(UnifiedCatalogVolume.id == volume_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="volume not found")
    volume_name, schema_name, catalog_name = row
    return Securable.volume(catalog_name, schema_name, volume_name)


#: How far past ``limit`` the search index is read before filtering. Deep
#: enough that a user with narrow access still gets a full page, shallow
#: enough that the per-row permission check stays cheap.
_SEARCH_OVERFETCH = 10

#: ``vector_db.assets.object_type`` uses its own vocabulary, which is not the
#: governance securable vocabulary. Anything unmapped — a foreign table, a
#: type added later — is deliberately absent, and ``_search_row_securable``
#: falls back to the containing schema for those.
_SEARCH_TYPE_TO_SECURABLE = {
    "table": Securable.table,
    "volume": Securable.volume,
    "notebook": Securable.notebook,
    "dashboard": Securable.dashboard,
    "query": Securable.query,
    "model": Securable.model,
    "secret": Securable.secret,
}


def _search_row_securable(row) -> Securable:
    """The securable a search hit should be authorised against.

    A row whose ``object_type`` has no securable of its own is checked
    against its schema instead. That is the conservative reading: the caller
    must at least be able to browse the schema the thing sits in, so an
    unrecognised type cannot leak by falling through the mapping.
    """
    catalog, _, rest = row.full_name.partition(".")
    schema, _, asset = rest.partition(".")
    factory = _SEARCH_TYPE_TO_SECURABLE.get(row.object_type)
    if factory is None or not asset:
        return Securable.schema_(catalog, schema)
    return factory(catalog, schema, asset)


def _kernel_principal(
    principal,
    db: Session,
    workspace_id: str,
    workspace_role: str | None = None,
) -> GovernancePrincipal:
    """Governance identity for a notebook kernel calling back into the API.

    Kernel-facing endpoints authenticate their own bearer token rather than
    going through ``get_principal``, so the principal has to be rebuilt here.
    Group membership is expanded the same way, because a kernel acting for a
    user whose access comes via a group must see that access — otherwise the
    same notebook behaves differently when run from the UI.
    """
    from app.user_manager.models.account_models import UmGroupMember

    user_id = str(getattr(principal, "id", None) or principal.get("sub"))
    try:
        group_ids = tuple(
            str(row[0])
            for row in db.query(UmGroupMember.group_id)
            .filter(UmGroupMember.user_id == user_id)
            .all()
        )
    except Exception:  # pragma: no cover - identity store unavailable
        db.rollback()
        logger.exception("Group expansion failed for kernel principal %s", user_id)
        group_ids = ()

    roles = {workspace_id: workspace_role} if workspace_role else {}
    return GovernancePrincipal(
        id=user_id,
        type="user",
        is_account_admin=bool(getattr(principal, "is_account_admin", False)),
        group_ids=group_ids,
        workspace_roles=roles,
    )


@router.get("/catalogs", response_model=list[CatalogSummary])
def read_catalogs(
    request: Request,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    ensure_default_catalog(db)
    workspace_id = None
    workspace = getattr(request.state, "workspace", None)
    if workspace:
        workspace_id = workspace.workspace_id
    catalogs = list_catalogs(db, workspace_id=workspace_id)

    # Filter, never refuse: a user entitled to two of twenty catalogs sees
    # two. Schemas are filtered within each surviving catalog for the same
    # reason — the schema list is itself a disclosure of what exists.
    visible = guard.filter(
        Privilege.BROWSE, catalogs, lambda c: Securable.catalog_(c.name)
    )
    for catalog in visible:
        catalog.schemas = guard.filter(
            Privilege.BROWSE,
            catalog.schemas,
            lambda s, c=catalog: Securable.schema_(c.name, s.name),
        )
        catalog.schema_count = len(catalog.schemas)
    return visible

@router.post("/catalogs", response_model=CatalogRead, status_code=201)
def add_catalog(
    request: Request,
    body: CatalogCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    # A catalog is the top of the hierarchy, so there is no parent to hold
    # CREATE on. It sits with the workspace admin instead.
    guard.require_workspace_admin("Creating a catalog")
    try:
        catalog = create_catalog(db, body, user)
        guard.claim_ownership(Securable.catalog_(catalog.name))

        # If there is an active workspace, automatically bind this catalog to it
        workspace = getattr(request.state, "workspace", None)
        if workspace:
            from app.catalog.models import CatalogWorkspaceBinding
            from app.catalog.schemas import CatalogPrivilege
            binding = CatalogWorkspaceBinding(
                catalog_id=catalog.id,
                workspace_id=workspace.workspace_id,
                privilege=CatalogPrivilege.READ_WRITE.value,
                is_default=False,
                bound_by=user.get("email") or user.get("id") or "system",
            )
            db.add(binding)
            db.commit()
            
        return catalog
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

@router.delete("/catalogs/{catalog_name}", status_code=204)
def remove_catalog(
    catalog_name: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.MANAGE, Securable.catalog_(catalog_name))
    try:
        delete_catalog(db, catalog_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


class CatalogStorageUpdate(BaseModel):
    storage_backend_id: str | None = None
    base_path: str | None = None


@router.put("/catalogs/{catalog_name}/storage", response_model=CatalogRead)
def update_catalog_storage(
    catalog_name: str,
    body: CatalogStorageUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Set or clear the default storage backend for a catalog.
    All schemas / tables / volumes / notebooks under this catalog inherit
    this backend unless they have an explicit schema-level override.
    """
    guard.require(Privilege.MANAGE, Securable.catalog_(catalog_name))
    from app.catalog.models import UnifiedCatalog
    catalog = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == catalog_name).first()
    if not catalog:
        raise HTTPException(status_code=404, detail=f"Catalog '{catalog_name}' not found")
    catalog.storage_backend_id = body.storage_backend_id
    catalog.base_path = body.base_path
    db.commit()
    db.refresh(catalog)
    return catalog


class CatalogBindWorkspacesRequest(BaseModel):
    all_workspaces: bool
    workspace_ids: list[str] = []


@router.get("/catalogs/{catalog_name}/workspace-bindings")
def get_workspace_bindings(
    catalog_name: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    # Which workspaces a catalog is exposed to is administrative information.
    guard.require(Privilege.MANAGE, Securable.catalog_(catalog_name))
    try:
        from app.catalog.binding_service import CatalogBindingService
        service = CatalogBindingService(db)
        return service.get_bindings(catalog_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/catalogs/{catalog_name}/workspace-bindings", status_code=200)
def update_workspace_bindings(
    catalog_name: str,
    body: CatalogBindWorkspacesRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.MANAGE, Securable.catalog_(catalog_name))
    try:
        from app.catalog.binding_service import CatalogBindingService
        service = CatalogBindingService(db)
        bound_by = user.get("email") or user.get("id") or "admin"
        service.update_bindings(catalog_name, body.all_workspaces, body.workspace_ids, bound_by=bound_by)
        return {"status": "ok"}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/catalogs/{catalog_name}/sync", status_code=202)
def sync_catalog(
    catalog_name: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Sync a postgres catalog: walk information_schema, persist schemas/tables/columns,
    and enqueue embeddings. Runs in background; returns immediately."""
    # A sync rewrites every schema and table under the catalog.
    guard.require(Privilege.MANAGE, Securable.catalog_(catalog_name))
    from app.catalog.models import UnifiedCatalog
    catalog = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == catalog_name).first()
    if not catalog:
        raise HTTPException(status_code=404, detail=f"Catalog '{catalog_name}' not found")
    if catalog.catalog_type != "postgres":
        raise HTTPException(status_code=400, detail="Sync is only supported for postgres catalogs")

    user_id = str(user.get("email") or user.get("sub") or user.get("id") or "system")

    def _run_sync() -> None:
        from app.database import AccountSessionLocal
        from app.catalog.service import sync_postgres_catalog
        sync_db = AccountSessionLocal()
        try:
            sync_postgres_catalog(sync_db, catalog_name, triggered_by=user_id)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).error("Postgres catalog sync failed for '%s': %s", catalog_name, exc, exc_info=True)
        finally:
            sync_db.close()

    background_tasks.add_task(_run_sync)
    return {"status": "queued", "catalog_name": catalog_name}


@router.delete("/catalogs/{catalog_name}/schemas/{schema_name}", status_code=204)
def remove_schema(
    catalog_name: str,
    schema_name: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Delete a schema from the catalog. Blocked if the schema contains notebooks."""
    guard.require(Privilege.MANAGE, Securable.schema_(catalog_name, schema_name))
    try:
        delete_schema(db, catalog_name, schema_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/catalogs/{catalog_name}/schemas", response_model=SchemaRead, status_code=201)
def add_schema(
    catalog_name: str,
    body: SchemaCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.CREATE, Securable.catalog_(catalog_name))
    try:
        schema = create_schema(db, catalog_name, body, user)
        guard.claim_ownership(Securable.schema_(catalog_name, schema.name))
        return schema
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/tables", response_model=CatalogTableRead, status_code=201)
def add_table(
    catalog_name: str,
    schema_name: str,
    body: TableCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))
    try:
        table = create_table(db, catalog_name, schema_name, body, user)
        guard.claim_ownership(Securable.table(catalog_name, schema_name, table.name))
        return _to_table_read(table)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/tables-from-file", response_model=CatalogTableRead, status_code=201)
async def add_table_from_file(
    catalog_name: str,
    schema_name: str,
    table_name: str = Form(...),
    description: str | None = Form(default=None),
    columns_json: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))
    import json
    try:
        columns = json.loads(columns_json)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid columns JSON: {exc}")
    try:
        file_bytes = await file.read()
        table = await create_table_from_file(
            db=db,
            catalog_name=catalog_name,
            schema_name=schema_name,
            table_name=table_name,
            description=description,
            columns=columns,
            file_name=file.filename or "data.csv",
            file_bytes=file_bytes,
            user=user,
        )
        guard.claim_ownership(Securable.table(catalog_name, schema_name, table.name))
        return _to_table_read(table)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/iceberg/repair-version-hints", status_code=200)
async def repair_iceberg_version_hints(
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """
    Backfill version-hint.text for all Iceberg tables missing it.
    DuckDB requires this file to locate the current metadata version.
    Safe to run multiple times (idempotent).
    """
    # Sweeps every Iceberg table in the workspace and reports their names, so
    # it cannot be expressed as a privilege on any one of them.
    guard.require_workspace_admin("Repairing Iceberg version hints")
    from app.catalog.models import CatalogTableType, UnifiedCatalogSchema, UnifiedCatalogTable
    from app.catalog.storage_context import resolve_catalog_storage_by_schema_id

    tables = (
        db.query(UnifiedCatalogTable)
        .join(UnifiedCatalogSchema, UnifiedCatalogTable.schema_id == UnifiedCatalogSchema.id)
        .filter(UnifiedCatalogTable.table_type == CatalogTableType.ICEBERG)
        .all()
    )

    repaired, already_ok, errors = [], [], []

    for table in tables:
        ctx = resolve_catalog_storage_by_schema_id(db, table.schema_id)
        if not ctx:
            already_ok.append(table.name)
            continue

        table_dir_rel = ""
        if table.storage_location:
            # storage_location is absolute; strip backend_base to get relative
            loc = table.storage_location.strip("/")
            pfx = ctx.backend_base.strip("/")
            table_dir_rel = loc[len(pfx) + 1:] if loc.startswith(pfx) else loc
        elif table.metadata_location:
            loc = table.metadata_location.strip("/")
            if "/metadata/" in loc:
                loc = loc.split("/metadata/")[0]
            pfx = ctx.backend_base.strip("/")
            table_dir_rel = loc[len(pfx) + 1:] if loc.startswith(pfx) else loc

        if not table_dir_rel:
            already_ok.append(table.name)
            continue

        hint_path = f"{table_dir_rel.rstrip('/')}/metadata/version-hint.text"
        try:
            if not await ctx.backend.exists(hint_path):
                await ctx.backend.write_bytes(path=hint_path, data=b"1", content_type="text/plain")
                repaired.append(table.name)
            else:
                already_ok.append(table.name)
        except Exception as exc:
            errors.append({"table": table.name, "error": str(exc)})

    return {"repaired": repaired, "already_ok": already_ok, "errors": errors}


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/volumes", response_model=VolumeRead, status_code=201)
async def add_volume(
    catalog_name: str,
    schema_name: str,
    body: VolumeCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))
    try:
        volume = await create_volume(db, catalog_name, schema_name, body, user)
        guard.claim_ownership(Securable.volume(catalog_name, schema_name, volume.name))
        return volume
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/tables", response_model=list[CatalogTableRead])
def read_tables(
    catalog: str | None = Query(default=None),
    schema_name: str | None = Query(default=None),
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    tables = list_tables(db, catalog=catalog, schema_name=schema_name)
    return guard.filter(
        Privilege.BROWSE,
        tables,
        lambda t: Securable.table(t.catalog, t.schema_name, t.name),
    )


@router.get("/volumes", response_model=list[VolumeRead])
def read_volumes(
    catalog: str | None = Query(default=None),
    schema_name: str | None = Query(default=None),
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    from app.catalog.service import list_volumes
    volumes = list_volumes(db, catalog=catalog, schema_name=schema_name)
    return guard.filter(
        Privilege.BROWSE,
        volumes,
        lambda v: Securable.volume(v.schema.catalog.name, v.schema.name, v.name),
    )



@router.get("/tables/{catalog}/{schema_name}/{table_name}", response_model=CatalogTableRead)
def read_table(
    catalog: str,
    schema_name: str,
    table_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    # BROWSE, not SELECT: the schema and description are what a user needs in
    # order to know this table is worth requesting access to.
    guard.require(Privilege.BROWSE, Securable.table(catalog, schema_name, table_name))
    try:
        return get_table(db, f"{catalog}.{schema_name}.{table_name}")
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))



@router.get("/tables/{catalog}/{schema_name}/{table_name}/sample-data", response_model=SampleDataRead)
async def read_sample_data(
    catalog: str,
    schema_name: str,
    table_name: str,
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    # Rows, so SELECT — a preview of real data is not metadata.
    guard.require(Privilege.SELECT, Securable.table(catalog, schema_name, table_name))
    try:
        return await get_sample_data(db, f"{catalog}.{schema_name}.{table_name}", limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/tables/{catalog}/{schema_name}/{table_name}/refresh-columns", response_model=CatalogTableRead)
def refresh_table_columns(
    catalog: str,
    schema_name: str,
    table_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.MODIFY, Securable.table(catalog, schema_name, table_name))
    try:
        return refresh_columns(db, f"{catalog}.{schema_name}.{table_name}")
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/catalogs/{catalog_name}/schemas/{schema_name}/tables/{table_name}", status_code=204)
@router.delete("/tables/{catalog_name}/{schema_name}/{table_name}", status_code=204)
def remove_table(
    catalog_name: str,
    schema_name: str,
    table_name: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Soft-delete an Iceberg table from the catalog (metadata only, storage data is preserved)."""
    # MANAGE, not MODIFY: dropping the object is not the same as changing the
    # rows in it, and someone trusted to write data is not thereby trusted to
    # make the table disappear.
    guard.require(Privilege.MANAGE, Securable.table(catalog_name, schema_name, table_name))
    try:
        delete_table(db, catalog_name, schema_name, table_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/lineage", status_code=201)
def add_lineage(
    body: LineageEdgeCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    # Recording an edge writes to both ends and, by naming them together,
    # discloses each to anyone who can read the other. Require MODIFY on both.
    for fqn in (body.source_fqn, body.target_fqn):
        try:
            securable = Securable.parse("table", fqn)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        guard.require(Privilege.MODIFY, securable)
    try:
        register_lineage(db, body, user)
        return {"status": "ok"}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/lineage/{catalog}/{schema_name}/{table_name}", response_model=LineageGraphRead)
def read_lineage(
    catalog: str,
    schema_name: str,
    table_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.BROWSE, Securable.table(catalog, schema_name, table_name))
    try:
        graph = get_lineage(db, f"{catalog}.{schema_name}.{table_name}")
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    # A lineage graph names tables other than the one asked for. Without this
    # the graph becomes a way to enumerate table names across the catalog.
    # The far end is the source on an upstream edge and the target on a
    # downstream one; the near end is always the table just authorised above.
    graph.upstream = guard.filter(
        Privilege.BROWSE,
        graph.upstream,
        lambda e: Securable.parse("table", e.source_fqn),
    )
    graph.downstream = guard.filter(
        Privilege.BROWSE,
        graph.downstream,
        lambda e: Securable.parse("table", e.target_fqn),
    )
    return graph


@router.get("/connections/{connection_id}/browse/databases", response_model=list[RemoteDatabaseRead])
def read_remote_databases(
    connection_id: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    # Browsing through a connection reaches an external system with stored
    # credentials, so it is gated on the connection itself.
    guard.require(Privilege.USE_COMPUTE, Securable.connection(str(connection_id)))
    try:
        return browse_connection_databases(db, connection_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/connections/{connection_id}/browse/schemas", response_model=list[RemoteSchemaRead])
def read_remote_schemas(
    connection_id: str,
    database: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.USE_COMPUTE, Securable.connection(str(connection_id)))
    try:
        return browse_connection_schemas(db, connection_id, database)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/connections/{connection_id}/browse/tables", response_model=list[RemoteTableRead])
def read_remote_tables(
    connection_id: str,
    database: str,
    schema_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.USE_COMPUTE, Securable.connection(str(connection_id)))
    try:
        return browse_connection_tables(db, connection_id, database, schema_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---------------------------------------------------------------------------
# Iceberg — schema creation with blob storage
# ---------------------------------------------------------------------------

@router.post("/iceberg/schemas", status_code=201)
async def create_iceberg_schema_endpoint(
    catalog: str,
    schema_name: str,
    storage_backend: str,
    description: str | None = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """
    Create an Iceberg schema bound to a storage backend.
    Writes a .schema marker file to blob storage and sets base_path on the schema row.
    """
    guard.require(Privilege.CREATE, Securable.catalog_(catalog))
    from app.catalog.models import UnifiedCatalog
    existing = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == catalog).first()
    if existing and existing.catalog_type == "managed_postgres":
        raise HTTPException(status_code=400, detail="Iceberg schemas cannot be created in a managed Postgres catalog.")
    from app.catalog.service import create_iceberg_schema
    try:
        result = await create_iceberg_schema(
            db=db,
            catalog_name=catalog,
            schema_name=schema_name,
            storage_backend_name=storage_backend,
            user=user,
            description=description,
        )
        guard.claim_ownership(Securable.schema_(catalog, schema_name))
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class IcebergTableCreate(BaseModel):
    catalog: str
    schema_name: str
    table_name: str
    columns: list[dict]
    description: str | None = None
    properties: dict = {}


@router.post("/iceberg/tables", response_model=CatalogTableRead, status_code=201)
async def create_iceberg_table_endpoint(
    payload: IcebergTableCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """
    Create an Iceberg table — writes v1.metadata.json + data/.keep to blob storage,
    then registers the table in the catalog with metadata_location.
    """
    guard.require(
        Privilege.CREATE, Securable.schema_(payload.catalog, payload.schema_name)
    )
    from app.catalog.models import UnifiedCatalog
    catalog = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == payload.catalog).first()
    if catalog and catalog.catalog_type == "managed_postgres":
        raise HTTPException(status_code=400, detail="Iceberg tables cannot be created in a managed Postgres catalog.")
    from app.catalog.service import create_iceberg_table
    try:
        table = await create_iceberg_table(
            db=db,
            catalog_name=payload.catalog,
            schema_name=payload.schema_name,
            table_name=payload.table_name,
            columns=payload.columns,
            user=user,
            description=payload.description,
            properties=payload.properties,
        )
        guard.claim_ownership(
            Securable.table(payload.catalog, payload.schema_name, payload.table_name)
        )
        return table
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------------------------------------------------------------------------
# Volume file operations
# ---------------------------------------------------------------------------

from fastapi import UploadFile, File, Body
from fastapi.responses import Response
from app.storage.models import FileInfo


def _get_volume_manager(db: Session, volume_id: str):
    """Resolve the correct storage backend for a volume and return a VolumeManager."""
    from app.catalog.volume_manager import open_volume_manager

    return open_volume_manager(db, volume_id)


def _volume_file_uploaded_by(user: dict) -> str:
    """Identity stored on volume files. Prefer principal id; empty email must not win."""
    principal = str(user.get("id") or user.get("sub") or "").strip()
    if principal:
        return principal
    email = str(user.get("email") or "").strip()
    return email or "unknown"



@router.post("/volumes/{volume_id}/files", response_model=FileInfo, status_code=201)
async def upload_volume_file(
    volume_id: str,
    file: UploadFile = File(...),
    sub_path: str = "",
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Upload a file to a volume on blob storage and index it in Postgres."""
    guard.require(Privilege.MODIFY, _volume_securable(db, volume_id))
    try:
        manager = _get_volume_manager(db, volume_id)
        data = await file.read()
        actor = _volume_file_uploaded_by(user)
        return await manager.upload_file(
            db=db, volume_id=volume_id, file_name=file.filename,
            data=data, sub_path=sub_path, uploaded_by=actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/volumes/{volume_id}/directories", response_model=FileInfo, status_code=201)
async def create_volume_directory(
    volume_id: str,
    dir_name: str = Body(..., embed=True),
    sub_path: str = "",
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Create a directory in a volume on blob storage and index it in Postgres."""
    guard.require(Privilege.MODIFY, _volume_securable(db, volume_id))
    try:
        manager = _get_volume_manager(db, volume_id)
        actor = _volume_file_uploaded_by(user)
        return await manager.create_directory(
            db=db, volume_id=volume_id, dir_name=dir_name, sub_path=sub_path, uploaded_by=actor
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/volumes/{volume_id}/files", response_model=list[FileInfo])
async def list_volume_files(
    volume_id: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """List all files in a volume from blob storage."""
    # SELECT, not BROWSE: file names in a volume are content, not catalog
    # metadata, and often carry more than the volume's own description does.
    guard.require(Privilege.SELECT, _volume_securable(db, volume_id))
    try:
        manager = _get_volume_manager(db, volume_id)
        return await manager.list_files(db, volume_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


class RecordFileRequest(BaseModel):
    catalog: str
    schema_name: str
    volume_name: str
    file_path: str


@router.post("/volumes/record-file", status_code=201)
async def record_volume_file(
    req_context: Request,
    body: RecordFileRequest,
    authorization: str = Header(None),
    db: Session = Depends(get_db),
    system_db: Session = Depends(get_system_db),
):
    """Index a file written from a notebook client in Postgres."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid Authorization header",
        )

    try:
        token = authorization[7:]
        principal = validate_bearer_token(token)
        user_id = principal.id if hasattr(principal, "id") else principal.get("sub")
    except Exception as exc:
        logger.warning("Volume record-file: token validation failed: %s", exc)
        raise HTTPException(status_code=401, detail=f"Invalid token: {str(exc)}")

    # Writing the index row is what makes a file visible in the volume
    # listing, so it takes the same privilege as writing the file would.
    ctx = getattr(req_context.state, "workspace", None)
    if ctx is None:
        raise HTTPException(
            status_code=403, detail="No workspace context for this request."
        )
    kernel = _kernel_principal(
        principal, db, str(ctx.workspace_id), ctx.principal_role
    )
    Guard(
        load_permission_set(system_db, kernel, str(ctx.workspace_id)),
        system_db,
        kernel,
        str(ctx.workspace_id),
    ).require(
        Privilege.MODIFY,
        Securable.volume(body.catalog, body.schema_name, body.volume_name),
    )

    try:
        from app.catalog.models import UnifiedCatalogVolume, UnifiedCatalogSchema, UnifiedCatalog
        from app.catalog.db_models import UnifiedCatalogVolumeFile
        from app.catalog.storage_context import resolve_catalog_storage
        from datetime import datetime, timezone

        # Find schema and catalog
        schema = db.query(UnifiedCatalogSchema).join(
            UnifiedCatalog,
            UnifiedCatalogSchema.catalog_id == UnifiedCatalog.id,
        ).filter(
            UnifiedCatalog.name == body.catalog,
            UnifiedCatalogSchema.name == body.schema_name,
        ).first()

        if not schema:
            raise HTTPException(status_code=404, detail=f"Schema '{body.catalog}.{body.schema_name}' not found")

        # Find volume
        volume = db.query(UnifiedCatalogVolume).filter(
            UnifiedCatalogVolume.schema_id == schema.id,
            UnifiedCatalogVolume.name == body.volume_name,
        ).first()

        if not volume:
            raise HTTPException(status_code=404, detail=f"Volume '{body.catalog}.{body.schema_name}.{body.volume_name}' not found")

        # Resolve storage backend
        storage_ctx = resolve_catalog_storage(db, body.catalog, body.schema_name)
        if not storage_ctx:
            raise HTTPException(status_code=500, detail="Storage backend not configured for volume")

        backend = storage_ctx.backend

        # Compute file prefix in backend
        container_name = backend.container
        backend_base = (storage_ctx.backend_base or "").strip("/")
        
        volume_loc = (volume.storage_location or "").strip("/")
        if volume_loc:
            if volume_loc.startswith(container_name + "/"):
                volume_prefix = volume_loc
            else:
                volume_prefix = f"{container_name}/{volume_loc}"
        else:
            if backend_base:
                volume_prefix = f"{container_name}/{backend_base}/{schema.catalog.name}/{schema.name}/volumes/{volume.name}"
            else:
                volume_prefix = f"{container_name}/{schema.catalog.name}/{schema.name}/volumes/{volume.name}"
            
        abs_path = f"{volume_prefix.rstrip('/')}/{body.file_path.lstrip('/')}"

        # Strip container and backend base_path to get relative path for backend methods
        path_in_container = abs_path.removeprefix(container_name).lstrip("/")
        backend_base_dir = (storage_ctx.backend_base or "").rstrip("/") + "/"
        backend_rel = path_in_container.removeprefix(backend_base_dir)

        # Get file metadata
        raw_files = await backend.list_files(backend_rel)
        size_bytes = 0
        import mimetypes
        content_type = mimetypes.guess_type(body.file_path)[0] or "application/octet-stream"
        
        if raw_files:
            match = next((f for f in raw_files if f.file_path == backend_rel), raw_files[0])
            size_bytes = match.size_bytes
            content_type = match.content_type or content_type

        # Update or create DB record
        file_relative = body.file_path.lstrip("/")
        file_name = file_relative.split("/")[-1]
        
        existing = (
            db.query(UnifiedCatalogVolumeFile)
            .filter(
                UnifiedCatalogVolumeFile.volume_id == volume.id,
                UnifiedCatalogVolumeFile.file_path == file_relative,
            )
            .first()
        )

        if existing:
            existing.size_bytes = size_bytes
            existing.content_type = content_type
            existing.uploaded_by = str(user_id)
            existing.uploaded_at = datetime.now(timezone.utc)
        else:
            entry = UnifiedCatalogVolumeFile(
                volume_id=volume.id,
                file_path=file_relative,
                file_name=file_name,
                size_bytes=size_bytes,
                content_type=content_type,
                uploaded_by=str(user_id),
            )
            db.add(entry)
        db.commit()
        
        logger.info(
            "Volume record-file: recorded %s in volume %s (%d bytes)",
            file_relative, volume.id, size_bytes
        )
        return {"status": "success", "file_path": file_relative, "size_bytes": size_bytes}

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Volume record-file unexpected error")
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/volumes/{volume_id}/files/rename", response_model=FileInfo)
async def rename_volume_file(
    volume_id: str,
    old_path: str = Body(..., embed=True),
    new_name: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Rename a file or directory in a volume."""
    guard.require(Privilege.MODIFY, _volume_securable(db, volume_id))
    try:
        manager = _get_volume_manager(db, volume_id)
        return await manager.rename_file(db, volume_id, old_path, new_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/volumes/{volume_id}/files/download")
async def download_volume_file(
    volume_id: str,
    file_path: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Download a file from a volume."""
    guard.require(Privilege.SELECT, _volume_securable(db, volume_id))
    try:
        manager = _get_volume_manager(db, volume_id)
        data, content_type = await manager.download_file(db, volume_id, file_path)
        return Response(content=data, media_type=content_type)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/volumes/{volume_id}/files/url")
async def get_volume_file_url(
    volume_id: str,
    file_path: str,
    expiry_seconds: int = 3600,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Get a presigned/SAS URL for temporary direct access to a volume file."""
    # The URL bypasses this API entirely for its lifetime, so the check has to
    # happen here — there is no second chance once it is minted.
    guard.require(Privilege.SELECT, _volume_securable(db, volume_id))
    try:
        manager = _get_volume_manager(db, volume_id)
        url = await manager.get_download_url(db, volume_id, file_path, expiry_seconds)
        return {"url": url, "expires_in_seconds": expiry_seconds}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/volumes/{volume_id}/files", status_code=204)
async def delete_volume_file(
    volume_id: str, file_path: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Delete a file from a volume on blob storage and remove its index entry."""
    guard.require(Privilege.MODIFY, _volume_securable(db, volume_id))
    try:
        manager = _get_volume_manager(db, volume_id)
        await manager.delete_file(db, volume_id, file_path)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ── Notebooks ─────────────────────────────────────────────────────────────────

@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/notebooks", response_model=list[NotebookRead])
def get_notebooks(
    catalog_name: str,
    schema_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """List notebooks registered under a schema."""
    try:
        notebooks = list_notebooks(db, catalog_name, schema_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return guard.filter(
        Privilege.BROWSE,
        notebooks,
        lambda n: Securable.notebook(catalog_name, schema_name, n.name),
    )


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/notebooks", response_model=NotebookRead, status_code=201)
async def add_notebook(
    catalog_name: str,
    schema_name: str,
    body: NotebookCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Register and create a new notebook in a schema."""
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))
    try:
        notebook = await create_notebook(db, catalog_name, schema_name, body, user)
        guard.claim_ownership(
            Securable.notebook(catalog_name, schema_name, notebook.name)
        )
        return notebook
    except ValueError as exc:
        if "already exists" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/notebooks/{notebook_name}", response_model=NotebookRead)
def read_notebook(
    catalog_name: str,
    schema_name: str,
    notebook_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Retrieve notebook metadata."""
    guard.require(
        Privilege.BROWSE, Securable.notebook(catalog_name, schema_name, notebook_name)
    )
    try:
        return get_notebook(db, catalog_name, schema_name, notebook_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/catalogs/{catalog_name}/schemas/{schema_name}/notebooks/{notebook_name}", response_model=NotebookRead)
def rename_notebook(
    catalog_name: str,
    schema_name: str,
    notebook_name: str,
    body: NotebookUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Update notebook metadata (rename, change comment or owner)."""
    guard.require(
        Privilege.EDIT, Securable.notebook(catalog_name, schema_name, notebook_name)
    )
    try:
        updated = update_notebook(db, catalog_name, schema_name, notebook_name, body, user)
        guard.relocate(
            Securable.notebook(catalog_name, schema_name, notebook_name),
            Securable.notebook(catalog_name, schema_name, updated.name),
        )
        return updated
    except ValueError as exc:
        if "already exists" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/notebooks/{notebook_name}/move", response_model=NotebookRead)
async def move_catalog_notebook(
    catalog_name: str,
    schema_name: str,
    notebook_name: str,
    body: NotebookMove,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Move a notebook to another catalog and/or schema (and optionally rename it)."""
    # A move is a delete from one schema and a create in another. Requiring
    # only EDIT would let someone relocate an object into a schema they have
    # no right to add to, and out of one whose grants were the only thing
    # protecting it.
    guard.require(
        Privilege.MANAGE, Securable.notebook(catalog_name, schema_name, notebook_name)
    )
    guard.require(
        Privilege.CREATE, Securable.schema_(body.target_catalog, body.target_schema)
    )
    try:
        moved = await move_notebook(db, catalog_name, schema_name, notebook_name, body, user)
        guard.relocate(
            Securable.notebook(catalog_name, schema_name, notebook_name),
            Securable.notebook(body.target_catalog, body.target_schema, moved.name),
        )
        return moved
    except ValueError as exc:
        if "already exists" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/catalogs/{catalog_name}/schemas/{schema_name}/notebooks/{notebook_name}", status_code=204)
async def remove_notebook(
    catalog_name: str,
    schema_name: str,
    notebook_name: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Delete a notebook registration and its physical file."""
    guard.require(
        Privilege.MANAGE, Securable.notebook(catalog_name, schema_name, notebook_name)
    )
    try:
        await delete_notebook(db, catalog_name, schema_name, notebook_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ── Dashboards ────────────────────────────────────────────────────────────────

@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/dashboards", response_model=list[DashboardRead])
def get_dashboards(
    catalog_name: str,
    schema_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """List dashboards registered under a schema."""
    try:
        dashboards = list_dashboards(db, catalog_name, schema_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return guard.filter(
        Privilege.BROWSE,
        dashboards,
        lambda d: Securable.dashboard(catalog_name, schema_name, d.name),
    )


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/dashboards", response_model=DashboardRead, status_code=201)
async def add_dashboard(
    catalog_name: str,
    schema_name: str,
    body: DashboardCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Register and create a new dashboard in a schema."""
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))
    try:
        dashboard = await create_dashboard(db, catalog_name, schema_name, body, user)
        guard.claim_ownership(
            Securable.dashboard(catalog_name, schema_name, dashboard.name)
        )
        return dashboard
    except ValueError as exc:
        if "already exists" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/dashboards/{dashboard_name}", response_model=DashboardRead)
def read_dashboard(
    catalog_name: str,
    schema_name: str,
    dashboard_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Retrieve dashboard metadata."""
    guard.require(
        Privilege.BROWSE, Securable.dashboard(catalog_name, schema_name, dashboard_name)
    )
    try:
        return get_dashboard(db, catalog_name, schema_name, dashboard_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/catalogs/{catalog_name}/schemas/{schema_name}/dashboards/{dashboard_name}", response_model=DashboardRead)
def rename_dashboard(
    catalog_name: str,
    schema_name: str,
    dashboard_name: str,
    body: DashboardUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Update dashboard metadata (rename, change comment or owner)."""
    guard.require(
        Privilege.EDIT, Securable.dashboard(catalog_name, schema_name, dashboard_name)
    )
    try:
        updated = update_dashboard(db, catalog_name, schema_name, dashboard_name, body, user)
        guard.relocate(
            Securable.dashboard(catalog_name, schema_name, dashboard_name),
            Securable.dashboard(catalog_name, schema_name, updated.name),
        )
        return updated
    except ValueError as exc:
        if "already exists" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/dashboards/{dashboard_name}/move", response_model=DashboardRead)
async def move_catalog_dashboard(
    catalog_name: str,
    schema_name: str,
    dashboard_name: str,
    body: DashboardMove,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Move a dashboard to another catalog and/or schema (and optionally rename it)."""
    guard.require(
        Privilege.MANAGE, Securable.dashboard(catalog_name, schema_name, dashboard_name)
    )
    guard.require(
        Privilege.CREATE, Securable.schema_(body.target_catalog, body.target_schema)
    )
    try:
        moved = await move_dashboard(db, catalog_name, schema_name, dashboard_name, body, user)
        guard.relocate(
            Securable.dashboard(catalog_name, schema_name, dashboard_name),
            Securable.dashboard(body.target_catalog, body.target_schema, moved.name),
        )
        return moved
    except ValueError as exc:
        if "already exists" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/catalogs/{catalog_name}/schemas/{schema_name}/dashboards/{dashboard_name}", status_code=204)
async def remove_dashboard(
    catalog_name: str,
    schema_name: str,
    dashboard_name: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Delete a dashboard registration and its system database entry."""
    guard.require(
        Privilege.MANAGE, Securable.dashboard(catalog_name, schema_name, dashboard_name)
    )
    try:
        await delete_dashboard(db, catalog_name, schema_name, dashboard_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ── Queries ───────────────────────────────────────────────────────────────────

@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/queries", response_model=list[QueryRead])
def get_queries(
    catalog_name: str,
    schema_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """List queries registered under a schema."""
    try:
        queries = list_queries(db, catalog_name, schema_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return guard.filter(
        Privilege.BROWSE,
        queries,
        lambda q: Securable.query(catalog_name, schema_name, q.name),
    )


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/queries", response_model=QueryRead, status_code=201)
async def add_query(
    catalog_name: str,
    schema_name: str,
    body: QueryCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Register and save a new query in a schema."""
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))
    try:
        query = await create_query(db, catalog_name, schema_name, body, user)
        guard.claim_ownership(Securable.query(catalog_name, schema_name, query.name))
        return query
    except ValueError as exc:
        if "already exists" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/queries/{query_name}", response_model=QueryRead)
def read_query(
    catalog_name: str,
    schema_name: str,
    query_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Retrieve query metadata and SQL content."""
    # SELECT rather than BROWSE: the response carries the SQL text, which
    # names tables and encodes business logic beyond what a listing shows.
    guard.require(
        Privilege.SELECT, Securable.query(catalog_name, schema_name, query_name)
    )
    try:
        return get_query(db, catalog_name, schema_name, query_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/catalogs/{catalog_name}/schemas/{schema_name}/queries/{query_name}", response_model=QueryRead)
def edit_query(
    catalog_name: str,
    schema_name: str,
    query_name: str,
    body: QueryUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Update query metadata or SQL text."""
    guard.require(
        Privilege.EDIT, Securable.query(catalog_name, schema_name, query_name)
    )
    try:
        updated = update_query(db, catalog_name, schema_name, query_name, body, user)
        guard.relocate(
            Securable.query(catalog_name, schema_name, query_name),
            Securable.query(catalog_name, schema_name, updated.name),
        )
        return updated
    except ValueError as exc:
        if "already exists" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/queries/{query_name}/move", response_model=QueryRead)
async def move_catalog_query(
    catalog_name: str,
    schema_name: str,
    query_name: str,
    body: QueryMove,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Move a query to another catalog and/or schema."""
    guard.require(
        Privilege.MANAGE, Securable.query(catalog_name, schema_name, query_name)
    )
    guard.require(
        Privilege.CREATE, Securable.schema_(body.target_catalog, body.target_schema)
    )
    try:
        moved = await move_query(db, catalog_name, schema_name, query_name, body, user)
        guard.relocate(
            Securable.query(catalog_name, schema_name, query_name),
            Securable.query(body.target_catalog, body.target_schema, moved.name),
        )
        return moved
    except ValueError as exc:
        if "already exists" in str(exc):
            raise HTTPException(status_code=409, detail=str(exc))
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/catalogs/{catalog_name}/schemas/{schema_name}/queries/{query_name}", status_code=204)
async def remove_query(
    catalog_name: str,
    schema_name: str,
    query_name: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Delete a registered query from the catalog."""
    guard.require(
        Privilege.MANAGE, Securable.query(catalog_name, schema_name, query_name)
    )
    try:
        await delete_query(db, catalog_name, schema_name, query_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/queries/{query_name}/versions", response_model=list[QueryVersionRead])
def get_query_version_history(
    catalog_name: str,
    schema_name: str,
    query_name: str,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """List all immutable versions for a query."""
    # Version rows carry the SQL text of every earlier revision, so the
    # history discloses at least as much as reading the query does.
    guard.require(
        Privilege.SELECT, Securable.query(catalog_name, schema_name, query_name)
    )
    try:
        return list_query_versions(db, catalog_name, schema_name, query_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/queries/{query_name}/versions", response_model=QueryVersionRead, status_code=201)
def add_query_version(
    catalog_name: str,
    schema_name: str,
    query_name: str,
    body: QueryCreateVersion,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Create a new version for a query."""
    guard.require(
        Privilege.EDIT, Securable.query(catalog_name, schema_name, query_name)
    )
    try:
        return create_query_version(db, catalog_name, schema_name, query_name, body, user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/queries/{query_name}/versions/{version_num}", response_model=QueryVersionRead)
def read_query_version(
    catalog_name: str,
    schema_name: str,
    query_name: str,
    version_num: int,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Get a specific version of a query."""
    guard.require(
        Privilege.SELECT, Securable.query(catalog_name, schema_name, query_name)
    )
    try:
        return get_query_version(db, catalog_name, schema_name, query_name, version_num)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/queries/{query_name}/versions/{version_num}/restore", response_model=QueryRead)
def restore_version(
    catalog_name: str,
    schema_name: str,
    query_name: str,
    version_num: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Restore query SQL and description from an earlier version."""
    guard.require(
        Privilege.EDIT, Securable.query(catalog_name, schema_name, query_name)
    )
    try:
        return restore_query_version(db, catalog_name, schema_name, query_name, version_num, user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))



@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/notebooks/{notebook_name}/run")
async def run_catalog_notebook(
    catalog_name: str,
    schema_name: str,
    notebook_name: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Run/Execute a catalog notebook, executing its Python code cells and updating outputs."""
    # This runs arbitrary Python in the API process, so EXECUTE on the
    # notebook is the whole of the access control on that code path.
    guard.require(
        Privilege.EXECUTE, Securable.notebook(catalog_name, schema_name, notebook_name)
    )
    import json
    import io
    import sys
    import traceback
    from app.catalog.models import UnifiedCatalogSchema
    from app.catalog.service import _notebook_exists, _read_notebook_content, _write_notebook_content

    try:
        notebook = get_notebook(db, catalog_name, schema_name, notebook_name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    schema = db.query(UnifiedCatalogSchema).filter(UnifiedCatalogSchema.id == notebook.schema_id).first()
    if not schema:
        raise HTTPException(status_code=404, detail="Notebook schema not found.")

    if not await _notebook_exists(db, schema, notebook.blob_path):
        raise HTTPException(status_code=404, detail="Notebook file not found in storage.")

    try:
        nb = await _read_notebook_content(db, schema, notebook.blob_path)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to read notebook JSON: {exc}")

    cells = nb.get("cells", [])
    exec_globals = {}
    from contextlib import redirect_stdout, redirect_stderr
    from services.mlflow_notebook import bind_notebook_experiment

    bind_notebook_experiment(notebook.blob_path, str(notebook.id) if getattr(notebook, "id", None) else None)

    for cell in cells:
        if cell.get("cell_type") != "code":
            continue

        cell["outputs"] = []
        cell["execution_count"] = (cell.get("execution_count") or 0) + 1

        source = cell.get("source", "")
        if isinstance(source, list):
            source = "".join(source)

        if not source.strip():
            continue

        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()

        try:
            with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                compiled_code = compile(source, filename=f"<{notebook_name}-cell>", mode="exec")
                exec(compiled_code, exec_globals)

            stdout_val = stdout_buf.getvalue()
            stderr_val = stderr_buf.getvalue()

            if stdout_val:
                cell["outputs"].append({
                    "output_type": "stream",
                    "name": "stdout",
                    "text": stdout_val.splitlines(keepends=True)
                })
            if stderr_val:
                cell["outputs"].append({
                    "output_type": "stream",
                    "name": "stderr",
                    "text": stderr_val.splitlines(keepends=True)
                })
        except Exception as e:
            stdout_val = stdout_buf.getvalue()
            stderr_val = stderr_buf.getvalue()

            if stdout_val:
                cell["outputs"].append({
                    "output_type": "stream",
                    "name": "stdout",
                    "text": stdout_val.splitlines(keepends=True)
                })
            if stderr_val:
                cell["outputs"].append({
                    "output_type": "stream",
                    "name": "stderr",
                    "text": stderr_val.splitlines(keepends=True)
                })

            tb_lines = traceback.format_exception(*sys.exc_info())
            cell["outputs"].append({
                "output_type": "error",
                "ename": type(e).__name__,
                "evalue": str(e),
                "traceback": tb_lines
            })
            break

    try:
        await _write_notebook_content(db, schema, notebook.blob_path, nb)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to write updated notebook to storage: {exc}")

    return {
        "status": "success",
        "notebook": NotebookRead.model_validate(notebook),
        "cells": cells
    }


@router.post("/admin/import-notebooks", status_code=200)
def import_notebooks(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Scan the notebooks storage and register any untracked .ipynb files in the unified catalog under compassx.default."""
    # A sweep across the whole notebook bucket, creating a catalog and schema
    # if they are missing. There is no single securable to grant on, so it
    # sits with the workspace admin.
    guard.require_workspace_admin("Importing notebooks from storage")

    import re
    from services.storage.fs import get_fs
    from app.notebooks.routes.notebook_routes import _NOTEBOOKS_BUCKET, _NOTEBOOKS_PREFIX, _key_to_rel
    from app.catalog.models import UnifiedCatalog, UnifiedCatalogSchema, UnifiedCatalogNotebook

    catalog = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == "compassx").first()
    if not catalog:
        catalog = UnifiedCatalog(name="compassx", description="Default CompassX catalog", created_by="system")
        db.add(catalog)
        db.commit()
        db.refresh(catalog)

    schema = db.query(UnifiedCatalogSchema).filter(
        UnifiedCatalogSchema.catalog_id == catalog.id,
        UnifiedCatalogSchema.name == "default"
    ).first()
    if not schema:
        schema = UnifiedCatalogSchema(
            catalog_id=catalog.id,
            name="default",
            description="Default schema",
            created_by="system"
        )
        db.add(schema)
        db.commit()
        db.refresh(schema)

    fs = get_fs()
    prefix = _NOTEBOOKS_PREFIX + "/" if _NOTEBOOKS_PREFIX else ""
    try:
        keys = fs.list_objects(_NOTEBOOKS_BUCKET, prefix=prefix)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to scan storage: {e}")

    imported = []
    skipped = []

    for key in keys:
        if not key.endswith(".ipynb"):
            continue
        
        rel_path = _key_to_rel(key)
        
        existing = db.query(UnifiedCatalogNotebook).filter(
            UnifiedCatalogNotebook.blob_path == rel_path
        ).first()
        if existing:
            skipped.append(rel_path)
            continue
        
        base_name = rel_path.rsplit("/", 1)[-1].removesuffix(".ipynb")
        sanitized_name = re.sub(r"[^a-zA-Z0-9_]", "_", base_name)
        if not sanitized_name:
            sanitized_name = "untitled_notebook"
            
        name_candidate = sanitized_name
        counter = 1
        while db.query(UnifiedCatalogNotebook).filter(
            UnifiedCatalogNotebook.schema_id == schema.id,
            UnifiedCatalogNotebook.name == name_candidate
        ).first():
            name_candidate = f"{sanitized_name}_{counter}"
            counter += 1

        notebook = UnifiedCatalogNotebook(
            schema_id=schema.id,
            catalog_name="compassx",
            schema_name="default",
            name=name_candidate,
            blob_path=rel_path,
            owner="system",
            comment="Automatically imported during admin scan",
            created_by="system",
            updated_by="system"
        )
        db.add(notebook)
        imported.append({"name": name_candidate, "blob_path": rel_path})

    db.commit()
    return {"status": "success", "imported": imported, "skipped_count": len(skipped)}


# ── Semantic Search / Foreign Catalog Sync ────────────────────────────────────

class ForeignSyncRequest(BaseModel):
    foreign_catalog_name: str


@router.post("/connections/{connection_id}/sync-foreign", status_code=202)
def trigger_foreign_sync(
    connection_id: int,
    body: ForeignSyncRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Trigger an asynchronous sync of a foreign Postgres catalog into the
    semantic search index.

    The sync queries ``information_schema`` on the external database and
    upserts rows into ``vector_db.assets`` with ``is_foreign=True``.
    Each newly-synced table is enqueued for embedding.
    """
    # The sync connects out with the connection's stored credentials and
    # copies every table name it finds into the search index, where it
    # becomes visible to anyone who can search. That is the connection's
    # strongest capability, so it takes USE_COMPUTE rather than a read
    # privilege.
    guard.require(Privilege.USE_COMPUTE, Securable.connection(str(connection_id)))

    from app.database import AccountSessionLocal

    user_id = str(user.get("id") or user.get("sub") or "unknown")
    foreign_catalog_name = body.foreign_catalog_name

    def _run_sync() -> None:
        sync_db = AccountSessionLocal()
        try:
            from app.catalog.foreign_sync import sync_foreign_catalog
            sync_foreign_catalog(
                sync_db,
                connection_id=connection_id,
                foreign_catalog_name=foreign_catalog_name,
                triggered_by_user_id=user_id,
            )
        except Exception as exc:
            import logging
            logging.getLogger(__name__).error(
                "Foreign catalog sync background task failed: %s", exc, exc_info=True
            )
        finally:
            sync_db.close()

    background_tasks.add_task(_run_sync)
    return {
        "status": "queued",
        "connection_id": connection_id,
        "foreign_catalog_name": foreign_catalog_name,
    }


@router.get("/connections/{connection_id}/foreign-sync-log")
def get_foreign_sync_log(
    connection_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Return recent foreign catalog sync log entries for a connection."""
    guard.require(Privilege.BROWSE, Securable.connection(str(connection_id)))

    from app.catalog.search_models import CatalogSearchForeignSyncLog

    rows = (
        db.query(CatalogSearchForeignSyncLog)
        .filter(CatalogSearchForeignSyncLog.connection_id == connection_id)
        .order_by(CatalogSearchForeignSyncLog.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "foreign_catalog_name": r.foreign_catalog_name,
            "connection_id": r.connection_id,
            "triggered_by_user_id": r.triggered_by_user_id,
            "status": r.status,
            "tables_synced": r.tables_synced,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            "error_message": r.error_message,
        }
        for r in rows
    ]


@router.get("/search")
def search_catalog_assets(
    q: str = Query(..., description="Natural language search query"),
    object_type: str | None = Query(default=None, description="Filter by object type"),
    limit: int = Query(default=10, ge=1, le=25),
    guard: Guard = Depends(get_guard),
):
    """REST endpoint for catalog semantic search.

    Embeds *q* and returns the top *limit* catalog assets ranked by
    cosine similarity.  This is a thin HTTP wrapper around the same logic
    used by the ``search_assets`` agent tool.

    Results are filtered to what the caller may BROWSE. Search is the most
    direct route to enumerating a catalog — a handful of queries against an
    unfiltered index would name every table in the account — so the filter
    here is doing more work than on an ordinary list endpoint.
    """
    from app.catalog.embedding_service import get_embedding
    from app.database import account_engine
    from sqlalchemy import text as sa_text

    if object_type == "all":
        object_type = None

    query_vec = get_embedding(q)
    if query_vec is None:
        raise HTTPException(
            status_code=503,
            detail="Embedding service unavailable. Ensure an LLM connection is marked 'use_for_embedding' and configured.",
        )

    _SEARCH_SQL = """
        SELECT
            catalog_name || '.' || schema_name || '.' || object_name AS full_name,
            object_type,
            description,
            is_foreign,
            1 - (embedding <=> :query_vec ::vector) AS similarity_score
        FROM vector_db.assets
        WHERE embedding IS NOT NULL
          AND (:object_type_filter ::text IS NULL OR object_type = :object_type_filter)
        ORDER BY embedding <=> :query_vec ::vector
        LIMIT :limit
    """

    vec_literal = "[" + ",".join(str(v) for v in query_vec) + "]"
    try:
        with account_engine.connect() as conn:
            rows = conn.execute(
                sa_text(_SEARCH_SQL),
                {
                    "query_vec": vec_literal,
                    "object_type_filter": object_type,
                    # Over-fetch, because the rows the caller may not see are
                    # dropped below. Asking the index for exactly *limit* would
                    # return two results to a user entitled to two of the top
                    # ten, and the good match ranked eleventh would be lost.
                    "limit": limit * _SEARCH_OVERFETCH,
                },
            ).fetchall()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Search failed: {exc}")

    visible = guard.filter(Privilege.BROWSE, rows, _search_row_securable)[:limit]
    return {
        "query": q,
        "results": [
            {
                "full_name": row.full_name,
                "object_type": row.object_type,
                "description": row.description,
                "is_foreign": row.is_foreign,
                "similarity_score": round(float(row.similarity_score), 4),
            }
            for row in visible
        ],
        "count": len(visible),
    }


@router.post("/volumes/resolve", response_model=VolumeResolveResponse, status_code=200)
async def resolve_volume_credential(
    req_context: Request,
    body: VolumeResolveRequest,
    authorization: str = Header(None),
    db: Session = Depends(get_db),
    system_db: Session = Depends(get_system_db),
):
    """Resolve volume access credentials for notebook kernel.

    Validates:
    1. Session token (Bearer JWT from Authorization header)
    2. Volume exists and is visible to workspace
    3. Caller holds SELECT (read) or MODIFY (write) on the volume

    Returns scoped credentials (SAS, STS, or presigned URL) for the volume prefix.

    The credential this returns talks to blob storage directly for its whole
    lifetime, so nothing downstream can re-check the decision — the grant
    check below is the only one that ever happens for those fifteen minutes.
    """
    import logging
    from app.catalog.storage_context import resolve_catalog_storage
    from app.storage.factory import build_backend

    logger = logging.getLogger(__name__)

    # Extract and validate token
    if not authorization or not authorization.startswith("Bearer "):
        return JSONResponse(
            status_code=401,
            content={
                "error_code": "TOKEN_INVALID_OR_EXPIRED",
                "message": "Missing or invalid Authorization header",
            },
        )

    try:
        token = authorization[7:]  # Remove "Bearer " prefix
        principal = validate_bearer_token(token)
        user_id = principal.id if hasattr(principal, "id") else principal.get("sub")

        # The authorization scope is the workspace the gate already resolved.
        # A body or header must not switch the caller into another workspace.
        ctx = getattr(req_context.state, "workspace", None)
        if ctx is None:
            return JSONResponse(
                status_code=403,
                content={
                    "error_code": "PERMISSION_DENIED",
                    "message": "No workspace context for this request.",
                },
            )
        requested = body.workspace_id or req_context.headers.get("x-workspace-id")
        if requested and str(requested) not in (str(ctx.workspace_id), str(ctx.workspace_slug)):
            return JSONResponse(
                status_code=403,
                content={
                    "error_code": "PERMISSION_DENIED",
                    "message": "Workspace does not match the authenticated workspace.",
                },
            )
        workspace_id = str(ctx.workspace_id)
    except Exception as exc:
        logger.warning("Volume resolve: token validation failed: %s", exc)
        return JSONResponse(
            status_code=401,
            content={
                "error_code": "TOKEN_INVALID_OR_EXPIRED",
                "message": f"Invalid token: {str(exc)}",
            },
        )

    try:
        # Look up volume by (catalog, schema, volume)
        from app.catalog.models import UnifiedCatalogVolume, UnifiedCatalogSchema, UnifiedCatalog

        schema = db.query(UnifiedCatalogSchema).join(
            UnifiedCatalog,
            UnifiedCatalogSchema.catalog_id == UnifiedCatalog.id,
        ).filter(
            UnifiedCatalog.name == body.catalog,
            UnifiedCatalogSchema.name == body.schema_name,
        ).first()

        if not schema:
            return JSONResponse(
                status_code=404,
                content={
                    "error_code": "VOLUME_NOT_FOUND",
                    "message": f"Schema '{body.catalog}.{body.schema_name}' not found",
                },
            )

        volume = db.query(UnifiedCatalogVolume).filter(
            UnifiedCatalogVolume.schema_id == schema.id,
            UnifiedCatalogVolume.name == body.volume,
        ).first()

        if not volume:
            return JSONResponse(
                status_code=404,
                content={
                    "error_code": "VOLUME_NOT_FOUND",
                    "message": f"Volume '{body.catalog}.{body.schema_name}.{body.volume}' not found",
                },
            )

        # Validate mode
        if not hasattr(body, "mode") or body.mode is None:
            body_mode = "read"
        else:
            body_mode = body.mode

        if body_mode not in ("read", "write", "readwrite"):
            return JSONResponse(
                status_code=400,
                content={
                    "error_code": "INVALID_MODE",
                    "message": f"Invalid mode: {body_mode}. Must be 'read', 'write', or 'readwrite'.",
                },
            )

        # No workspace context means no basis for a decision. Previously the
        # whole privilege check sat behind ``if workspace_id:``, so a request
        # without one skipped it entirely and was minted a credential.
        if not workspace_id:
            return JSONResponse(
                status_code=403,
                content={
                    "error_code": "PERMISSION_DENIED",
                    "message": "No workspace context for this request.",
                },
            )

        securable = Securable.volume(body.catalog, body.schema_name, body.volume)
        needed = Privilege.SELECT if body_mode == "read" else Privilege.MODIFY
        kernel = _kernel_principal(principal, db, workspace_id, ctx.principal_role)
        guard = Guard(
            load_permission_set(system_db, kernel, workspace_id),
            system_db,
            kernel,
            workspace_id,
        )
        if not guard.can(needed, securable):
            return JSONResponse(
                status_code=403,
                content={
                    "error_code": "PERMISSION_DENIED",
                    "message": (
                        f"{needed.value} on "
                        f"{body.catalog}.{body.schema_name}.{body.volume} is required."
                    ),
                },
            )

        # Get storage backend for volume
        storage_ctx = resolve_catalog_storage(db, body.catalog, body.schema_name, workspace_id=workspace_id)
        if not storage_ctx:
            logger.error("Volume resolve: storage context not found for schema %s", schema.id)
            return JSONResponse(
                status_code=500,
                content={
                    "error_code": "CREDENTIAL_MINT_FAILED",
                    "message": "Storage backend not configured for schema",
                },
            )

        backend = storage_ctx.backend

        # Compute scoped prefix
        container_name = getattr(backend, "container", None) or getattr(backend, "bucket", "")
        backend_base = (storage_ctx.backend_base or "").strip("/")
        
        volume_loc = (volume.storage_location or "").strip("/")
        if volume_loc:
            if volume_loc.startswith(container_name + "/"):
                volume_prefix = volume_loc
            else:
                volume_prefix = f"{container_name}/{volume_loc}"
        else:
            if backend_base:
                volume_prefix = f"{container_name}/{backend_base}/{schema.catalog.name}/{schema.name}/volumes/{volume.name}"
            else:
                volume_prefix = f"{container_name}/{schema.catalog.name}/{schema.name}/volumes/{volume.name}"

        # Mint scoped credential
        try:
            credential_resp = await backend.mint_scoped_credential(
                prefix=volume_prefix,
                mode=body_mode,
                ttl_seconds=900,  # 15 minutes
            )
            # Add mode to response
            credential_resp["mode"] = body_mode
            logger.info(
                "Volume resolve: success for %s.%s.%s mode=%s user_id=%s",
                body.catalog, body.schema_name, body.volume, body_mode, user_id,
            )
            return credential_resp
        except Exception as exc:
            logger.error("Volume resolve: credential mint failed: %s", exc)
            return JSONResponse(
                status_code=500,
                content={
                    "error_code": "CREDENTIAL_MINT_FAILED",
                    "message": f"Failed to mint credentials: {str(exc)}",
                },
            )

    except Exception as exc:
        logger.exception("Volume resolve: unexpected error")
        return JSONResponse(
            status_code=500,
            content={
                "error_code": "CREDENTIAL_MINT_FAILED",
                "message": f"Internal error: {str(exc)}",
            },
        )


from app.database import get_account_db
from app.sql_warehouse.schemas import NotebookQueryRequest
from app.sql_warehouse.query.parser import extract_table_references
from app.sql_warehouse.query.executor import QueryExecutor
from app.sql_warehouse.warehouse.manager import get_warehouse_by_id, list_warehouses
from app.sql_warehouse.catalog.metadata_api import CatalogMetadataAPI

@router.post("/query")
async def run_notebook_query(
    request: Request,
    req: NotebookQueryRequest,
    db: Session = Depends(get_system_db),
    data_db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
    user=Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    workspace_id = getattr(request.state, "workspace", None) and request.state.workspace.workspace_id
    tables = extract_table_references(req.query)

    # The warehouse runs this SQL with its own credentials, so every table the
    # statement touches has to be authorised here — there is no per-table
    # check further down. Refuse rather than filter: silently dropping a table
    # from a join would return a wrong answer that looks right.
    for table_ref in tables:
        try:
            parsed = _parse_table_ref(table_ref)
        except ValueError:
            raise HTTPException(400, f"Invalid table reference: {table_ref!r}")
        from app.catalog.metric_views.service import get_metric_view
        if get_metric_view(account_db, *parsed) is not None:
            guard.require(Privilege.SELECT, Securable.metric_view(*parsed))
        else:
            guard.require(Privilege.SELECT, Securable.table(*parsed))

    engines = set()
    catalog_api = CatalogMetadataAPI(account_db, workspace_id)
    for table_ref in tables:
        parts = table_ref.split('.')
        catalog_name = parts[0] if len(parts) > 2 else "default"
        catalog = catalog_api._catalog(catalog_name)
        if catalog:
            if catalog.catalog_type == "postgres_native":
                engines.add("postgres")
            else:
                engines.add("duckdb")
        else:
            engines.add("duckdb")

    if len(engines) > 1:
        raise HTTPException(400, "Cross-engine queries are not supported in v1")
    
    engine = list(engines)[0] if engines else "duckdb"
    
    warehouse = None
    if req.warehouse:
        warehouse = get_warehouse_by_id(db, req.warehouse, workspace_id=workspace_id)
        if not warehouse:
            warehouses = list_warehouses(db, workspace_id=workspace_id)
            for w in warehouses:
                if w.name == req.warehouse:
                    warehouse = w
                    break
        if not warehouse:
            raise HTTPException(404, f"Warehouse {req.warehouse} not found")
    else:
        warehouses = list_warehouses(db, workspace_id=workspace_id)
        for w in warehouses:
            if w.engine == engine and w.status == "running":
                warehouse = w
                break
        if not warehouse:
            for w in warehouses:
                if w.engine == engine:
                    warehouse = w
                    break
        if not warehouse:
            raise HTTPException(400, f"No warehouse available for engine {engine}")
            
    if warehouse.status != "running":
        raise HTTPException(400, f"Warehouse is {warehouse.status}, not running")

    try:
        user_id = user.get("id") if isinstance(user, dict) else getattr(user, "id", None)
        from app.sql_warehouse.metric_auth import executor_metric_kwargs
        result = await QueryExecutor(db, data_db).run(
            warehouse=warehouse,
            sql=req.query,
            user_id=user_id,
            session_id=None,
            max_rows=10000,
            **executor_metric_kwargs(account_db, db, str(user_id), workspace_id),
        )
        if result and "columns" in result:
            result["columns"] = [{"name": c} for c in result["columns"]]
        return result
    except Exception as exc:
        raise HTTPException(400, {"error": "Query execution failed", "detail": str(exc)}) from exc


# ── Notebook Table Write & Create (Spec Implementation) ───────────────────────

def _parse_table_ref(table_ref: str) -> tuple[str, str, str]:
    parts = [p.strip(' "`') for p in table_ref.strip().split(".")]
    if len(parts) >= 3:
        return parts[0], parts[1], parts[2]
    elif len(parts) == 2:
        return "compassx", parts[0], parts[1]
    elif len(parts) == 1:
        return "compassx", "default", parts[0]
    raise ValueError(f"Invalid table reference: {table_ref!r}")


def _infer_column_type(dtype) -> str:
    import pandas as pd
    if pd.api.types.is_integer_dtype(dtype):
        return "int64"
    elif pd.api.types.is_float_dtype(dtype):
        return "float64"
    elif pd.api.types.is_bool_dtype(dtype):
        return "boolean"
    elif pd.api.types.is_datetime64_any_dtype(dtype):
        return "timestamp"
    return "string"


def _normalize_type(t: str) -> str:
    t = (t or "").lower().strip()
    if t in ("int", "int32", "integer", "short", "int16", "bigint", "int64", "long"):
        return "integer"
    if t in ("float", "float32", "float64", "double", "real", "decimal"):
        return "float"
    if t in ("bool", "boolean"):
        return "boolean"
    if t in ("timestamp", "timestamptz", "datetime"):
        return "timestamp"
    if t in ("date",):
        return "date"
    return "string"


@router.post("/table/create")
async def create_table_from_notebook(
    request: Request,
    req: NotebookTableCreateRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Create a new catalog table from a DataFrame with immediate registration."""
    import io
    import uuid
    import pandas as pd
    import numpy as np
    from datetime import datetime, timezone
    from app.catalog.models import (
        UnifiedCatalog,
        UnifiedCatalogSchema,
        UnifiedCatalogTable,
        UnifiedCatalogColumn,
        CatalogTableType,
    )
    from app.catalog.service import (
        _current_actor,
        _get_connection,
        _connect_record,
        resolve_catalog_storage,
        ensure_default_catalog,
    )
    from app.catalog.iceberg_manager import IcebergManager

    actor = _current_actor(user)
    try:
        catalog_name, schema_name, table_name = _parse_table_ref(req.table_ref)
    except ValueError as exc:
        raise HTTPException(400, {"status": "error", "error_type": "invalid_ref", "message": str(exc)})

    # Checked before the schema is auto-created below: without this, naming a
    # schema that does not exist would create it and land the table there,
    # sidestepping CREATE on any schema that does.
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))

    # Resolve Catalog
    catalog = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == catalog_name).first()
    if not catalog:
        if catalog_name == "compassx":
            catalog = ensure_default_catalog(db, created_by=actor)
        else:
            raise HTTPException(404, {"status": "error", "error_type": "catalog_not_found", "message": f"Catalog '{catalog_name}' not found."})
    if catalog.catalog_type == "managed_postgres":
        raise HTTPException(
            400,
            {
                "status": "error",
                "error_type": "unsupported_catalog",
                "message": "Notebook table writes are not available for a managed Postgres catalog.",
            },
        )

    # Resolve Schema (ensure exists)
    schema = (
        db.query(UnifiedCatalogSchema)
        .filter(UnifiedCatalogSchema.catalog_id == catalog.id, UnifiedCatalogSchema.name == schema_name)
        .first()
    )
    if not schema:
        schema = UnifiedCatalogSchema(catalog_id=catalog.id, name=schema_name, created_by=actor)
        db.add(schema)
        db.commit()
        db.refresh(schema)

    # Check Existing Table
    existing = (
        db.query(UnifiedCatalogTable)
        .filter(UnifiedCatalogTable.schema_id == schema.id, UnifiedCatalogTable.name == table_name)
        .first()
    )
    if existing:
        if req.mode.lower() not in ("overwrite", "replace"):
            raise HTTPException(
                409,
                {
                    "status": "error",
                    "error_type": "table_exists",
                    "message": f"Table '{req.table_ref}' already exists. Use mode='overwrite' to replace.",
                },
            )
        # An overwrite destroys someone else's table. CREATE on the schema
        # says you may add tables to it, not that you may replace the ones
        # already there.
        guard.require(
            Privilege.MODIFY, Securable.table(catalog_name, schema_name, table_name)
        )
        # Drop existing catalog table record for overwrite
        db.delete(existing)
        db.commit()

    # Parse and prepare data
    df = pd.DataFrame(req.data) if req.data else pd.DataFrame()

    # Determine columns
    columns = []
    if req.schema_def:
        for c in req.schema_def:
            columns.append({
                "name": c.name,
                "data_type": c.type,
                "nullable": c.nullable,
                "description": c.description,
            })
    elif not df.empty:
        for col_name, dtype in zip(df.columns, df.dtypes):
            columns.append({
                "name": str(col_name),
                "data_type": _infer_column_type(dtype),
                "nullable": True,
                "description": None,
            })
    else:
        raise HTTPException(400, {"status": "error", "error_type": "invalid_schema", "message": "Cannot create table without columns or data."})

    # Determine physical engine by catalog type
    catalog_type = (catalog.catalog_type or "").lower()
    is_postgres = catalog_type in ("postgres", "postgres_native") and catalog.connection_id

    if is_postgres:
        # ── PostgreSQL Native Table Creation ──────────────────────────────────
        connection = _get_connection(db, catalog.connection_id)
        cols_sql = []
        for c in columns:
            col_name = c["name"]
            norm_type = _normalize_type(c.get("data_type", "string"))
            null_str = "NULL" if c.get("nullable", True) else "NOT NULL"
            if norm_type == "integer":
                pg_type = "BIGINT"
            elif norm_type == "float":
                pg_type = "DOUBLE PRECISION"
            elif norm_type == "boolean":
                pg_type = "BOOLEAN"
            elif norm_type == "timestamp":
                pg_type = "TIMESTAMP WITH TIME ZONE"
            elif norm_type == "date":
                pg_type = "DATE"
            else:
                pg_type = "TEXT"
            cols_sql.append(f'"{col_name}" {pg_type} {null_str}')

        create_sql = f'CREATE TABLE IF NOT EXISTS "{schema_name}"."{table_name}" (\n  ' + ",\n  ".join(cols_sql) + "\n)"
        conn = _connect_record(connection, catalog.database_name)
        try:
            cur = conn.cursor()
            if req.mode.lower() in ("overwrite", "replace"):
                cur.execute(f'DROP TABLE IF EXISTS "{schema_name}"."{table_name}"')
            cur.execute(create_sql)

            if not df.empty:
                placeholders = ", ".join(["%s"] * len(columns))
                col_names_str = ", ".join([f'"{c["name"]}"' for c in columns])
                insert_sql = f'INSERT INTO "{schema_name}"."{table_name}" ({col_names_str}) VALUES ({placeholders})'
                rows_to_insert = []
                for _, row in df.iterrows():
                    row_vals = []
                    for c in columns:
                        v = row.get(c["name"])
                        if pd.isna(v) or v is None:
                            row_vals.append(None)
                        else:
                            row_vals.append(v)
                    rows_to_insert.append(row_vals)
                cur.executemany(insert_sql, rows_to_insert)
            conn.commit()
        except Exception as exc:
            conn.rollback()
            raise HTTPException(400, {"status": "error", "error_type": "engine_error", "message": f"Postgres create failed: {exc}"})
        finally:
            conn.close()

        table = UnifiedCatalogTable(
            schema_id=schema.id,
            name=table_name,
            table_type=CatalogTableType.POSTGRES_NATIVE,
            connection_id=catalog.connection_id,
            source_database=catalog.database_name,
            pg_schema=schema_name,
            pg_table=table_name,
            description=req.description,
            owner=actor,
            created_by=actor,
        )
        db.add(table)
        db.commit()
        db.refresh(table)
        engine_name = "postgres"

    else:
        # ── Iceberg Table Creation ────────────────────────────────────────────
        ctx_upload = resolve_catalog_storage(db, catalog.name, schema_name)
        if not ctx_upload:
            raise HTTPException(
                400,
                {
                    "status": "error",
                    "error_type": "storage_not_configured",
                    "message": f"No blob storage backend configured for catalog '{catalog.name}'. Bind a storage backend first.",
                },
            )

        table_path_abs = ctx_upload.abs_path(f"tables/{table_name}")
        table_path_rel = ctx_upload.rel_path(f"tables/{table_name}")
        mgr = IcebergManager(ctx_upload.backend)

        from app.catalog.zorder import z_order_dataframe

        if req.z_order_by and not df.empty:
            df = z_order_dataframe(df, req.z_order_by)

        # Convert DataFrame to Parquet
        parquet_file_name = f"{table_name}.parquet"
        if not df.empty:
            buf = io.BytesIO()
            df.to_parquet(buf, index=False, engine="pyarrow", row_group_size=50_000)
            parquet_bytes = buf.getvalue()
        else:
            # Create empty parquet file matching schema
            empty_df = pd.DataFrame({c["name"]: pd.Series(dtype="object") for c in columns})
            buf = io.BytesIO()
            empty_df.to_parquet(buf, index=False, engine="pyarrow")
            parquet_bytes = buf.getvalue()

        await ctx_upload.backend.write_bytes(
            path=f"{table_path_rel}/data/{parquet_file_name}",
            data=parquet_bytes,
            content_type="application/octet-stream",
        )

        metadata_location_rel = await mgr.create_table(
            table_path=table_path_rel,
            table_name=table_name,
            columns=columns,
            properties={"file_format": "parquet", "data_file": parquet_file_name},
            z_order_by=req.z_order_by,
        )
        metadata_location_abs = f"{ctx_upload.backend_base}{metadata_location_rel}"

        table_properties = {"data_file": parquet_file_name, "file_format": "parquet"}
        if req.z_order_by:
            table_properties["z_order_by"] = req.z_order_by

        table = UnifiedCatalogTable(
            schema_id=schema.id,
            name=table_name,
            table_type=CatalogTableType.ICEBERG,
            metadata_location=metadata_location_abs,
            storage_location=table_path_abs,
            file_format="parquet",
            description=req.description,
            owner=actor,
            created_by=actor,
            properties=table_properties,
        )
        db.add(table)
        db.commit()
        db.refresh(table)
        engine_name = "iceberg"

    # Register column metadata
    for idx, col in enumerate(columns):
        db.add(
            UnifiedCatalogColumn(
                table_id=table.id,
                name=col["name"],
                data_type=col.get("data_type", "string"),
                nullable=col.get("nullable", True),
                description=col.get("description"),
                ordinal=idx + 1,
            )
        )
    db.commit()

    # Enqueue embedding for semantic search
    try:
        from app.catalog.search_indexer import enqueue_asset_for_embedding
        enqueue_asset_for_embedding(
            db,
            object_type="table",
            source_object_id=table.id,
            catalog_name=catalog.name,
            schema_name=schema.name,
            object_name=table.name,
            description=table.description,
            content_summary=", ".join(c["name"] for c in columns),
        )
        db.commit()
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Failed to enqueue embedding for table %s: %s", table.name, exc)

    guard.claim_ownership(Securable.table(catalog.name, schema.name, table.name))

    return {
        "status": "ok",
        "id": table.id,
        "table_ref": f"{catalog.name}.{schema.name}.{table.name}",
        "engine": engine_name,
        "rows_written": len(df),
    }


@router.post("/table/write")
async def write_table_from_notebook(
    request: Request,
    req: NotebookTableWriteRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Append data to an existing catalog table with strict schema validation."""
    import io
    import time
    import uuid
    import pandas as pd
    from app.catalog.models import (
        UnifiedCatalog,
        UnifiedCatalogSchema,
        UnifiedCatalogTable,
        CatalogTableType,
    )
    from app.catalog.service import (
        _get_connection,
        _connect_record,
        resolve_catalog_storage,
    )
    from app.catalog.iceberg_manager import IcebergManager

    start_time = time.monotonic()
    try:
        catalog_name, schema_name, table_name = _parse_table_ref(req.table_ref)
    except ValueError as exc:
        raise HTTPException(400, {"status": "error", "error_type": "invalid_ref", "message": str(exc)})

    guard.require(
        Privilege.MODIFY, Securable.table(catalog_name, schema_name, table_name)
    )

    # Resolve Catalog, Schema, and Table
    catalog = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == catalog_name).first()
    if not catalog:
        raise HTTPException(404, {"status": "error", "error_type": "table_not_found", "message": f"Catalog '{catalog_name}' not found."})

    schema = (
        db.query(UnifiedCatalogSchema)
        .filter(UnifiedCatalogSchema.catalog_id == catalog.id, UnifiedCatalogSchema.name == schema_name)
        .first()
    )
    if not schema:
        raise HTTPException(404, {"status": "error", "error_type": "table_not_found", "message": f"Schema '{schema_name}' not found."})

    table = (
        db.query(UnifiedCatalogTable)
        .filter(UnifiedCatalogTable.schema_id == schema.id, UnifiedCatalogTable.name == table_name)
        .first()
    )
    if not table:
        raise HTTPException(404, {"status": "error", "error_type": "table_not_found", "message": f"Table '{req.table_ref}' not found in catalog. Use mode='overwrite' to create."})

    # Prepare DataFrame and validate schema against registered columns
    df = pd.DataFrame(req.data) if req.data else pd.DataFrame()
    registered_cols = {c.name: _normalize_type(c.data_type) for c in table.columns}

    if req.schema_def:
        incoming_cols = {c.name: _normalize_type(c.type) for c in req.schema_def}
    elif not df.empty:
        incoming_cols = {str(col): _normalize_type(_infer_column_type(dtype)) for col, dtype in zip(df.columns, df.dtypes)}
    else:
        incoming_cols = {}

    missing_columns = [col for col in registered_cols if col not in incoming_cols]
    extra_columns = [col for col in incoming_cols if col not in registered_cols]
    type_mismatches = []
    for col in registered_cols:
        if col in incoming_cols and registered_cols[col] != incoming_cols[col]:
            type_mismatches.append({"column": col, "expected": registered_cols[col], "received": incoming_cols[col]})

    if missing_columns or extra_columns or type_mismatches:
        raise HTTPException(
            422,
            {
                "status": "error",
                "error_type": "schema_mismatch",
                "message": f"Schema mismatch for table '{req.table_ref}'.",
                "details": {
                    "missing_columns": missing_columns,
                    "extra_columns": extra_columns,
                    "type_mismatches": type_mismatches,
                },
            },
        )

    # Execute physical write
    if table.table_type == CatalogTableType.POSTGRES_NATIVE:
        connection = _get_connection(db, table.connection_id or catalog.connection_id)
        cols = list(table.columns)
        placeholders = ", ".join(["%s"] * len(cols))
        col_names_str = ", ".join([f'"{c.name}"' for c in cols])
        insert_sql = f'INSERT INTO "{schema_name}"."{table_name}" ({col_names_str}) VALUES ({placeholders})'

        conn = _connect_record(connection, table.source_database or catalog.database_name)
        try:
            cur = conn.cursor()
            rows_to_insert = []
            for _, row in df.iterrows():
                row_vals = []
                for c in cols:
                    v = row.get(c.name)
                    if pd.isna(v) or v is None:
                        row_vals.append(None)
                    else:
                        row_vals.append(v)
                rows_to_insert.append(row_vals)
            if rows_to_insert:
                cur.executemany(insert_sql, rows_to_insert)
            conn.commit()
        except Exception as exc:
            conn.rollback()
            raise HTTPException(400, {"status": "error", "error_type": "engine_error", "message": f"Postgres append failed: {exc}"})
        finally:
            conn.close()

    else:
        # Iceberg append
        ctx_upload = resolve_catalog_storage(db, catalog.name, schema_name)
        if not ctx_upload:
            raise HTTPException(400, {"status": "error", "error_type": "storage_not_configured", "message": "Storage backend not configured for Iceberg table."})

        from app.catalog.zorder import z_order_dataframe

        active_z_order = req.z_order_by or (table.properties or {}).get("z_order_by")
        if active_z_order and not df.empty:
            df = z_order_dataframe(df, active_z_order)

        table_path_rel = ctx_upload.rel_path(f"tables/{table_name}")
        mgr = IcebergManager(ctx_upload.backend)

        chunk_id = uuid.uuid4().hex[:8]
        chunk_file_name = f"data_{chunk_id}.parquet"
        buf = io.BytesIO()
        df.to_parquet(buf, index=False, engine="pyarrow", row_group_size=50_000)
        parquet_bytes = buf.getvalue()

        await ctx_upload.backend.write_bytes(
            path=f"{table_path_rel}/data/{chunk_file_name}",
            data=parquet_bytes,
            content_type="application/octet-stream",
        )

        await mgr.append_data_file(
            table_path=table_path_rel,
            data_file_name=chunk_file_name,
            records_count=len(df),
        )

    duration_ms = int((time.monotonic() - start_time) * 1000)
    return {
        "status": "ok",
        "table_ref": f"{catalog.name}.{schema.name}.{table.name}",
        "rows_written": len(df),
        "execution_ms": duration_ms,
    }


@router.post("/table/optimize")
async def optimize_table_route(
    request: Request,
    req: TableOptimizeRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    guard: Guard = Depends(get_guard),
):
    """Compact and Z-order all existing Parquet files of an Iceberg table."""
    import io
    import time
    import uuid
    import pandas as pd
    from app.catalog.models import (
        UnifiedCatalog,
        UnifiedCatalogSchema,
        UnifiedCatalogTable,
        CatalogTableType,
    )
    from app.catalog.service import resolve_catalog_storage
    from app.catalog.iceberg_manager import IcebergManager
    from app.catalog.zorder import z_order_dataframe

    start_time = time.monotonic()
    try:
        catalog_name, schema_name, table_name = _parse_table_ref(req.table_ref)
    except ValueError as exc:
        raise HTTPException(400, {"status": "error", "error_type": "invalid_ref", "message": str(exc)})

    guard.require(
        Privilege.MODIFY, Securable.table(catalog_name, schema_name, table_name)
    )

    catalog = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == catalog_name).first()
    if not catalog:
        raise HTTPException(404, {"status": "error", "error_type": "table_not_found", "message": f"Catalog '{catalog_name}' not found."})

    schema = (
        db.query(UnifiedCatalogSchema)
        .filter(UnifiedCatalogSchema.catalog_id == catalog.id, UnifiedCatalogSchema.name == schema_name)
        .first()
    )
    if not schema:
        raise HTTPException(404, {"status": "error", "error_type": "table_not_found", "message": f"Schema '{schema_name}' not found."})

    table = (
        db.query(UnifiedCatalogTable)
        .filter(UnifiedCatalogTable.schema_id == schema.id, UnifiedCatalogTable.name == table_name)
        .first()
    )
    if not table:
        raise HTTPException(404, {"status": "error", "error_type": "table_not_found", "message": f"Table '{req.table_ref}' not found."})

    if table.table_type != CatalogTableType.ICEBERG:
        raise HTTPException(400, {"status": "error", "error_type": "invalid_table_type", "message": "Only Iceberg tables can be compacted and Z-ordered."})

    ctx_upload = resolve_catalog_storage(db, catalog.name, schema_name)
    if not ctx_upload:
        raise HTTPException(400, {"status": "error", "error_type": "storage_not_configured", "message": "Storage backend not configured for Iceberg table."})

    table_path_rel = ctx_upload.rel_path(f"tables/{table_name}")
    data_dir_rel = f"{table_path_rel}/data"

    # List all Parquet data files
    existing_files = await ctx_upload.backend.list_files(data_dir_rel)
    parquet_files = [f for f in existing_files if f.file_name.endswith(".parquet") and not f.file_name.startswith(".")]

    if not parquet_files:
        return {
            "status": "ok",
            "table_ref": req.table_ref,
            "message": "No data files to optimize.",
            "files_compacted": 0,
            "rows_written": 0,
            "execution_ms": int((time.monotonic() - start_time) * 1000),
        }

    # Read all existing Parquet files into a combined DataFrame
    dfs = []
    for pf in parquet_files:
        file_bytes = await ctx_upload.backend.read_bytes(pf.file_path)
        dfs.append(pd.read_parquet(io.BytesIO(file_bytes)))

    combined_df = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()

    active_z_order = req.z_order_by or (table.properties or {}).get("z_order_by")
    if active_z_order and not combined_df.empty:
        combined_df = z_order_dataframe(combined_df, active_z_order)

    # Write single compacted, Z-ordered Parquet file
    compacted_id = uuid.uuid4().hex[:8]
    compacted_file_name = f"compacted_{compacted_id}.parquet"
    buf = io.BytesIO()
    combined_df.to_parquet(buf, index=False, engine="pyarrow", row_group_size=50_000)
    compacted_bytes = buf.getvalue()

    await ctx_upload.backend.write_bytes(
        path=f"{data_dir_rel}/{compacted_file_name}",
        data=compacted_bytes,
        content_type="application/octet-stream",
    )

    mgr = IcebergManager(ctx_upload.backend)
    await mgr.commit_compaction(
        table_path=table_path_rel,
        compacted_file_name=compacted_file_name,
        total_records=len(combined_df),
        deleted_files_count=len(parquet_files),
        z_order_by=active_z_order,
    )

    # Delete old uncompacted parquet files
    for pf in parquet_files:
        if pf.file_name != compacted_file_name:
            try:
                await ctx_upload.backend.delete(pf.file_path)
            except Exception:
                pass

    # Update table properties in database
    props = dict(table.properties or {})
    props["data_file"] = compacted_file_name
    if active_z_order:
        props["z_order_by"] = active_z_order
    table.properties = props
    db.commit()

    duration_ms = int((time.monotonic() - start_time) * 1000)
    return {
        "status": "ok",
        "table_ref": f"{catalog.name}.{schema.name}.{table.name}",
        "files_compacted": len(parquet_files),
        "rows_written": len(combined_df),
        "z_order_by": active_z_order,
        "execution_ms": duration_ms,
    }


from app.catalog.secrets.routes import router as secrets_router

router.include_router(secrets_router)


