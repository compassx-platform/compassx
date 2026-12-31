"""CompassX API - FastAPI application entry point."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager

import certifi

# Ensure SSL CA certs and CURL environment paths are set for DuckDB and libcurl in Linux containers
# Prefer the OS trust store. It includes corporate intercept CAs installed at startup.
# certifi does not, so pointing SSL_CERT_FILE at it breaks provider calls.
system_bundle = "/etc/ssl/certs/ca-certificates.crt"
ca_path = system_bundle if os.path.isfile(system_bundle) else (certifi.where() if os.path.exists(certifi.where()) else system_bundle)
if os.path.exists(ca_path):
    os.environ.setdefault("CURL_CA_INFO", ca_path)
    os.environ.setdefault("CURL_CA_BUNDLE", ca_path)
    os.environ.setdefault("SSL_CERT_FILE", ca_path)

if os.name != "nt" and os.path.exists("/etc/ssl/certs/ca-certificates.crt"):
    os.environ.setdefault("SSL_CERT_DIR", "/etc/ssl/certs")
    try:
        os.makedirs("/etc/pki/tls/certs", exist_ok=True)
        if not os.path.exists("/etc/pki/tls/certs/ca-bundle.crt"):
            os.symlink("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")
    except Exception:
        pass

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

# Configure logging so INFO messages from our modules are visible in the console
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)

logger = logging.getLogger("app.main")

# Apply the deployment mode before settings are loaded so app mode uses local
# storage instead of dialing RustFS. The compassx CLI also exports these vars
# for child processes; this covers shells that do not inherit them.
from compassx.registry.deployment_mode import apply_mode_environment  # noqa: E402

apply_mode_environment()

# Import all models so SQLAlchemy knows about them BEFORE importing routes
from app.data.models import data_catalog, dataset  # noqa: E402, F401
from app.catalog import models as unified_catalog_models  # noqa: E402, F401
from app.agents.models import agents as agents_models  # noqa: E402, F401
from app.ask import models as ask_models  # noqa: E402, F401
from app.voice import models as voice_models  # noqa: E402, F401
from app.agentx import models as agentx_models  # noqa: E402, F401
from app.compute.models import compute_resources  # noqa: E402, F401
from app.dashboards.models import dashboard  # noqa: E402, F401
from app.jobs.models import job as jobs_job_models  # noqa: E402, F401
from app.jobs.models import run_trace as jobs_run_trace_models  # noqa: E402, F401
from app.storage import db_models as storage_db_models  # noqa: E402, F401
from app.sql_warehouse import models as sql_warehouse_models  # noqa: E402, F401
from app.workspace import models as workspace_models  # noqa: E402, F401
from app.workspace import data_models as workspace_data_models  # noqa: E402, F401
from app.catalog import search_models as catalog_search_models  # noqa: E402, F401  (catalog_search_*)
from app.ingestion import models as ingestion_models  # noqa: E402, F401
from app.ontology.models import ontology as ontology_models  # noqa: E402, F401
from app.ontology.context import models as ontology_context_models  # noqa: E402, F401
from app.models import (
    app as _app_models,
    app_task as _app_task_models,
    dev_workspace as _dev_workspace_models,
    portal_config as _portal_config_models,
)  # noqa: E402, F401
from app.monitoring import routes as monitoring_routes  # noqa: E402

# User Manager v1 models (registers tables with AccountBase / SystemBase)
from app.user_manager.models import account_models as _um_account_models  # noqa: E402, F401
from app.user_manager.models import system_models as _um_system_models    # noqa: E402, F401
from app.ai_gateway import models as ai_gateway_models  # noqa: E402, F401

# Now import routes
from app.data.routes import data_catalog_routes  # noqa: E402
from app.catalog import routes as catalog_routes  # noqa: E402
from app.storage import router as storage_router_module  # noqa: E402
from app.agents.routes import (  # noqa: E402
    agent_context_routes,
    agent_routes,
    chat_routes,
    db_connection_routes,
    git_connection_routes,
    stream_routes,
    skill_routes,
    llm_call_routes,
    budget_routes,
    document_routes,
    artifact_routes,
    external_connection_routes,
    agent_tool_routes,
)
from app.catalog import tool_routes as catalog_tool_routes  # noqa: E402
from app.catalog.connections import routes as catalog_connection_routes  # noqa: E402
from app.dashboards.routes import dashboard_routes  # noqa: E402
from app.notebooks.routes import notebook_routes  # noqa: E402
from app.notebooks.routes import jupyter_proxy  # noqa: E402
from app.sql_warehouse import routes as sql_warehouse_routes  # noqa: E402
from app.sql_warehouse.internal_metrics import router as internal_metrics_router  # noqa: E402
from app.workspace import auth_routes as workspace_auth_routes  # noqa: E402
from app.workspace import account_routes as workspace_account_routes  # noqa: E402
from app.workspace import workspace_routes as workspace_ws_routes  # noqa: E402
from app.routes import app_routes  # noqa: E402
from app.routes import app_task_routes  # noqa: E402
from app.routes import portal_routes  # noqa: E402
from app.routes import lifecycle_routes  # noqa: E402

# User Manager v1 routes
from app.user_manager.routes import setup_routes as um_setup_routes  # noqa: E402
from app.user_manager.routes import auth_routes as um_auth_routes    # noqa: E402
from app.user_manager.routes import account_routes as um_account_routes  # noqa: E402
from app.user_manager.routes import storage_routes as um_storage_routes  # noqa: E402
from app.user_manager.routes import workspace_member_routes as um_ws_member_routes  # noqa: E402
from app.user_manager.routes import invite_routes as um_invite_routes  # noqa: E402
from app.user_manager.routes import entry_point_routes as um_entry_point_routes  # noqa: E402

# AI Gateway routes
from app.ai_gateway.routes import (  # noqa: E402
    provider_router as ai_gateway_provider_router,
    mcp_router as ai_gateway_mcp_router,
    proxy_router as ai_gateway_proxy_router,
    log_router as ai_gateway_log_router,
    endpoint_router as ai_gateway_endpoint_router,
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """App lifespan context.

    Platform infrastructure (postgres, rustfs, airflow, EG, ...) is managed
    by the `compassx` CLI (Platform Manager) — NOT here. The backend only:
    1. wires the platform DI container (registry, runtime manager)
    2. waits for required platform services to be healthy
    3. runs its own DB migrations / seeding / workers
    """
    # ── Platform container (DI) ──────────────────────────────────────────
    from compassx.container import PlatformContainer
    from compassx.models import HealthCheckFailedError

    container = PlatformContainer()
    app.state.platform = container
    try:
        # The backend cannot answer its own health endpoint until lifespan
        # startup completes. Waiting on itself creates a guaranteed timeout.
        mode = container.deployment_mode
        required = [
            service
            for service in container.profile.required_healthy
            if service != "backend" and mode.includes(service)
        ]
        if required:
            timeout = float(os.environ.get("COMPASSX_STARTUP_TIMEOUT", "5"))
            await container.health_checker.wait_until_healthy(
                required, timeout=timeout
            )
            logger.info("Platform services healthy: %s", ", ".join(required))
    except HealthCheckFailedError as exc:
        # Fail loud with root causes but keep serving so /health can report it.
            logger.error("Platform not healthy at startup:\n%s", exc)

    # Create account schema before first boot. A clean database has no
    # accounts table until create_all runs, and catalog embeddings need
    # the vector_db schema.
    try:
        from app.database import account_engine, system_engine, AccountBase, SystemBase
        from sqlalchemy import text as _schema_text
        if account_engine is not None:
            with account_engine.connect() as _conn:
                _conn.execute(_schema_text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))
                _conn.execute(_schema_text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
                _conn.execute(_schema_text("CREATE EXTENSION IF NOT EXISTS vector"))
                _conn.execute(_schema_text("CREATE SCHEMA IF NOT EXISTS vector_db"))
                _conn.commit()
            AccountBase.metadata.create_all(bind=account_engine, checkfirst=True)
            logger.info("Account schema verified/created")
        if system_engine is not None:
            import compassx.runtime.db_models  # noqa: F401
            with system_engine.connect() as _conn:
                for _schema in ["query", "compute", "ai", "jobs", "agentx"]:
                    _conn.execute(_schema_text(f"CREATE SCHEMA IF NOT EXISTS {_schema}"))
                _conn.commit()
            SystemBase.metadata.create_all(bind=system_engine, checkfirst=True)
            logger.info("System schema verified/created")
    except Exception as _schema_err:
        logger.exception("Schema bootstrap failed: %s", _schema_err)
        raise

    # Auto-run workspace migrations then first boot setup
    from app.workspace.startup import run_workspace_startup
    try:
        run_workspace_startup()
    except Exception as exc:
        logger.error("Workspace startup/migrations failed (non-fatal): %s", exc)

    # Default compute and SQL warehouse bootstrap per workspace (business concern — stays in the backend).
    async def _bootstrap_default_resources() -> None:
        try:
            from app.database import SystemSessionLocal, AccountSessionLocal, is_system_db_available, is_account_db_available
            from compute.resource_service import ComputeResourceService
            from app.compute.services.workspace_defaults import ensure_workspace_default_resources
            from compassx.runtime.repository import SqlRuntimeRepository
            from app.workspace.models import Workspace

            if is_system_db_available() and SystemSessionLocal is not None:
                def _bootstrap() -> None:
                    db = SystemSessionLocal()
                    try:
                        repository = SqlRuntimeRepository(SystemSessionLocal)
                        runtime_manager = container.build_runtime_manager(repository)
                        app.state.runtime_manager = runtime_manager
                        from app.jobs.execution_service import recover_orphaned_executions
                        recovered = recover_orphaned_executions(runtime_manager)
                        if recovered:
                            logger.warning(
                                "Recovered %s orphaned Jobs executions after restart",
                                recovered,
                            )
                        service = ComputeResourceService(db, runtime_manager=runtime_manager)
                        service.reconcile_runtime_states()

                        # Ensure defaults across all existing workspaces
                        workspaces = []
                        if is_account_db_available() and AccountSessionLocal is not None:
                            adb = AccountSessionLocal()
                            try:
                                workspaces = adb.query(Workspace).all()
                            except Exception as ws_q_err:
                                logger.debug("Could not query workspaces during resource bootstrap: %s", ws_q_err)
                            finally:
                                adb.close()

                        if workspaces:
                            for ws in workspaces:
                                ensure_workspace_default_resources(
                                    db,
                                    workspace_id=ws.id,
                                    created_by="system",
                                    user_id=ws.created_by or "default",
                                    runtime_manager=runtime_manager,
                                )
                        else:
                            # Only bootstrap unscoped fallback if no workspaces exist in the system
                            ensure_workspace_default_resources(
                                db,
                                workspace_id=None,
                                created_by="system",
                                user_id="default",
                                runtime_manager=runtime_manager,
                            )
                    finally:
                        db.close()

                await asyncio.get_event_loop().run_in_executor(None, _bootstrap)
        except Exception as exc:
            logger.error("Default resource bootstrap failed (non-fatal): %s", exc)

    asyncio.create_task(_bootstrap_default_resources())

    # ── User Manager v1: auto-create tables + seed ───────────────────────────
    try:
        from app.database import account_engine, system_engine, AccountBase, SystemBase
        from sqlalchemy import text as _text

        if account_engine is not None:
            with account_engine.connect() as _conn:
                for _enum_sql in [
                    "DO $$ BEGIN CREATE TYPE um_user_status AS ENUM ('invited','active','suspended','deactivated'); EXCEPTION WHEN duplicate_object THEN null; END $$;",
                    "DO $$ BEGIN CREATE TYPE um_auth_provider AS ENUM ('local','sso'); EXCEPTION WHEN duplicate_object THEN null; END $$;",
                    "DO $$ BEGIN CREATE TYPE um_principal_type AS ENUM ('user','group'); EXCEPTION WHEN duplicate_object THEN null; END $$;",
                    "DO $$ BEGIN CREATE TYPE um_invite_target_scope AS ENUM ('account','workspace'); EXCEPTION WHEN duplicate_object THEN null; END $$;",
                    "DO $$ BEGIN CREATE TYPE um_invite_status AS ENUM ('pending','accepted','expired','revoked'); EXCEPTION WHEN duplicate_object THEN null; END $$;",
                ]:
                    _conn.execute(_text(_enum_sql))
                _conn.execute(_text("CREATE SCHEMA IF NOT EXISTS vector_db"))
                _conn.commit()
            AccountBase.metadata.create_all(bind=account_engine, checkfirst=True)
            try:
                with account_engine.connect() as _conn:
                    for _col in ["schema_id", "catalog_name", "schema_name"]:
                        try:
                            _conn.execute(_text(f"ALTER TABLE catalog_v2_connections ALTER COLUMN {_col} DROP NOT NULL;"))
                        except Exception:
                            pass
                    _is_gen = _conn.execute(_text("""
                        SELECT is_generated FROM information_schema.columns 
                        WHERE table_name = 'catalog_v2_connections' AND column_name = 'full_name'
                    """)).scalar()
                    if _is_gen and str(_is_gen).upper() in ("ALWAYS", "YES", "TRUE"):
                        _conn.execute(_text("ALTER TABLE catalog_v2_connections DROP COLUMN full_name;"))
                        _conn.execute(_text("ALTER TABLE catalog_v2_connections ADD COLUMN full_name VARCHAR(765);"))
                        _conn.execute(_text("UPDATE catalog_v2_connections SET full_name = COALESCE(catalog_name || '.' || schema_name || '.' || name, name);"))
                    
                    # Ensure current_version column exists on catalog_queries
                    _has_col = _conn.execute(_text("""
                        SELECT 1 FROM information_schema.columns 
                        WHERE table_name = 'catalog_queries' AND column_name = 'current_version'
                    """)).scalar()
                    if not _has_col:
                        _conn.execute(_text("ALTER TABLE catalog_queries ADD COLUMN current_version INTEGER NOT NULL DEFAULT 1;"))
                        logger.info("Auto-migrated catalog_queries: added current_version column")

                    # Ensure settings column exists on accounts
                    _conn.execute(_text("ALTER TABLE accounts ADD COLUMN IF NOT EXISTS settings JSONB DEFAULT '{}'::jsonb;"))

                    # Ensure AI Gateway account tables and columns exist
                    _conn.execute(_text("""
                        CREATE TABLE IF NOT EXISTS ai_providers (
                            id SERIAL PRIMARY KEY,
                            workspace_id UUID,
                            catalog_name VARCHAR(255),
                            schema_name VARCHAR(255),
                            name VARCHAR(100) NOT NULL,
                            provider_type VARCHAR(50) NOT NULL,
                            api_key_enc TEXT,
                            base_url TEXT,
                            config JSONB DEFAULT '{}'::jsonb,
                            is_active BOOLEAN NOT NULL DEFAULT TRUE,
                            created_by VARCHAR(255) DEFAULT 'system',
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        );
                    """))
                    _conn.execute(_text("ALTER TABLE ai_providers ADD COLUMN IF NOT EXISTS catalog_name VARCHAR(255);"))
                    _conn.execute(_text("ALTER TABLE ai_providers ADD COLUMN IF NOT EXISTS schema_name VARCHAR(255);"))
                    _conn.execute(_text("ALTER TABLE ai_providers ADD COLUMN IF NOT EXISTS api_key_enc TEXT;"))
                    _conn.execute(_text("ALTER TABLE ai_providers ADD COLUMN IF NOT EXISTS secret_ref VARCHAR(800);"))
                    _conn.execute(_text("""
                        CREATE TABLE IF NOT EXISTS catalog_v2_secrets (
                            id VARCHAR(36) PRIMARY KEY,
                            schema_id VARCHAR(36) NOT NULL REFERENCES catalog_v2_schemas(id) ON DELETE CASCADE,
                            name VARCHAR(255) NOT NULL,
                            value_enc TEXT NOT NULL,
                            comment TEXT,
                            expires_at DATE,
                            created_by VARCHAR(255) NOT NULL,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            CONSTRAINT uq_catalog_v2_secret_name UNIQUE (schema_id, name)
                        );
                    """))
                    _conn.execute(_text("""
                        CREATE TABLE IF NOT EXISTS catalog_secret_bindings (
                            id VARCHAR(36) PRIMARY KEY,
                            secret_id VARCHAR(36) NOT NULL REFERENCES catalog_v2_secrets(id) ON DELETE CASCADE,
                            consumer_type VARCHAR(32) NOT NULL,
                            consumer_id VARCHAR(64) NOT NULL,
                            workspace_id VARCHAR(64) NOT NULL,
                            created_by VARCHAR(255) NOT NULL,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            CONSTRAINT uq_catalog_secret_binding_consumer UNIQUE (secret_id, consumer_type, consumer_id)
                        );
                    """))
                    _conn.execute(_text("ALTER TABLE catalog_v2_secrets ADD COLUMN IF NOT EXISTS expires_at DATE;"))
                    _conn.execute(_text("ALTER TABLE ai_providers ADD COLUMN IF NOT EXISTS base_url TEXT;"))
                    _conn.execute(_text("ALTER TABLE ai_providers ADD COLUMN IF NOT EXISTS config JSONB DEFAULT '{}'::jsonb;"))
                    _conn.execute(_text("ALTER TABLE ai_providers ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;"))
                    _conn.execute(_text("ALTER TABLE ai_providers ADD COLUMN IF NOT EXISTS created_by VARCHAR(255) DEFAULT 'system';"))
                    try:
                        _conn.execute(_text("ALTER TABLE ai_providers ALTER COLUMN provider_type TYPE VARCHAR(50) USING provider_type::varchar;"))
                    except Exception:
                        pass

                    _conn.execute(_text("""
                        CREATE TABLE IF NOT EXISTS ai_model_endpoints (
                            id SERIAL PRIMARY KEY,
                            workspace_id UUID,
                            name VARCHAR(100) NOT NULL,
                            provider_id INTEGER NOT NULL REFERENCES ai_providers(id) ON DELETE CASCADE,
                            upstream_model_name VARCHAR(100) NOT NULL,
                            fallback_endpoint_ids INTEGER[] DEFAULT '{}',
                            timeout_s INTEGER NOT NULL DEFAULT 120,
                            max_tokens INTEGER NOT NULL DEFAULT 8192,
                            temperature_default NUMERIC(3, 2) DEFAULT 0.7,
                            rate_limit_rpm INTEGER,
                            rate_limit_tpm INTEGER,
                            input_cost_per_1k_tokens NUMERIC(10, 4),
                            output_cost_per_1k_tokens NUMERIC(10, 4),
                            cost_currency VARCHAR(10) DEFAULT 'USD',
                            use_for_embedding BOOLEAN NOT NULL DEFAULT FALSE,
                            is_default BOOLEAN NOT NULL DEFAULT FALSE,
                            guardrail_config JSONB DEFAULT '{}'::jsonb,
                            is_active BOOLEAN NOT NULL DEFAULT TRUE,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        );
                    """))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS fallback_endpoint_ids INTEGER[] DEFAULT '{}';"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS timeout_s INTEGER NOT NULL DEFAULT 120;"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS max_tokens INTEGER NOT NULL DEFAULT 8192;"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS temperature_default NUMERIC(3, 2) DEFAULT 0.7;"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS rate_limit_rpm INTEGER;"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS rate_limit_tpm INTEGER;"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS input_cost_per_1k_tokens NUMERIC(10, 4);"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS output_cost_per_1k_tokens NUMERIC(10, 4);"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS cost_currency VARCHAR(10) DEFAULT 'USD';"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS use_for_embedding BOOLEAN NOT NULL DEFAULT FALSE;"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS is_default BOOLEAN NOT NULL DEFAULT FALSE;"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS guardrail_config JSONB DEFAULT '{}'::jsonb;"))
                    _conn.execute(_text("ALTER TABLE ai_model_endpoints ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;"))

                    _conn.execute(_text("""
                        CREATE TABLE IF NOT EXISTS mcp_servers (
                            id SERIAL PRIMARY KEY,
                            workspace_id UUID,
                            name VARCHAR(100) NOT NULL,
                            description TEXT,
                            server_type VARCHAR(50) NOT NULL DEFAULT 'native',
                            endpoint_url TEXT,
                            auth_config_enc TEXT,
                            command TEXT,
                            env_vars_enc TEXT,
                            is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                            cached_tools JSONB DEFAULT '[]'::jsonb,
                            last_synced_at TIMESTAMPTZ,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        );
                    """))
                    try:
                        _conn.execute(_text("ALTER TABLE mcp_servers ALTER COLUMN server_type TYPE VARCHAR(50) USING server_type::varchar;"))
                        _conn.execute(_text("ALTER TABLE mcp_servers ADD COLUMN IF NOT EXISTS catalog_name VARCHAR(255);"))
                        _conn.execute(_text("ALTER TABLE mcp_servers ADD COLUMN IF NOT EXISTS schema_name VARCHAR(255);"))
                        _conn.execute(_text("ALTER TABLE mcp_servers ADD COLUMN IF NOT EXISTS created_by VARCHAR(255) DEFAULT 'system';"))
                    except Exception:
                        pass

                    _conn.commit()
            except Exception as _conn_tbl_err:
                logger.debug("catalog schema migration check non-fatal: %s", _conn_tbl_err)
            logger.info("User Manager & AI Gateway: account_db tables verified/created")

        if system_engine is not None:
            with system_engine.connect() as _conn:
                for _schema in ["query", "compute", "ai", "jobs", "agentx"]:
                    _conn.execute(_text(f"CREATE SCHEMA IF NOT EXISTS {_schema};"))
                _conn.execute(_text(
                    "DO $$ BEGIN CREATE TYPE um_principal_type_sys AS ENUM ('user','group'); EXCEPTION WHEN duplicate_object THEN null; END $$;"
                ))
                _conn.commit()
            SystemBase.metadata.create_all(bind=system_engine, checkfirst=True)
            try:
                with system_engine.connect() as _conn:
                    _conn.execute(_text(
                        "ALTER TABLE apps.portal_configs ADD COLUMN IF NOT EXISTS settings JSONB DEFAULT '{}'::jsonb;"
                    ))
                    _conn.execute(_text(
                        "ALTER TABLE apps.apps ADD COLUMN IF NOT EXISTS git_secret_ref VARCHAR(800);"
                    ))
                    _conn.commit()
            except Exception as _portal_mig_err:
                logger.debug("portal settings column check non-fatal: %s", _portal_mig_err)
            try:
                with system_engine.connect() as _conn:
                    _conn.execute(_text("""
                        ALTER TABLE um_object_grants ADD COLUMN IF NOT EXISTS securable_type VARCHAR(32) DEFAULT 'workspace';
                        ALTER TABLE um_object_grants ALTER COLUMN securable_type DROP DEFAULT;
                        ALTER TABLE um_object_grants ADD COLUMN IF NOT EXISTS privilege VARCHAR(32);
                        ALTER TABLE um_object_grants ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;
                        ALTER TABLE um_object_grants ALTER COLUMN object_role_id DROP NOT NULL;
                        ALTER TABLE um_object_grants ALTER COLUMN principal_type TYPE VARCHAR(20) USING principal_type::varchar;
                        
                        DO $$ BEGIN
                            IF NOT EXISTS (
                                SELECT 1 FROM pg_constraint WHERE conname = 'uq_um_object_grants_identity'
                            ) THEN
                                ALTER TABLE um_object_grants ADD CONSTRAINT uq_um_object_grants_identity 
                                UNIQUE (workspace_id, principal_id, securable_type, catalog_name, schema_name, asset_name, privilege);
                            END IF;
                        END $$;
                        
                        CREATE INDEX IF NOT EXISTS ix_um_object_grants_principal ON um_object_grants (workspace_id, principal_id);
                        CREATE INDEX IF NOT EXISTS ix_um_object_grants_securable ON um_object_grants (workspace_id, catalog_name, schema_name, asset_name);
                    """))
                    _conn.commit()
            except Exception as _gov_mig_err:
                logger.debug("governance schema migration check non-fatal: %s", _gov_mig_err)
            
            # Ensure Agent Runtime table and indexes exist in system_db
            try:
                with system_engine.connect() as _conn:
                    _conn.execute(_text("""
                        CREATE TABLE IF NOT EXISTS agent_runtime_sessions (
                            id VARCHAR(64) PRIMARY KEY,
                            workspace_id VARCHAR(64),
                            title VARCHAR(255) NOT NULL DEFAULT 'Agent Session',
                            agent_type VARCHAR(64) NOT NULL DEFAULT 'antigravity',
                            sandbox_id VARCHAR(128) NOT NULL,
                            status VARCHAR(32) NOT NULL DEFAULT 'active',
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            messages JSONB NOT NULL DEFAULT '[]'::jsonb
                        );
                        CREATE INDEX IF NOT EXISTS ix_agent_runtime_sessions_workspace_id ON agent_runtime_sessions (workspace_id);
                        CREATE INDEX IF NOT EXISTS ix_agent_runtime_sessions_sandbox_id ON agent_runtime_sessions (sandbox_id);
                        ALTER TABLE agent_runtime_sessions ADD COLUMN IF NOT EXISTS project_id VARCHAR(64);
                        ALTER TABLE agent_runtime_sessions ADD COLUMN IF NOT EXISTS llm_model VARCHAR(255);
                        ALTER TABLE agent_runtime_sessions ADD COLUMN IF NOT EXISTS nova_chat_session_id INTEGER;
                        ALTER TABLE agent_runtime_sessions ADD COLUMN IF NOT EXISTS app_id VARCHAR(64);
                        ALTER TABLE agent_runtime_sessions ADD COLUMN IF NOT EXISTS intent VARCHAR(32);
                        ALTER TABLE agent_runtime_sessions ADD COLUMN IF NOT EXISTS preview_url VARCHAR(512);
                        CREATE INDEX IF NOT EXISTS ix_agent_runtime_sessions_project_id ON agent_runtime_sessions (project_id);
                        CREATE TABLE IF NOT EXISTS agent_runtime_projects (
                            id VARCHAR(64) PRIMARY KEY,
                            workspace_id VARCHAR(64),
                            name VARCHAR(255) NOT NULL,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        );
                        CREATE INDEX IF NOT EXISTS ix_agent_runtime_projects_workspace_id ON agent_runtime_projects (workspace_id);
                        CREATE TABLE IF NOT EXISTS agent_runtime_tasks (
                            id VARCHAR(64) PRIMARY KEY,
                            workspace_id VARCHAR(64),
                            project_id VARCHAR(64),
                            title VARCHAR(255) NOT NULL,
                            brief TEXT NOT NULL DEFAULT '',
                            stage VARCHAR(32) NOT NULL DEFAULT 'draft',
                            waiting_reason TEXT NOT NULL DEFAULT '',
                            start_error TEXT NOT NULL DEFAULT '',
                            source_session_id VARCHAR(64),
                            session_id VARCHAR(64),
                            agent_type VARCHAR(64) NOT NULL DEFAULT 'nova',
                            llm_model VARCHAR(255),
                            events JSONB NOT NULL DEFAULT '[]'::jsonb,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        );
                        CREATE INDEX IF NOT EXISTS ix_agent_runtime_tasks_workspace_id ON agent_runtime_tasks (workspace_id);
                        CREATE INDEX IF NOT EXISTS ix_agent_runtime_tasks_project_id ON agent_runtime_tasks (project_id);
                        CREATE INDEX IF NOT EXISTS ix_agent_runtime_tasks_stage ON agent_runtime_tasks (stage);
                        CREATE INDEX IF NOT EXISTS ix_agent_runtime_tasks_session_id ON agent_runtime_tasks (session_id);
                    """))
                    _conn.commit()
            except Exception as _ars_err:
                logger.debug("agent_runtime_sessions schema check non-fatal: %s", _ars_err)

            logger.info("User Manager & Governance: system_db tables verified/created")


        if account_engine is not None and system_engine is not None:
            from app.database import AccountSessionLocal, SystemSessionLocal
            from app.user_manager.seed import run_all_seeds
            from app.config import settings as _settings
            if _settings.SKIP_DB_INIT:
                logger.info("User Manager startup skipped (SKIP_DB_INIT=True)")
            elif AccountSessionLocal and SystemSessionLocal:
                _adb = AccountSessionLocal()
                _sdb = SystemSessionLocal()
                try:
                    run_all_seeds(_adb, _sdb)
                except Exception as _seed_err:
                    logger.warning("User Manager seed warning: %s", _seed_err)
                finally:
                    _adb.close()
                    _sdb.close()
    except Exception as _um_err:
        logger.warning("User Manager startup warning (non-fatal): %s", _um_err)

    # Initialize Ontology & Knowledge Graph tables and default seed
    try:
        from app.database import AccountBase, account_engine, AccountSessionLocal
        from app.ontology.services import OntologyService
        from app.config import settings as _settings
        if not _settings.SKIP_DB_INIT and account_engine is not None and AccountSessionLocal is not None:
            AccountBase.metadata.create_all(bind=account_engine, tables=[
                ontology_models.OntologyType.__table__,
                ontology_models.OntologyTypeRelation.__table__,
                ontology_models.OntologyGraph.__table__,
                ontology_models.OntologyNode.__table__,
                ontology_models.OntologyEdge.__table__,
                ontology_models.OntologySnippet.__table__,
                ontology_models.OntologyAssetOpen.__table__,
                ontology_context_models.OntologyDomain.__table__,
                ontology_context_models.OntologyDomainAsset.__table__,
                ontology_context_models.OntologyPage.__table__,
                ontology_context_models.OntologyPageAsset.__table__,
                ontology_context_models.OntologyGrant.__table__,
                ontology_context_models.OntologyCertification.__table__,
                ontology_context_models.OntologyMetricView.__table__,
                ontology_context_models.OntologyFeedback.__table__,
            ])
            _ont_db = AccountSessionLocal()
            try:
                OntologyService.ensure_default_seed(_ont_db)
                logger.info("Ontology tables and default seed verified/created")
            finally:
                _ont_db.close()
    except Exception as _ont_init_err:
        logger.warning("Ontology startup warning (non-fatal): %s", _ont_init_err)

    # Start catalog embedding worker (daemon thread — exits with the process)
    try:
        from app.catalog.embedding_worker import start_embedding_worker
        from app.database import AccountSessionLocal
        from app.config import settings as _settings
        if _settings.SKIP_DB_INIT:
            logger.info("Catalog embedding worker skipped (SKIP_DB_INIT=True)")
        elif AccountSessionLocal is not None:
            start_embedding_worker(AccountSessionLocal)
        else:
            logger.warning("Account DB not available — catalog embedding worker not started")
    except Exception as _worker_err:
        logger.warning("Could not start catalog embedding worker: %s", _worker_err)

    try:
        from app.ontology.snippets.worker import start_ontology_snippet_worker
        from app.database import AccountSessionLocal
        from app.config import settings as _settings
        if _settings.SKIP_DB_INIT:
            logger.info("Ontology snippet worker skipped (SKIP_DB_INIT=True)")
        elif AccountSessionLocal is not None:
            start_ontology_snippet_worker(AccountSessionLocal)
        else:
            logger.warning("Account DB not available — ontology snippet worker not started")
    except Exception as _snippet_worker_err:
        logger.warning("Could not start ontology snippet worker: %s", _snippet_worker_err)

    async def _jobs_reconciliation_loop() -> None:
        from app.jobs.reconciliation import reconcile_airflow_runs
        from services.airflow.client import AirflowSchedulerGateway

        gateway = AirflowSchedulerGateway()
        app.state.scheduler_gateway = gateway
        while True:
            try:
                await asyncio.get_event_loop().run_in_executor(
                    None, reconcile_airflow_runs, gateway
                )
            except Exception:
                logger.warning("Jobs reconciliation cycle failed", exc_info=True)
            await asyncio.sleep(120)

    # Start Sandbox Reaper service (scales idle dev pods to zero, reaps stale sandboxes)
    from app.services.sandbox_reaper_service import sandbox_reaper_service
    await sandbox_reaper_service.start()

    jobs_reconciliation_task = None
    if container.deployment_mode.includes("airflow"):
        jobs_reconciliation_task = asyncio.create_task(_jobs_reconciliation_loop())
    else:
        logger.info(
            "Airflow reconciliation skipped; airflow is not in mode '%s'",
            container.deployment_mode.name,
        )

    try:
        from app.agentx.worker import start_worker
        start_worker(app)
    except Exception as _agentx_worker_err:
        logger.warning("Could not start AgentX worker: %s", _agentx_worker_err)

    try:
        yield
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    finally:
        try:
            from app.agentx.worker import stop_worker
            await stop_worker(app)
        except Exception:
            pass
        try:
            await sandbox_reaper_service.shutdown()
        except Exception:
            pass
        if jobs_reconciliation_task is not None:
            jobs_reconciliation_task.cancel()
            try:
                await jobs_reconciliation_task
            except (asyncio.CancelledError, Exception):
                pass


app = FastAPI(
    lifespan=lifespan,
    title="CompassX API",
    description="CompassX Platform API",
    version="0.18.7",
    docs_url="/api/swagger/docs",
    openapi_url="/api/swagger.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=".*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Workspace slug resolution middleware (must run after CORS)
from app.workspace.middleware import WorkspaceMiddleware  # noqa: E402
app.add_middleware(WorkspaceMiddleware)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled API error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected server error occurred."},
    )


@app.middleware("http")
async def db_error_handler(request: Request, call_next):
    """Catch database errors and return 503 Service Unavailable."""
    try:
        return await call_next(request)
    except RuntimeError as e:
        if "database not available" in str(e).lower():
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "Database service temporarily unavailable. This feature requires database connectivity."
                }
            )
        raise
    except OperationalError as e:
        logging.getLogger(__name__).error("Database operational error: %s", e)
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Database service temporarily unavailable. Please try again later."
            }
        )

app.include_router(data_catalog_routes.router)
app.include_router(catalog_routes.router)
from app.catalog.metric_views.routes import router as metric_view_routes
from app.catalog.metric_views.internal import router as metric_view_internal_routes
from app.catalog.pages.routes import router as catalog_page_routes
from app.sql_warehouse.internal_cube import router as cube_source_routes
app.include_router(metric_view_routes)
app.include_router(metric_view_internal_routes)
app.include_router(catalog_page_routes)
app.include_router(cube_source_routes)
from app.catalog.registered_models.routes import router as registered_model_routes
app.include_router(registered_model_routes)
app.include_router(storage_router_module.router)

app.include_router(db_connection_routes.router)
app.include_router(git_connection_routes.router)
app.include_router(agent_routes.router)
app.include_router(agent_context_routes.router)
app.include_router(skill_routes.router)
app.include_router(chat_routes.router)
from app.ask.routes import router as ask_routes
app.include_router(ask_routes)
app.include_router(stream_routes.router)
app.include_router(llm_call_routes.router)
app.include_router(budget_routes.router)
app.include_router(document_routes.router)
app.include_router(artifact_routes.router)
app.include_router(external_connection_routes.router)
app.include_router(catalog_tool_routes.router)
app.include_router(agent_tool_routes.router)
app.include_router(catalog_connection_routes.router)

# AI Gateway routers
app.include_router(ai_gateway_provider_router)
app.include_router(ai_gateway_mcp_router)
app.include_router(ai_gateway_proxy_router)
app.include_router(ai_gateway_log_router)
app.include_router(ai_gateway_endpoint_router)

app.include_router(notebook_routes.router)
app.include_router(jupyter_proxy.router)
app.include_router(dashboard_routes.router)
app.include_router(monitoring_routes.router)
app.include_router(sql_warehouse_routes.router)
app.include_router(internal_metrics_router)
app.include_router(app_routes.router)
app.include_router(app_task_routes.router)
app.include_router(portal_routes.router)
app.include_router(lifecycle_routes.router)

# Workspace / account / auth routes (legacy - kept for backward compat)
app.include_router(workspace_auth_routes.router)
app.include_router(workspace_account_routes.router)
app.include_router(workspace_account_routes.router, prefix="/api/v1")
app.include_router(workspace_ws_routes.router)

# User Manager v1 routes
app.include_router(um_setup_routes.router)
app.include_router(um_auth_routes.router)
app.include_router(um_account_routes.router)
app.include_router(um_storage_routes.router)
app.include_router(um_ws_member_routes.router)
app.include_router(um_invite_routes.router)
app.include_router(um_entry_point_routes.router)

# User Manager v1 routes now include the /api/um prefix directly so they
# match the rest of the API surface.

# Governance — grants, ownership, and effective-permission inspection.
from app.governance import routes as governance_routes  # noqa: E402
app.include_router(governance_routes.router)

from app.compute.routes.router import router as compute_router  # noqa: E402
app.include_router(compute_router, prefix="/api/v1/compute")

from app.jobs.routes import router as jobs_router, run_router as job_runs_router, webhook_router as airflow_webhook_router  # noqa: E402
from app.jobs.execution_routes import execution_router as job_execution_router, internal_router as jobs_internal_router  # noqa: E402
app.include_router(jobs_router)
app.include_router(job_runs_router)
app.include_router(airflow_webhook_router)
app.include_router(job_execution_router)
app.include_router(jobs_internal_router)

from app.ingestion.routes import router as ingestion_router  # noqa: E402
app.include_router(ingestion_router)

from app.ontology.routes import router as ontology_router  # noqa: E402
app.include_router(ontology_router)
from app.ontology.context.routes import router as ontology_context_router  # noqa: E402
app.include_router(ontology_context_router)

from services.enterprise_gateway.router import router as eg_router  # noqa: E402
from services.airflow.router import router as airflow_router  # noqa: E402
from services.jupyter_server.router import router as js_router  # noqa: E402
from services.omnigent.router import router as omnigent_router  # noqa: E402
from app.platform_mode import require_deployed  # noqa: E402

app.include_router(
    eg_router,
    prefix="/api/v1/services/enterprise-gateway",
    dependencies=[Depends(require_deployed("enterprise-gateway"))],
)
app.include_router(
    airflow_router,
    prefix="/api/v1/services/airflow",
    dependencies=[Depends(require_deployed("airflow"))],
)
app.include_router(
    js_router,
    prefix="/api/v1/services/jupyter-server",
    dependencies=[Depends(require_deployed("jupyter-server"))],
)
app.include_router(
    omnigent_router,
    prefix="/api/v1/services/omnigent",
    dependencies=[Depends(require_deployed("omnigent-server"))],
)

from app.sandbox.routes import router as sandbox_router  # noqa: E402
app.include_router(sandbox_router, prefix="/api/v1")
app.include_router(sandbox_router, prefix="/api/v1/compute")

from app.agent_runtime.routes import router as agent_runtime_router  # noqa: E402
app.include_router(agent_runtime_router, prefix="/api/v1")

from app.voice.routes import router as voice_router  # noqa: E402
app.include_router(voice_router)

from app.agentx.routes import router as agentx_router  # noqa: E402
app.include_router(agentx_router)




@app.get("/")
async def read_root():
    return {"service": "CompassX API", "status": "running"}


@app.get("/healthcheck")
async def health():
    return {"status": "ok"}

