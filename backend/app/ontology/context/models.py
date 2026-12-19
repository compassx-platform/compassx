"""Workspace-scoped ontology context tables (compassx_account)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import relationship

from app.database import AccountBase as Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid4())


class OntologyDomain(Base):
    __tablename__ = "ontology_domains"

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), nullable=False)
    parent_id = Column(
        String(36),
        ForeignKey("ontology_domains.id", ondelete="CASCADE", use_alter=True),
        nullable=True,
    )
    name = Column(String(63), nullable=False)
    display_name = Column(String(80), nullable=True)
    subtitle = Column(Text, nullable=True)
    description = Column(Text, nullable=True)
    status = Column(String(16), nullable=False, default="draft")
    technical_owner_id = Column(String(36), nullable=True)
    business_owner_id = Column(String(36), nullable=True)
    is_general = Column(Boolean, nullable=False, default=False)
    depth = Column(Integer, nullable=False)
    created_by = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    parent = relationship("OntologyDomain", remote_side=[id], back_populates="children")
    children = relationship("OntologyDomain", back_populates="parent", cascade="all, delete-orphan")
    assets = relationship("OntologyDomainAsset", back_populates="domain", cascade="all, delete-orphan")
    pages = relationship("OntologyPage", back_populates="domain", cascade="all, delete-orphan")

    __table_args__ = (
        Index(
            "uq_ontology_domain_sibling_child",
            "workspace_id",
            "parent_id",
            func.lower(name),
            unique=True,
            postgresql_where=text("parent_id IS NOT NULL"),
            sqlite_where=text("parent_id IS NOT NULL"),
        ),
        Index(
            "uq_ontology_domain_sibling_root",
            "workspace_id",
            func.lower(name),
            unique=True,
            postgresql_where=text("parent_id IS NULL"),
            sqlite_where=text("parent_id IS NULL"),
        ),
        Index("ix_ontology_domains_parent_id", "parent_id"),
    )


class OntologyDomainAsset(Base):
    __tablename__ = "ontology_domain_assets"
    __table_args__ = (
        UniqueConstraint("domain_id", "asset_kind", "asset_id", name="uq_ontology_domain_asset"),
        Index("ix_ontology_domain_assets_domain_id", "domain_id"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), nullable=False)
    domain_id = Column(String(36), ForeignKey("ontology_domains.id", ondelete="CASCADE"), nullable=False)
    asset_kind = Column(String(32), nullable=False)
    asset_id = Column(String(36), nullable=False)

    domain = relationship("OntologyDomain", back_populates="assets")


class OntologyPage(Base):
    __tablename__ = "ontology_pages"
    __table_args__ = (
        Index("ix_ontology_pages_domain_id", "domain_id"),
        Index("ix_ontology_pages_workspace_id", "workspace_id"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), nullable=False)
    domain_id = Column(String(36), ForeignKey("ontology_domains.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(200), nullable=False)
    synonyms = Column(JSON, nullable=False, default=list)
    description = Column(Text, nullable=True)
    body = Column(Text, nullable=True)
    status = Column(String(16), nullable=False, default="draft")
    owner_id = Column(String(36), nullable=False)
    created_by = Column(String(255), nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    domain = relationship("OntologyDomain", back_populates="pages")
    assets = relationship("OntologyPageAsset", back_populates="page", cascade="all, delete-orphan")


class OntologyPageAsset(Base):
    __tablename__ = "ontology_page_assets"
    __table_args__ = (
        Index(
            "uq_ontology_page_asset",
            "page_id",
            "role",
            "asset_kind",
            "asset_id",
            unique=True,
            postgresql_where=text("asset_id IS NOT NULL"),
            sqlite_where=text("asset_id IS NOT NULL"),
        ),
        Index("ix_ontology_page_assets_page_id", "page_id"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), nullable=False)
    page_id = Column(String(36), ForeignKey("ontology_pages.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(16), nullable=False)
    asset_kind = Column(String(32), nullable=False)
    asset_id = Column(String(36), nullable=True)
    external_url = Column(Text, nullable=True)

    page = relationship("OntologyPage", back_populates="assets")


class OntologyGrant(Base):
    __tablename__ = "ontology_grants"
    __table_args__ = (
        Index(
            "uq_ontology_grant_domain",
            "workspace_id",
            "principal_id",
            "permission",
            "domain_id",
            unique=True,
            postgresql_where=text("domain_id IS NOT NULL"),
            sqlite_where=text("domain_id IS NOT NULL"),
        ),
        Index(
            "uq_ontology_grant_workspace",
            "workspace_id",
            "principal_id",
            "permission",
            unique=True,
            postgresql_where=text("domain_id IS NULL"),
            sqlite_where=text("domain_id IS NULL"),
        ),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), nullable=False)
    principal_id = Column(String(36), nullable=False)
    permission = Column(String(32), nullable=False)
    domain_id = Column(String(36), nullable=True)


class OntologyCertification(Base):
    __tablename__ = "ontology_certifications"
    __table_args__ = (
        UniqueConstraint("workspace_id", "asset_kind", "asset_id", name="uq_ontology_certification"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), nullable=False)
    asset_kind = Column(String(32), nullable=False)
    asset_id = Column(String(36), nullable=False)
    status = Column(String(16), nullable=False)


class OntologyMetricView(Base):
    __tablename__ = "ontology_metric_views"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "catalog_name", "schema_name", "name", name="uq_ontology_metric_view"
        ),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), nullable=False)
    catalog_name = Column(String(255), nullable=False)
    schema_name = Column(String(255), nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    source_catalog = Column(String(255), nullable=False)
    source_schema = Column(String(255), nullable=False)
    source_table = Column(String(255), nullable=False)
    joins = Column(JSON, nullable=False, default=list)
    filters = Column(Text, nullable=True)
    dimensions = Column(JSON, nullable=False, default=list)
    measures = Column(JSON, nullable=False, default=list)
    materialization_dimensions = Column(JSON, nullable=False, default=list)
    refresh_interval_minutes = Column(Integer, nullable=False, default=60)
    materialization_name = Column(String(765), nullable=False)
    last_refreshed_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    owner = Column(String(255), nullable=False)
    created_by = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class OntologyFeedback(Base):
    __tablename__ = "ontology_feedback"
    __table_args__ = (Index("ix_ontology_feedback_workspace_id", "workspace_id"),)

    id = Column(String(36), primary_key=True, default=_uuid)
    workspace_id = Column(String(36), nullable=False)
    session_id = Column(String(64), nullable=False)
    user_id = Column(String(255), nullable=False)
    question = Column(Text, nullable=False)
    retrieved = Column(JSON, nullable=False, default=list)
    cited = Column(JSON, nullable=False, default=list)
    useful = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)