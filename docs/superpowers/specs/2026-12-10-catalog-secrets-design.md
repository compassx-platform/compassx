# Catalog secrets

Date: 2026-12-10

A secret is a catalog object named `catalog.schema.name`. The value is written once, encrypted, and never returned by an API. An app, an AI provider, or an MCP server uses it by name. The server decrypts the value only when a binding row ties that consumer to that secret.

This slice covers the secret, Apps git credentials, and AI Gateway provider keys and MCP credentials. Git connections, ingestion connection secrets, notebooks, jobs, and agent tools stay on their current storage.

## Decisions

- The value is resolved when the app clones or the gateway calls out. Changing the secret changes the next use. The app and the provider do not keep a copy.
- People who run an app or call a model do not need a grant on the secret, and they never see the value.
- A catalog `SELECT` grant, a schema `EDIT` grant, and an app `catalog:read` scope do not decrypt a secret. Decrypt does not call `PermissionSet.can`.
- Binding is an explicit row. It is not a row in `um_object_grants`, because an app id is not a principal UUID.
- A pasted token remains valid until that app, provider, or MCP server is switched to a catalog secret.
- Account admins and workspace admins may create, rotate, delete, and bind secrets through the existing governance short-circuit. The read API still omits the value for them.

## Secret object

The secret lives in a schema, addressed like a volume. Add `SecurableType.SECRET = "secret"` to the catalog-path securables, with `Securable.secret(catalog, schema, name)`.

Applicable privileges on a secret are `BROWSE` and `MANAGE` only. `CREATE` stays on the schema and is what allows a new secret. `SELECT`, `MODIFY`, `EXECUTE`, and `EDIT` cannot be granted on a secret.

Storage is the account database, next to the other catalog tables.

`catalog_v2_secrets`

- `id` string primary key
- `schema_id` foreign key to `catalog_v2_schemas`, cascade delete
- `name` string, unique with `schema_id`
- `value_enc` text, Fernet token from `encrypt_field` in `app.services.encryption` (`catalog_fernet_key`)
- `comment` text, optional
- `created_by`, `created_at`, `updated_at`

The name is 1–255 characters, starts with a letter or underscore, and then contains only letters, digits, and underscores. It contains no dot and no slash, so a three-part reference stays unambiguous.

The value is required, must not be empty or whitespace, and must be at most 65536 bytes of UTF-8 before encryption. The encrypted token is the only stored form.

On create, the caller becomes the owner through `assign_owner` in `app.governance.service`, for the workspace of the request. There is no expiration field in this slice.

## Access

Create requires `CREATE` on the schema and `USE` on the catalog and the schema. The catalog must be available to the request workspace: `all_workspaces` is true, or a `CatalogWorkspaceBinding` exists for that workspace.

List and get require `BROWSE` on the secret. Inherited `BROWSE` from the catalog or schema counts, as it does for other catalog objects. The response contains the id, catalog, schema, name, full name, comment, owner, timestamps, and bindings. It does not contain `value` or `value_enc`.

Replace the value, replace the comment, delete the secret, and create or remove a binding require `MANAGE` on that secret. That is the owner, an owner of the catalog or schema, a direct or inherited `MANAGE` grant, a workspace admin of the request workspace, or an account admin.

Deleting a secret deletes its binding rows. Consumer columns that still hold the name are left in place. The next use fails until the consumer is bound again.

## Bindings

`catalog_secret_bindings` is in the account database.

- `id` string primary key
- `secret_id` foreign key to `catalog_v2_secrets`, cascade delete
- `consumer_type` one of `app`, `ai_provider`, `mcp_server`
- `consumer_id` string
- `workspace_id` string, the consumer's workspace
- `created_by`, `created_at`
- unique on (`secret_id`, `consumer_type`, `consumer_id`)

An app has at most one binding. An AI provider has at most one binding. The unique key on (`secret_id`, `consumer_type`, `consumer_id`) does not enforce that, so the save path deletes any other binding for that app or provider. Saving a new secret replaces the previous binding. Resolve uses the name stored on the consumer, so a leftover binding cannot select a different secret. An MCP server has one binding per referenced secret. Saving replaces that server's binding set with the secrets named in the saved headers and environment.

The catalog of the secret must be available to the consumer's workspace. The caller must have `MANAGE` on the secret and must be allowed to update that consumer. The consumer update routes keep their current authorization. The secret check is added beside it.

Write the binding first, then the consumer's stored name. If storing the name fails, delete the new binding before returning the error. A binding with no stored name is unused. A stored name with no binding fails closed on the next use. When a consumer switches from one secret to another, add the new binding, store the new name, then delete the old binding.

## Reference form

Callers may send either `catalog.schema.name` or `{{secrets/catalog.schema.name}}`. Both must match three name segments and nothing else. The stored form is `catalog.schema.name`.

A value sent in a plaintext secret field that matches a secret reference is rejected with 400. The client must send it as the secret reference. This stops the current AI Gateway behavior of encrypting the placeholder text and treating it as the API key.

## Apps

Add `git_secret_ref` (nullable string) to `apps.apps`. Add `catalog_secret` as a `git_credential_type`.

Saving a catalog secret:

- parses the reference
- checks manage on the secret, update permission on the app, and catalog visibility for the app's workspace
- writes the app binding
- sets `git_secret_ref` and `git_credential_type = catalog_secret`
- clears `git_pat_enc`

Saving a pasted token keeps today's `git_pat_enc` behavior, clears `git_secret_ref`, and removes the app's binding.

One function, `git_token_for_app`, returns the token. If `git_secret_ref` is set, it resolves that secret for consumer type `app` and that app id. It does not fall back to `git_pat_enc`. If the secret or the binding is missing, it raises an error whose message is exactly `The catalog secret for this app is missing or not bound.` The token is not included in the exception or the log. If `git_secret_ref` is empty, the function decrypts `git_pat_enc` as it does today.

These call sites use that function and stop decrypting `git_pat_enc` themselves:

- `backend/app/agent_runtime/app_target.py`
- `backend/app/services/drivers/kubernetes_driver.py`
- `backend/app/services/app_runner.py`
- `backend/app/services/omnigent_dev_service.py`
- `backend/app/apps/dev/prelude.py`

The app API returns `git_secret_ref` (the name, or null) and keeps `pat_configured` true only when a pasted token is stored.

The app credential control gains Catalog secret. The user enters the reference or picks a secret they can manage. Link-account and pasted-token remain the other choices.

## AI Gateway providers

Add `secret_ref` (nullable string) to `ai_providers`.

Saving a reference binds the provider, sets `secret_ref`, and clears `api_key_enc`. Saving a plaintext key encrypts it into `api_key_enc`, clears `secret_ref`, and removes the provider's binding.

One function, `provider_api_key`, is the only reader of `ai_providers.secret_ref` and `ai_providers.api_key_enc`. If `secret_ref` is set, it resolves that secret for consumer type `ai_provider` and that provider id. It does not fall back to `api_key_enc`. If the secret or the binding is missing, the call fails before any upstream request. The message names the secret and says it is missing or not bound. The value is not logged. If `secret_ref` is empty, the function decrypts `api_key_enc` as it does today.

These callers use `provider_api_key` instead of reading `api_key_enc` themselves:

- `GatewayService.get_provider_credentials`
- `ping_provider`
- `connection_from_gateway_model` in `backend/app/agents/services/gateway_llm.py`
- the embedding connection builder in `backend/app/catalog/infrastructure/embedding_service.py`
- `get_llm_env_vars` in `backend/app/services/omnigent_dev_service.py`

`connection_from_gateway_model` and the embedding builder may place a freshly encrypted copy on the in-memory `LLMConnection` for that call. That copy is not written back to the provider. `llm_client` keeps decrypting the connection it is given.

The provider response includes `secret_ref` and `has_api_key`. `has_api_key` is true when either a stored key or a secret reference is present. The response never includes the key. When `secret_ref` is set, `masked_api_key` is null. The response is not built by decrypting the catalog secret. Both response builders follow this: `backend/app/ai_gateway/http/providers/prelude.py` and `backend/app/ai_gateway/routes/provider_routes.py`. The writers that must apply the save rules are `create_provider.py` and `update_provider.py`.

The existing Secret Scope control on the provider form sends `secret_ref` when that mode is selected. Its placeholder is `{{secrets/catalog.schema.name}}`. The next model call after a value change uses the new value without editing the provider again.

## MCP servers

A header value or an environment value may be a secret reference. Other values stay in the encrypted `auth_config_enc` and `env_vars_enc` blobs as they do today.

On save, the server finds every reference in the plaintext headers and environment, checks manage on each secret, replaces the MCP server's bindings with that set, and then encrypts the maps. The stored maps contain the reference strings, not the resolved values.

`backend/app/ai_gateway/mcp/manager.py`, `backend/app/ai_gateway/mcp/proxy.py`, and `backend/app/ai_gateway/mcp/omnigent_sync.py` decrypt the stored maps and resolve each reference in memory for consumer type `mcp_server` and that server id. They do not write the resolved map back. A missing secret or binding fails that call with a message that names the secret and says it is missing or not bound.

The MCP response keeps `has_auth` and does not return header values or secret values. It includes the list of secret names bound to the server.

## HTTP behavior

Catalog routes follow the volume routes under the catalog router.

- `POST /catalog/catalogs/{catalog}/schemas/{schema}/secrets` with `name`, `value`, and optional `comment`. Response 201 is the secret metadata.
- `GET /catalog/secrets` lists metadata, filtered by catalog and schema, and by `BROWSE`.
- `GET /catalog/secrets/{catalog}/{schema}/{name}` returns metadata and bindings.
- `PATCH` replaces `value`, `comment`, or both. An omitted field stays. A present `value` replaces the encrypted value.
- `DELETE` removes the secret and its bindings.

Unknown secret on a manage or bind path: 404. Missing `MANAGE`: 403. Malformed reference: 400 with the detail `Expected catalog.schema.secret`. Catalog not available to the consumer workspace: 400. Empty value: 400.

No route accepts a flag that returns the value.

## Catalog UI

The schema page in `frontend/src/modules/data/pages/DataCatalog.tsx` gains a Secrets tab beside volumes and the other schema children. The tab lists names and comments. Create asks for name, value, and optional comment. The detail shows bindings and a rotate action. Rotate submits a new value and the field is cleared. The value is not loaded back into the form.

Catalog search may return a secret's name and comment. It must not return the value.

## Audit and logs

User actions record create, rotate, delete, bind, and unbind through the governance audit helper. The record names the secret and the consumer. It does not contain the value. A failed runtime resolve writes an application log line with the secret's full name and the consumer id, and not the value.

## Tests

- Create and get responses have no `value` and no `value_enc`.
- A principal with `SELECT` on the catalog receives 403 on rotate, delete, and bind.
- `resolve` returns the plaintext only when the binding matches the consumer type and id.
- `resolve` does not call `PermissionSet.can`.
- An unbound consumer, a deleted secret, and a malformed reference fail without the plaintext appearing in the error.
- Replacing the value changes the next resolve and leaves the binding in place.
- Saving an app secret clears `git_pat_enc`. Saving a pasted token clears `git_secret_ref`. `git_token_for_app` uses the reference when it is set and does not read a leftover token.
- Saving a provider reference clears `api_key_enc`. A plaintext key still encrypts and decrypts. A reference string sent as `api_key` is rejected.
- An MCP header reference is still the reference in stored config, and the request map built for the outbound call contains the resolved value.
- The clone failure message for a missing app binding is exactly `The catalog secret for this app is missing or not bound.`

## Out of scope

- Git connection `pat_enc`, ingestion secrets, notebooks, Spark or cluster environment variables, and agent tools that would read a secret.
- Showing the value again after create, including to the owner, a workspace admin, or an account admin.
- A new privilege such as `READ SECRET`. `MANAGE` is the human permission that attaches a secret. The binding is the permission that decrypts it.
- Migrating existing pasted tokens into catalog secrets. They keep working until a person switches that consumer.
- Running migrations against a deployed database. The migrations are part of the implementation. Applying them to a live database is a separate deploy step.
