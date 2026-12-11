# Catalog secrets implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Store a secret once as `catalog.schema.name` and let an app, an AI provider, or an MCP server use it by a binding, without the API ever returning the value.

**Architecture:** The secret and its bindings live in the account database. Human actions use the existing governance guard (`CREATE` to make one, `MANAGE` to change or attach it, `BROWSE` to list it). Decrypt happens only in `resolve_for_consumer`, which checks the binding row and does not call `PermissionSet.can`. Apps keep `git_secret_ref`. Providers keep `secret_ref`. MCP header and env values may contain `{{secrets/catalog.schema.name}}`.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Fernet via `app.services.encryption`, React catalog and gateway pages.

---

### Task 1: Secret core

**Files:**
- Create: `backend/app/catalog/secrets/errors.py`
- Create: `backend/app/catalog/secrets/reference.py`
- Create: `backend/app/catalog/secrets/models` via `backend/app/catalog/models.py`
- Create: `backend/app/catalog/secrets/service.py`
- Create: `backend/app/catalog/secrets/resolve.py`
- Create: `backend/app/catalog/secrets/routes.py`
- Modify: `backend/app/governance/privileges.py`
- Modify: `backend/app/governance/securable.py`
- Test: `backend/tests/unit/test_catalog_secrets.py`

- [ ] Add `SecurableType.SECRET` with privileges `BROWSE` and `MANAGE`.
- [ ] Encrypt with `encrypt_field`. Reject an empty value and a value over 65536 bytes.
- [ ] Accept `catalog.schema.name` and `{{secrets/catalog.schema.name}}`.
- [ ] `resolve_for_consumer` returns plaintext only when the binding matches. It does not call `PermissionSet.can`.
- [ ] Routes never include `value` or `value_enc`.

### Task 2: Apps

**Files:**
- Modify: `backend/app/models/app.py`
- Modify: `backend/app/schemas/apps.py`
- Modify: `backend/app/apps/record/application/create_app.py`
- Modify: `backend/app/apps/record/application/update_app.py`
- Modify: `backend/app/apps/record/prelude.py`
- Create: `backend/app/catalog/secrets/git_token.py`
- Modify the git token readers in agent runtime, the Kubernetes driver, the app runner, the dev service, and the dev prelude.

- [ ] `git_token_for_app` uses the binding when `git_secret_ref` is set and does not fall back to `git_pat_enc`.
- [ ] A missing binding raises `The catalog secret for this app is missing or not bound.`

### Task 3: AI Gateway

**Files:**
- Modify provider model, schemas, create, update, both response builders, `gateway_service.get_provider_credentials`, `ping_provider`, `gateway_llm.connection_from_gateway_model`, `embedding_service`, and `omnigent_dev_service.get_llm_env_vars`.
- Modify MCP create, update, manager, proxy, and omnigent sync.

- [ ] `provider_api_key` is the only reader of `ai_providers.secret_ref` and `ai_providers.api_key_enc`.
- [ ] A reference sent as `api_key` is rejected with `Expected catalog.schema.secret`.
- [ ] MCP stores the reference and resolves it when the outbound map is built.

### Task 4: UI

- [ ] Schema page gains a Secrets tab with create and rotate.
- [ ] App create and app detail can save a catalog secret reference.
- [ ] AI Gateway Secret Scope sends `secret_ref` or a `{{secrets/catalog.schema.name}}` header value.
