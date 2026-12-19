"""HTTP routes for workspace ontology context (domains, pages, grants)."""

from __future__ import annotations

from typing import Any

import os

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer

from app.database import get_account_db, get_system_db
from app.governance.dependencies import Guard, current_workspace_id, get_guard
from app.governance.privileges import Privilege
from app.governance.securable import Securable
from app.ontology.context.certification import CertError, set_certification
from app.ontology.context.domains import (
    GENERAL_MESSAGE,
    WORKSPACE_MESSAGE,
    DomainError,
    create_domain,
    delete_domain,
    ensure_general,
)
from app.ontology.context.grants import (
    GRANT_MESSAGE,
    GrantError,
    build_grant_checker,
    grant,
    has_grant,
    load_principal_grant_context,
    require_grant,
)
from app.metrics.validate import MetricError
from app.ontology.context.metric_views import (
    WORKSPACE_VIEW_MESSAGE,
    default_refresh_post,
    metric_view_payload,
    request_refresh,
    require_refresh_grant,
    save_metric_view,
)
from app.ontology.context.models import (
    OntologyCertification,
    OntologyDomain,
    OntologyDomainAsset,
    OntologyMetricView,
    OntologyPage,
    OntologyPageAsset,
)
from app.ontology.context.pages import PageError, create_page, publish_page, visible_page
from app.ontology.context.search import health_counts, list_domains
from app.ontology.context.suggestions import suggestions_for

router = APIRouter(prefix="/api/v1/ontology", tags=["Ontology Context"])


def _role(request: Request) -> str:
    ctx = getattr(request.state, "workspace", None)
    if ctx is None:
        return ""
    return getattr(ctx, "principal_role", None) or ""


def _principal_id(request: Request) -> str:
    ctx = getattr(request.state, "workspace", None)
    if ctx is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No workspace context. Address this endpoint under /w/<workspace>.",
        )
    return str(ctx.principal_id)


def _map_context_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (DomainError, PageError, CertError, MetricError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, GrantError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    raise exc


def manage_domain(
    db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    domain_id: str,
) -> OntologyDomain:
    require_grant(db, workspace_id, user_id, role, "manage_domain", domain_id)
    domain = db.get(OntologyDomain, domain_id)
    if domain is None or domain.workspace_id != workspace_id:
        raise DomainError(WORKSPACE_MESSAGE)
    return domain


def _domain_payload(domain: OntologyDomain) -> dict[str, Any]:
    return {
        "id": domain.id,
        "workspace_id": domain.workspace_id,
        "parent_id": domain.parent_id,
        "name": domain.name,
        "display_name": domain.display_name,
        "subtitle": domain.subtitle,
        "description": domain.description,
        "status": domain.status,
        "is_general": domain.is_general,
        "depth": domain.depth,
        "technical_owner_id": domain.technical_owner_id,
        "business_owner_id": domain.business_owner_id,
        "created_by": domain.created_by,
    }


def _page_payload(page: OntologyPage) -> dict[str, Any]:
    return {
        "id": page.id,
        "workspace_id": page.workspace_id,
        "domain_id": page.domain_id,
        "title": page.title,
        "description": page.description,
        "body": page.body,
        "synonyms": page.synonyms,
        "status": page.status,
        "owner_id": page.owner_id,
        "created_by": page.created_by,
        "published_at": page.published_at.isoformat() if page.published_at else None,
    }


def _domain_asset_payload(row: OntologyDomainAsset) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "domain_id": row.domain_id,
        "asset_kind": row.asset_kind,
        "asset_id": row.asset_id,
    }


def _page_asset_payload(row: OntologyPageAsset) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "page_id": row.page_id,
        "role": row.role,
        "asset_kind": row.asset_kind,
        "asset_id": row.asset_id,
        "external_url": row.external_url,
    }


def _grant_payload(row) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "principal_id": row.principal_id,
        "permission": row.permission,
        "domain_id": row.domain_id,
    }


class CreateDomainBody(BaseModel):
    name: str
    parent_id: str | None = None


class DomainAssetBody(BaseModel):
    asset_kind: str
    asset_id: str


class CreatePageBody(BaseModel):
    domain_id: str
    title: str
    description: str | None = None
    body: str | None = None
    synonyms: list[str] | None = None


class PageAssetBody(BaseModel):
    role: str
    asset_kind: str
    asset_id: str | None = None
    external_url: str | None = None


class CertificationBody(BaseModel):
    kind: str
    asset_id: str
    status: str
    domain_ids: list[str] = Field(default_factory=list)


class GrantBody(BaseModel):
    principal_id: str
    permission: str
    domain_id: str | None = None


class MetricViewBody(BaseModel):
    catalog_name: str
    schema_name: str
    name: str
    description: str | None = None
    source_catalog: str
    source_schema: str
    source_table: str
    joins: list[dict[str, Any]] = Field(default_factory=list)
    filters: str | None = None
    dimensions: list[dict[str, Any]] = Field(default_factory=list)
    measures: list[dict[str, Any]] = Field(default_factory=list)
    materialization_dimensions: list[str] = Field(default_factory=list)
    refresh_interval_minutes: int | None = None
    domain_id: str | None = None


@router.get("/domains")
def get_domains(
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        ensure_general(account_db, workspace_id)
        domains = list_domains(account_db, workspace_id, user_id, role)
        payload = [_domain_payload(domain) for domain in domains]
        account_db.commit()
        return payload
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.post("/domains", status_code=status.HTTP_201_CREATED)
def post_domain(
    body: CreateDomainBody,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        require_grant(
            account_db,
            workspace_id,
            user_id,
            role,
            "manage_domain",
            body.parent_id,
        )
        domain = create_domain(
            account_db,
            workspace_id,
            name=body.name,
            parent_id=body.parent_id,
            actor=user_id,
        )
        payload = _domain_payload(domain)
        account_db.commit()
        return payload
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.post("/domains/{domain_id}/publish")
def publish_domain_route(
    domain_id: str,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        domain = manage_domain(account_db, workspace_id, user_id, role, domain_id)
        if domain.is_general:
            raise DomainError(GENERAL_MESSAGE)
        domain.status = "published"
        account_db.flush()
        payload = _domain_payload(domain)
        account_db.commit()
        return payload
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.delete("/domains/{domain_id}")
def remove_domain(
    domain_id: str,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        domain = manage_domain(account_db, workspace_id, user_id, role, domain_id)
        delete_domain(account_db, domain)
        account_db.commit()
        return {"status": "deleted", "id": domain_id}
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.post("/domains/{domain_id}/assets", status_code=status.HTTP_201_CREATED)
def add_domain_asset(
    domain_id: str,
    body: DomainAssetBody,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        manage_domain(account_db, workspace_id, user_id, role, domain_id)
        existing = account_db.execute(
            select(OntologyDomainAsset).where(
                OntologyDomainAsset.workspace_id == workspace_id,
                OntologyDomainAsset.domain_id == domain_id,
                OntologyDomainAsset.asset_kind == body.asset_kind,
                OntologyDomainAsset.asset_id == body.asset_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return _domain_asset_payload(existing)
        row = OntologyDomainAsset(
            workspace_id=workspace_id,
            domain_id=domain_id,
            asset_kind=body.asset_kind,
            asset_id=body.asset_id,
        )
        try:
            with account_db.begin_nested():
                account_db.add(row)
                account_db.flush()
            payload = _domain_asset_payload(row)
        except IntegrityError:
            if row in account_db:
                account_db.expunge(row)
            raced = account_db.execute(
                select(OntologyDomainAsset).where(
                    OntologyDomainAsset.workspace_id == workspace_id,
                    OntologyDomainAsset.domain_id == domain_id,
                    OntologyDomainAsset.asset_kind == body.asset_kind,
                    OntologyDomainAsset.asset_id == body.asset_id,
                )
            ).scalar_one_or_none()
            if raced is None:
                raise
            payload = _domain_asset_payload(raced)
        account_db.commit()
        return payload
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.get("/pages")
def get_pages(
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        workspace_domains = list(
            account_db.execute(
                select(OntologyDomain).where(
                    OntologyDomain.workspace_id == workspace_id
                )
            ).scalars()
        )
        principal_grants, domains_by_id = load_principal_grant_context(
            account_db, workspace_id, user_id, workspace_domains
        )
        grant_checker = build_grant_checker(
            principal_grants, role, workspace_id, domains_by_id
        )
        pages = account_db.execute(
            select(OntologyPage)
            .options(defer(OntologyPage.body))
            .where(OntologyPage.workspace_id == workspace_id)
        ).scalars()
        cert_rows = account_db.execute(
            select(OntologyCertification.asset_id, OntologyCertification.status).where(
                OntologyCertification.workspace_id == workspace_id,
                OntologyCertification.asset_kind == "page",
            )
        ).all()
        cert_by_page = {asset_id: status for asset_id, status in cert_rows}
        visible: list[dict[str, Any]] = []
        for page in pages:
            try:
                seen = visible_page(
                    account_db,
                    page,
                    user_id=user_id,
                    role=role,
                    grant_checker=grant_checker,
                )
            except PageError:
                continue
            item = _page_payload(seen)
            item["certification"] = cert_by_page.get(seen.id, "none")
            visible.append(item)
        return visible
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.post("/pages", status_code=status.HTTP_201_CREATED)
def post_page(
    body: CreatePageBody,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        existing_page_ids = set(
            account_db.execute(
                select(OntologyPage.id).where(
                    OntologyPage.workspace_id == workspace_id
                )
            ).scalars()
        )
        page = create_page(
            account_db,
            workspace_id,
            domain_id=body.domain_id,
            title=body.title,
            description=body.description,
            body=body.body,
            synonyms=body.synonyms,
            actor=user_id,
        )
        if page.id in existing_page_ids:
            visible_page(account_db, page, user_id=user_id, role=role)
        payload = _page_payload(page)
        account_db.commit()
        return payload
    except Exception as exc:
        raise _map_context_error(exc) from exc


def _require_page_asset_grant(
    db: Session, page: OntologyPage, user_id: str, role: str
) -> None:
    if page.owner_id == user_id and page.status == "draft":
        return
    if has_grant(db, page.workspace_id, user_id, role, "manage_pages", page.domain_id):
        return
    if has_grant(db, page.workspace_id, user_id, role, "manage_domain", page.domain_id):
        return
    raise GrantError(GRANT_MESSAGE)


@router.post("/pages/{page_id}/assets", status_code=status.HTTP_201_CREATED)
def add_page_asset(
    page_id: str,
    body: PageAssetBody,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        page = account_db.get(OntologyPage, page_id)
        if page is None or page.workspace_id != workspace_id:
            raise PageError(WORKSPACE_MESSAGE)
        if body.role not in ("related", "source"):
            raise PageError("Choose related or source.")
        _require_page_asset_grant(account_db, page, user_id, role)
        existing = None
        if body.asset_id is not None:
            existing = account_db.execute(
                select(OntologyPageAsset).where(
                    OntologyPageAsset.page_id == page_id,
                    OntologyPageAsset.role == body.role,
                    OntologyPageAsset.asset_kind == body.asset_kind,
                    OntologyPageAsset.asset_id == body.asset_id,
                )
            ).scalar_one_or_none()
        if existing is not None:
            return _page_asset_payload(existing)
        row = OntologyPageAsset(
            workspace_id=workspace_id,
            page_id=page_id,
            role=body.role,
            asset_kind=body.asset_kind,
            asset_id=body.asset_id,
            external_url=body.external_url,
        )
        if body.asset_id is not None:
            try:
                with account_db.begin_nested():
                    account_db.add(row)
                    account_db.flush()
                payload = _page_asset_payload(row)
            except IntegrityError:
                if row in account_db:
                    account_db.expunge(row)
                raced = account_db.execute(
                    select(OntologyPageAsset).where(
                        OntologyPageAsset.page_id == page_id,
                        OntologyPageAsset.role == body.role,
                        OntologyPageAsset.asset_kind == body.asset_kind,
                        OntologyPageAsset.asset_id == body.asset_id,
                    )
                ).scalar_one_or_none()
                if raced is None:
                    raise
                payload = _page_asset_payload(raced)
        else:
            account_db.add(row)
            account_db.flush()
            payload = _page_asset_payload(row)
        account_db.commit()
        return payload
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.post("/pages/{page_id}/publish")
def publish_page_route(
    page_id: str,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        page = account_db.get(OntologyPage, page_id)
        if page is None or page.workspace_id != workspace_id:
            raise PageError(WORKSPACE_MESSAGE)
        publish_page(account_db, page, user_id=user_id, role=role)
        payload = _page_payload(page)
        account_db.commit()
        return payload
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.put("/certifications")
def put_certification(
    body: CertificationBody,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        set_certification(
            account_db,
            workspace_id,
            user_id=user_id,
            role=role,
            kind=body.kind,
            asset_id=body.asset_id,
            status=body.status,
            domain_ids=body.domain_ids,
        )
        account_db.commit()
        return {"status": body.status, "kind": body.kind, "asset_id": body.asset_id}
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.get("/health")
def get_health(
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
    system_db: Session = Depends(get_system_db),
    domain_id: str | None = Query(default=None),
):
    _principal_id(request)
    return health_counts(account_db, system_db, workspace_id, domain_id=domain_id)


@router.get("/suggestions")
def get_suggestions(
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    return suggestions_for(account_db, workspace_id, user_id, role)


@router.get("/metric-views")
def get_metric_views(
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    _principal_id(request)
    rows = account_db.execute(
        select(OntologyMetricView).where(
            OntologyMetricView.workspace_id == workspace_id
        )
    ).scalars()
    links = account_db.execute(
        select(OntologyDomainAsset.asset_id, OntologyDomainAsset.domain_id).where(
            OntologyDomainAsset.workspace_id == workspace_id,
            OntologyDomainAsset.asset_kind == "metric_view",
        )
    ).all()
    domain_by_view = {asset_id: domain_id for asset_id, domain_id in links}
    payload = []
    for row in rows:
        item = metric_view_payload(row)
        item["domain_id"] = domain_by_view.get(row.id)
        payload.append(item)
    account_db.commit()
    return payload


@router.post("/metric-views")
def post_metric_view(
    body: MetricViewBody,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        catalog_name = body.catalog_name
        schema_name = body.schema_name
        name = body.name
        existed = account_db.execute(
            select(OntologyMetricView.id).where(
                OntologyMetricView.workspace_id == workspace_id,
                OntologyMetricView.catalog_name == catalog_name,
                OntologyMetricView.schema_name == schema_name,
                OntologyMetricView.name == name,
            )
        ).scalar_one_or_none()

        def _can_select(catalog: str, schema: str, table: str) -> bool:
            return guard.can(
                Privilege.SELECT,
                Securable.table(catalog, schema, table),
            )

        payload_dict = body.model_dump(exclude_none=True)
        view = save_metric_view(
            account_db,
            workspace_id,
            user_id,
            role,
            payload_dict,
            can_select=_can_select,
        )
        payload = metric_view_payload(view)
        account_db.commit()
        if existed is not None:
            return JSONResponse(payload, status_code=status.HTTP_200_OK)
        return JSONResponse(payload, status_code=status.HTTP_201_CREATED)
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.post("/metric-views/{view_id}/refresh")
def post_metric_view_refresh(
    view_id: str,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    user_id = _principal_id(request)
    role = _role(request)
    try:
        view = account_db.get(OntologyMetricView, view_id)
        if view is None or view.workspace_id != workspace_id:
            raise MetricError(WORKSPACE_VIEW_MESSAGE)
        require_refresh_grant(account_db, view, user_id, role)
        warehouse_url = (os.environ.get("WAREHOUSE_INTERNAL_URL") or "").strip()
        if not warehouse_url:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="The metric service could not rewrite this query.",
            )
        accepted = request_refresh(view, default_refresh_post)
        account_db.commit()
        if accepted:
            return Response(status_code=status.HTTP_202_ACCEPTED)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY)
    except HTTPException:
        raise
    except Exception as exc:
        raise _map_context_error(exc) from exc


@router.post("/grants", status_code=status.HTTP_201_CREATED)
def post_grant(
    body: GrantBody,
    request: Request,
    workspace_id: str = Depends(current_workspace_id),
    account_db: Session = Depends(get_account_db),
):
    role = _role(request)
    try:
        if role != "workspace_admin":
            raise GrantError(GRANT_MESSAGE)
        row = grant(
            account_db,
            workspace_id,
            body.principal_id,
            body.permission,
            domain_id=body.domain_id,
        )
        payload = _grant_payload(row)
        account_db.commit()
        return payload
    except Exception as exc:
        raise _map_context_error(exc) from exc