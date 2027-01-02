# Changelog

All notable changes to the CompassX Platform will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Profile photo**: Users can add, change, or remove their own photo by clicking their picture in the profile menu at the top right. The photo replaces the initial in the header and the menu (`PUT /api/um/auth/me/photo`, migration `0015_user_photos`).

## [0.18.7] - 2026-12-27

### Added
- **Notebook Job `cx://` Volume Access & Task Run Output Viewer**: Added scoped `cx://` session credentials and `fsspec_cx` protocol support inside `airflow-notebook-runner` (`backend/Dockerfile.airflow-notebook`, `backend/requirements-airflow-notebook.txt`, `backend/services/fsspec_cx/cx_protocol.py`), profile-aware container URL resolution (`backend/compassx/lookup.py`, `backend/compassx/runtime/spec_builders.py`), job run task output API (`GET /api/v1/job-executions/...`, `get_task_output.py`), and frontend notebook output viewer (`RunNotebookOutput.tsx`, `RunNotebookOutputPage.tsx`).

### Fixed
- **Notebook Runner Image Release Automation**: Added `^backend/services/fsspec_cx/` to `.github/workflows/release.yml` `build_notebook_runner` triggers, updated `scripts/apply_image_versions.py` to propagate `airflow-notebook-runner` into `deployments/helm/compassx/values.yaml` (`COMPASSX_NOTEBOOK_JOB_IMAGE`), and hardened the Helm `backend/deployment.yaml` template fallback.

## [0.18.6] - 2026-12-25

### Fixed
- **Alembic Account Revision ID Length (`0012_migrate_metric_views`)**: Shortened revision ID `0012_migrate_ontology_metric_views` (34 chars) to `0012_migrate_metric_views` (25 chars) and updated `0013_catalog_pages` `down_revision` so `alembic -c alembic_account.ini upgrade head` succeeds within PostgreSQL's default `alembic_version.version_num` `VARCHAR(32)` limit.

## [0.18.5] - 2026-12-25

### Added
- **Workspace Ontology, Domains & Catalog Context (`8cffc60`)**: Added workspace ontology manager, domains, pages, and grants (`0010_workspace_ontology`), plus semantic search/suggestions and asset certification/deprecation.
- **Catalog Metric Views, Catalog Pages & Cube Service (`1cc5890`)**: Made metric views (`0011_catalog_metric_views`, `0012_migrate_ontology_metric_views`) and pages (`0013_catalog_pages`, `0014_migrate_ontology_pages`) first-class catalog objects, added standalone `metrics` and `cube` (`cubejs/cube:v1.3.38`) services across Docker Compose and Helm, wired `MEASURE` query rewriting/gating (`metric_gate.py`, `cube_client.py`), and added metric view / page UI in Data Catalog & Nova tools (`sandbox_nova`).
- **Dashboards Overhaul (`1cc5890`)**: Added `@codemirror/lang-sql` SQL editor (`SqlCodeEditor.tsx`), time-range pickers, chart/table config sections, filter bar refinements, and theme utilities.

## [0.18.4] - 2026-12-20

### Added
- **Starter pack release artifact**: Each GitHub release now publishes `compassx-<tag>-quickstart.zip` plus `install.ps1` and `install.sh`. The pack contains pull-only Compose, Postgres init SQL, Prometheus config, and Airflow DAGs so a laptop can start the full platform without cloning the repo.

### Changed
- **RustFS object storage**: The bundled object store is RustFS `1.0.7`. Compose, Helm, and the platform service are named `rustfs`. The S3 API stays on port 9000 and the console is on port 9001. Local credentials are `rustfsadmin` / `rustfsadmin`. Storage backends are `rustfs`, `s3`, `azure`, and `local`. Startup rewrites stored `minio` and `seaweedfs` provider names to `rustfs`.
- **README first start**: The GitHub quick start is a one-line installer that downloads the release starter pack.

## [0.18.3] - 2026-12-19

### Fixed
- **Image version pins**: Compose, Helm, and runtime defaults now use each image's own published tag. Auxiliary images are no longer retagged to the platform version unless that image was rebuilt. The Docker quick start pulls the published frontend image.
- **Clean database first start**: Backend startup creates the account schema, `vector_db`, and system schemas before first boot, so a new Postgres volume can serve setup status. Backend healthcheck start period is 240s.

## [0.18.2] - 2026-12-16

### Added
- **Per-Workspace Voice Preview & Traces (`94efac7`, `689990c`)**: Added voice command planner and companion (`VoiceCompanion.tsx`, `VoiceTracesPage.tsx`, `app/voice/`) to navigate CompassX and ask Nova by voice or text, with durable turn/step traces (`0018_voice_traces` in `ai.voice_turns`, `ai.voice_trace_steps`) and per-workspace enable/disable settings in `PreviewsPage.tsx` and `WorkspaceSettingsPage.tsx`.

## [0.18.1] - 2026-12-16

### Added
- **SeaweedFS Object Storage (`cab59fb`)**: Replaced bundled MinIO manifests and Compose services with SeaweedFS (`4.53`, S3 gateway + metrics) across Docker Compose, Helm (`templates/minio/*`), and storage config (`minio.enabled` key preserved for cloud overlays).
- **Ask Genie Conversations & Nova Dataset Answering (`cab59fb`)**: Added `app/ask/` conversation routes, search-then-ask SQL guardrails (`0017_ask_conversations` in `ai.ask_conversations`, `ai.ask_messages`, `ai.ask_agent_sessions`), and Nova in-sandbox dataset answering (`sandbox_nova`, `AgentRuntimeComposer`, `RuntimeModePicker`).
- **Read-Only Infra Agent & Object Store Browser (`cab59fb`)**: Added `app/infra/reader.py` read-only infrastructure agent and Account Console object store browser (`storage_routes.py`, `storage_browser.py`, `StorageSection.tsx`).

### Documentation
- **Ask Design & Path (`cdfc0ae`, `d7047ef`)**: Recorded the approved one-chat design and Genie search-then-ask path.

## [0.17.18] - 2026-12-14

### Fixed
- **Atomic Document/Image Upload & Missing Attachment Reporting (`a56ffc8`)**: Saved uploaded session document and image blobs atomically (`save_rag_document_file` / `discard_rag_document_dir`) before committing `RagDocument` rows, updated `session_images()` and `build_agent_system_prompt()` so missing image files are explicitly reported instead of claimed as attached, and refined gateway/LLM multimodal image conversion (`gateway_llm.py`, `llm_client.py`).

## [0.17.17] - 2026-12-14

### Added
- **Managed Postgres Catalogs & Ontology Learned Snippets (`329bef0`)**: Added `managed_postgres` catalogs (`0009_managed_postgres_table_type`) creating managed databases, schemas, and tables on platform Postgres queryable from the SQL warehouse, plus configurable background rebuilds for ontology learned snippets and settings UI (`OntologyRebuildSetting.tsx`).
- **Multi-File Skill Packages & Skill Builder UI (`6899830`)**: Added multi-file skill packages (`ai.skill_files`) and runtime agent bindings (`ai.skill_runtime_bindings`) via migration `0016_skill_packages`, skill package installation into agent runtimes (`skill_install.py`), `list_available_skills` / `read_skill` package updates, and `SkillBuilderPage` / `SkillPackageEditor` UI.
- **Structured Plan Writing Tool (`6899830`)**: Added `write_plan_tool.py`, simplified chat orchestrator/routing, and updated `PlanPanel.tsx` / `AgentSidePanel.tsx` / `AgentChatPage.tsx`.

### Fixed
- **DataCatalog TypeScript Union (`6899830`)**: Added `'managed_postgres'` to `TableType` in `DataCatalog.tsx` to resolve `TS2367` during `tsc -b`.

## [0.17.16] - 2026-12-12

### Fixed
- **App Deployment Status & Rollout Reconciliation**: Keep deployments in `starting`/`in_progress` until runtime/build logs prove completion (`_rollout_status`) instead of marking success immediately upon creating Kubernetes objects; added unit coverage (`test_app_deployment_status.py`) and updated `AppDetailPage.tsx` status badges (`Deploying`/`Failed`/`Success`).
- **Sandbox Interactive Shell Environment & Terminal Visibility**: Added `sandbox_shell_env()` to load `/run/compassx/nova.env` in interactive user shells across Docker and Kubernetes sandbox drivers so `GIT_TOKEN` is available in terminals, and kept the Terminal tab accessible in `AgentRuntimePage.tsx`.

## [0.17.15] - 2026-12-11

### Added
- **Catalog Secret Expiry Dates (`838f1f2`)**: Added optional `expires_at` (`DATE`) support on catalog secrets (`0008_secret_expiry`), returning `SecretExpired` (`400`) when resolving expired secrets, plus expiry date display and editing in `DataCatalog.tsx`.
- **Sandbox Nova Git Credential Injection (`838f1f2`)**: Bumped `sandbox_nova` package (`modes-3`) and injected `GIT_TOKEN` / `GIT_USERNAME` from bound catalog secrets into the sandbox environment via `git_push_env` and `NovaSandboxController`, keeping tokens out of `git remote -v` URLs.

### Changed
- **Apps, Agents & Catalog UI Refinements (`838f1f2`)**: Updated `CreateAppModal.tsx`, `AppDetailPage.tsx`, `AgentRuntimeChat.tsx`, and `DataCatalog.tsx` for catalog secret expiry and app target binding flows.

## [0.17.14] - 2026-12-11

### Added
- **Catalog Secret Management (`b04b1d0`)**: Store encrypted secrets in the Data Catalog (`catalog.schema.name`) with dedicated CRUD/rotation routes, governance privileges/securable support, and consumer binding resolution at use time for App Git clones, AI Gateway providers, and MCP server credentials without copying secret values onto consumers.
- **Catalog Secrets UI & Alembic Migrations**: Added schema Secrets tab (`DataCatalog.tsx`) with create, rotate, delete, and consumer binding visibility, plus App and AI Gateway secret-reference pickers (`0007_catalog_secrets`, `0015_app_git_secret_ref`).

### Fixed
- **Catalog Secrets TypeScript Build (`e093bf3`)**: Explicitly typed the secret binding parameter in `DataCatalog.tsx` to resolve `TS7006` during `tsc -b`.

## [0.17.13] - 2026-12-07

### ✨ Features & Enhancements

#### Catalog Volume Files Tool & Strict Agent Tool Boundaries
- **Catalog Volume Files Tool ([`volume_files_tool.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/tools/volume_files_tool.py), [`volume_access.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/catalog/volume_access.py), [`volume_manager.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/catalog/infrastructure/volume_manager.py), [`toolCatalog.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/toolCatalog.ts))**: Added the `volume_files` tool (`list_volumes`, `list_files`, `write_text_file`, `read_text_file`) to read and write files directly in catalog volumes without requiring a running SQL warehouse or notebook.
- **Granted Agent Tool Enforcement ([`granted_tools.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/granted_tools.py), [`orchestrator.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/orchestrator.py), [`tool_executor.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/tool_executor.py), [`system_prompts.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/system_prompts.py))**: Keeps `notebook_manager`, `python_code`, and `sql_warehouse` disabled unless explicitly assigned to the agent, and validates tool calls against `allowed_tool_names` during execution.

---

## [0.17.12] - 2026-12-06

### ✨ Features & Enhancements

#### Multimodal Document Reading, Plan Turn Enforcement & Chat Model Persistence
- **Scanned/Mixed PDF & Image Document Reading ([`chat_images.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/documents/chat_images.py), [`pdf_pages.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/documents/pdf_pages.py), [`image_prep.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/documents/image_prep.py), [`document_processor.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/document_processor.py), [`context_builder.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/context_builder.py))**: Extracts and prepares PDF page images and visual uploads cleanly, adding vision prompts for scanned/mixed PDFs and images in [`orchestrator.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/orchestrator.py).
- **Pre-Plan Write Gating & Plan Approval Enforcement ([`request_router.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/request_router.py), [`plan_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/plan_service.py), [`plan_tools.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/tools/plan_tools.py), [`orchestrator.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/orchestrator.py))**: Restricts multi-stage build planning turns to read-only discovery and `create_plan`, blocks `mark_step` execution until user approval is recorded in chat, and stops after plan creation.
- **Persistent Chat Model Selection & Token Limit Forwarding ([`chatModelChoice.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/lib/chatModelChoice.ts), [`AgentChatPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/AgentChatPage.tsx), [`AgentSidePanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/side_panel/AgentSidePanel.tsx), [`gateway_llm.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/gateway_llm.py))**: Remembers per-agent model selections across reloads and forwards configured `endpoint.max_tokens` to LLM calls.

---

## [0.17.11] - 2026-12-06

### 🐛 Bug Fixes & Enhancements

#### Agent Chat Sessions, Compaction & LLM Logs
- **Automatic Chat Session Naming ([`session_title.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/session_title.py), [`list_sessions.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/http/chat/application/list_sessions.py), [`orchestrator.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/orchestrator.py))**: Derives session titles from the first user message whenever sessions are blank or carry placeholder names (`New Conversation`, `Session #<id>`), and backfills existing untitled sessions on list.
- **Duplicate User Message Deduplication ([`orchestrator.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/orchestrator.py), [`session_compactor.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/compactor/session_compactor.py), [`SessionLlmLogsView.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/SessionLlmLogsView.tsx))**: Prevents duplicating the current user turn in compaction watermarks and LLM payloads, and collapses repeated consecutive user entries in the LLM log viewer.
- **LLM Log Tools Inspector ([`SessionLlmLogsView.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/SessionLlmLogsView.tsx))**: Added an expandable `tools` node in the LLM Call Detail timeline showing tool names, descriptions, and parameter schemas.
- **Attachment Marker Preservation ([`MessageBubble.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/chat/MessageBubble.tsx), [`AgentChatPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/AgentChatPage.tsx), [`AgentSidePanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/side_panel/AgentSidePanel.tsx))**: Prepends `[attachment: <filename>]` markers into sent and optimistic message payloads and resets uploaded document state cleanly.

---

## [0.17.10] - 2026-12-06

### ✨ Features & Enhancements

#### Governance Permission Levels & Agent Access Control
- **Workspace-Object Permission Levels ([`permissionLevels.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/governance/permissionLevels.ts), [`PermissionSettings.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/governance/components/PermissionSettings.tsx), [`PermissionsPanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/governance/components/PermissionsPanel.tsx))**: Introduced structured permission levels (`Can Manage`, `Can Edit`, `Can Run`, `Can View`) for workspace objects (`agent`, `job`, `notebook`, `dashboard`, `query`, `tool`, `model`, `compute`, `connection`) while keeping privilege checklists for Unity Catalog objects.
- **Service Principal Grant Support ([`useGovernance.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/governance/hooks/useGovernance.ts), [`GrantDialog.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/governance/components/GrantDialog.tsx), [`userManagerApi.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/lib/userManagerApi.ts))**: Added active service principals to governance principal options (gated for account admins) and refreshed grant dialog styling.
- **Agent Chat Permissions Dialog ([`AgentChatPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/AgentChatPage.tsx), [`ChatSessionsSidebar.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/chat/ChatSessionsSidebar.tsx))**: Added direct `Permission` actions in the Agent Chat header and sidebar to manage agent access in place.

---

## [0.17.9] - 2026-12-05

### ✨ Features & Enhancements

#### Account Console & User Management
- **User Detail Endpoint & Page ([`get_user.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/user_manager/http/account/application/get_user.py), [`account_routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/user_manager/routes/account_routes.py), [`AccountUserPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/pages/account/AccountUserPage.tsx))**: Added `GET /users/{user_id}` (`UserDetailOut` returning groups and workspace role assignments) and `/account/users/:userId` detail view.
- **Streamlined Account Console & Service Principals ([`AccountConsolePage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/pages/account/AccountConsolePage.tsx), [`ServicePrincipalsTab.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/pages/account/ServicePrincipalsTab.tsx), [`WorkspaceMembersPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/pages/workspace/WorkspaceMembersPage.tsx))**: Unified settings under Account Console (`/account?tab=settings`), removed legacy `IdentityHubTab.tsx`, and fixed `UmServicePrincipal.is_active` filtering in [`list_candidate_principals.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/user_manager/http/members/application/list_candidate_principals.py).

#### AI Gateway & Platform Navigation
- **Agents & Skills inside AI Gateway ([`AIGatewayPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/ai_gateway/pages/AIGatewayPage.tsx), [`AgentsPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/AgentsPage.tsx), [`App.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/App.tsx), [`appNavigation.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/lib/appNavigation.ts))**: Consolidated `Agents` and `Skills` tabs into AI Gateway with automatic redirects from legacy `/agents` routes and refreshed platform sidebar icons.

---

## [0.17.8] - 2026-12-04

### 🐛 Bug Fixes

#### Sandbox Preview & Dev Server Connectivity
- **HTTP Sandbox Preview Ingress ([`ingress_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/ingress_service.py))**: Serves dynamically created sandbox preview hosts over plain HTTP without TLS certificate or cert-manager annotations so sandbox subdomains never encounter certificate mismatches.
- **Vite HMR Port & Bind Hint ([`app_target.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/app_target.py))**: Passes explicit `VITE_HMR_CLIENT_PORT=80` hints when preview URLs omit port `80` and instructs Agent Runtime build sessions to bind dev servers on `0.0.0.0:8080` for cluster ingress reachability.
- **Test Coverage ([`test_preview_and_runtime_mode.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/tests/test_preview_and_runtime_mode.py), [`test_agent_runtime_app_target.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/tests/unit/test_agent_runtime_app_target.py))**: Updated preview URL, ingress TLS, and HMR client port assertions.

---

## [0.17.7] - 2026-12-04

### ✨ Features & Enhancements

#### Agent Runtime App Targeting & Preview Ingress
- **App-Targeted Agent Sessions ([`app_target.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/app_target.py), [`AgentRuntimeAppPanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/AgentRuntimeAppPanel.tsx), [`AgentRuntimePage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/AgentRuntimePage.tsx))**: Bind Agent Runtime sessions to configured CompassX applications (`app_id`, `intent`, `preview_url`), enabling build cloning in the sandbox and live container troubleshooting context.
- **Database Migration ([`0014_agent_runtime_app_target.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/alembic_system/versions/0014_agent_runtime_app_target.py))**: Adds `app_id`, `intent`, and `preview_url` columns to `agent_runtime_sessions`.
- **Sandbox Live Preview Ingress ([`ingress_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/ingress_service.py), [`k8s_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/k8s_driver.py))**: Automatically provisions and cleans up dedicated wildcard/nip.io preview Ingress hosts for active Agent Runtime sandboxes without path rewriting.

#### Connections UI Alignment
- **Standard Header & Provider Marks ([`ConnectionsPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/ConnectionsPage.tsx), [`CreateConnectionPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/CreateConnectionPage.tsx), [`CreateConnectionWizard.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/CreateConnectionWizard.tsx))**: Aligned the Connections pages with the shared page header, tabs, provider marks, and horizontally scrollable connector bar.

---

## [0.17.6] - 2026-12-04

### ✨ Features & Enhancements

#### AI Gateway Provider & Model Selection
- **Custom OpenAI-Compatible Provider Pill ([`AIGatewayPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/ai_gateway/pages/AIGatewayPage.tsx))**: Added a dedicated `Custom` provider pill alongside `Microsoft Foundry` for `compatible` providers, with URL-based detection on edit and DeepInfra / OpenAI-compatible base URL guidance.
- **Bulk Model Catalog Selection ([`AIGatewayPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/ai_gateway/pages/AIGatewayPage.tsx))**: Added `Select all` and `Deselect all` quick-action buttons on filtered provider model lists in the AI Gateway provider configuration UI.

---

## [0.17.5] - 2026-12-03

### 🚀 Highlights

CompassX `0.17.5` consolidates all LLM and embedding routing on the **AI Gateway**, retires legacy app development sandboxes in favor of direct app deployments, isolates production vs. dev app Ingress hosts, and strengthens PyPI / MLflow startup resilience.

### ✨ Features & Enhancements

#### AI Gateway Consolidation
- **Unified Model Resolution ([`gateway_llm.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/gateway_llm.py), [`orchestrator.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/agent/orchestrator.py), [`embedding_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/catalog/infrastructure/embedding_service.py))**: Consolidated agent chat, subagent execution, budget cost tracking, and catalog embeddings onto AI Gateway `AIProvider` and `AIModelEndpoint` records, removing legacy `llm_connections` routes, hooks, and UI pages.
- **Database Cleanup Migrations ([`0006_drop_llm_connections.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/alembic_account/versions/0006_drop_llm_connections.py), [`0013_drop_agent_llm_connection.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/alembic_system/versions/0013_drop_agent_llm_connection.py))**: Safely drop the legacy `llm_connections` table, `llmprovider` enum, `workspaces.fallback_llm_connection_id`, and `ai.agents.llm_connection_id`.
- **Optional Output Token Limits ([`llm_client.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agents/services/llm_client.py), [`anthropic_adapter.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/ai_gateway/providers/anthropic_adapter.py))**: Only send `max_tokens`, `max_completion_tokens`, or `max_output_tokens` when explicitly configured rather than forcing a hardcoded default.

#### App Lifecycle & Ingress Isolation
- **Retired App Development Sandboxes ([`AppDetailPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/pages/AppDetailPage.tsx), [`omnigent_dev_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/omnigent_dev_service.py))**: Removed `AppBuildPage`, `app_dev_routes`, and legacy dev-sandbox UI panels across app detail and build routes.
- **Dev vs. Prod Ingress Host Isolation ([`ingress_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/ingress_service.py), [`create_app.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/apps/record/application/create_app.py))**: Separated dev (`{slug}-dev.{base_domain}`) and production (`{slug}.{base_domain}`) Kubernetes Ingress resources so stopped dev sandboxes cannot shadow production traffic.

### 🐛 Bug Fixes
- **Mirror-First PyPI Installation ([`pip_install.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/pip_install.py))**: Prioritizes the PyPI mirror ahead of upstream PyPI with IPv4 precedence to avoid burning retries on TLS timeouts.
- **MLflow Container TLS 1.2 & Probes ([`deployment.yaml`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/deployments/helm/compassx/templates/mlflow/deployment.yaml))**: Caps Python `SSLContext` at TLS 1.2 for `pip` during MLflow startup and extends liveness/readiness probe delays.
- **Helm Release Tag Escaping ([`release.yml`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/.github/workflows/release.yml))**: Fixed Python `re.sub` quote escaping when updating `values.yaml` image tags during CI releases.

---

## [0.17.4] - 2026-11-29

### 🚀 Highlights

CompassX `0.17.4` introduces **IPv4 Precedence & PyPI Installation Resilience for App Drivers**, resolving connection timeouts during in-pod package installations on clusters with IPv6 blackholing.

### 🐛 Bug Fixes & Enhancements

#### In-Pod App Drivers & Dependency Installation
- **IPv4 Address Resolution Precedence ([`pip_install.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/pip_install.py), [`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/docker_driver.py), [`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Configures `/etc/gai.conf` precedence for IPv4 addresses before executing pip installations in app containers. This avoids persistent timeouts on clusters that blackhole or fail to route outbound IPv6 traffic to PyPI.
- **Extended Pip Timeouts and Retries ([`pip_install.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/pip_install.py))**: Injects `--timeout 60 --retries 5` into automated dependency installation commands for robust package fetching across intermittent upstream delays.
- **Test Coverage ([`test_pip_install.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/tests/test_pip_install.py))**: Added unit tests validating pip command construction, network precedence flags, and failure tolerance options.

---

## [0.17.3] - 2026-11-25

### 🚀 Highlights

CompassX `0.17.3` ensures **Production In-Pod Gateway & App Driver Stability for Subfolder Backends and Frontends**.

### 🐛 Bug Fixes

#### Kubernetes App Driver
- **Subfolder Path Evaluation & Gateway Preservation ([`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Replaced inline conditional chaining with explicit `if/fi` block tests for `$FRONTEND_DIR` and `$BACKEND_DIR` resolution. This avoids non-zero conditional exit codes during in-pod build execution and ensures the production gateway and static asset directory resolutions remain intact when projects house backends or frontends in subfolders.

---

## [0.17.2] - 2026-11-21

### 🚀 Highlights

CompassX `0.17.2` delivers **Dedicated Branded Portal Login Experience**, **Preserved Post-Login Portal Routing**, **Dedicated Portal Settings Navigation**, and **In-Pod Build Detector Shell Argument Handling**.

### ✨ Features & Enhancements

#### Portal Authentication & Navigation
- **Dedicated Branded Portal Sign-In ([`PortalLoginPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/pages/auth/PortalLoginPage.tsx), [`get_portal_branding.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/portal/application/get_portal_branding.py))**: Unauthenticated business users visiting portal URLs now see a streamlined branded sign-in screen with dynamic company logo and branding fetched from `/api/portal/branding`.
- **Return Path Preservation ([`portalLogin.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/portal/portalLogin.ts), [`WorkspaceGuard.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/components/layout/WorkspaceGuard.tsx))**: Stores `portal_return_to` in session storage to redirect authenticated users back to their exact intended portal route upon successful login.
- **Portal Settings Route Registration ([`portal_routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/routes/portal_routes.py), [`App.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/App.tsx))**: Fixed settings link resolution so portal settings navigation no longer falls through to the first sidebar item.

### 🐛 Bug Fixes

#### Kubernetes Driver
- **In-Pod Build Detector Shell Escaping ([`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Fixed nested quoting in the in-pod build detection shell invocation that previously stripped detector flags and prevented image build detection of frontend and backend workspaces.

---

## [0.17.1] - 2026-11-20

### 🚀 Highlights

CompassX `0.17.1` introduces **Nova Runtime Agent/Ask/Plan/Debug Modes & Plan Panel**, **Interactive Canvas Presentation beside Chat**, **Independent Portal Sidebar & Settings Navigation**, and **User Context Propagation to Embedded Apps**.

### ✨ Features & Enhancements

#### Nova Runtime Modes & Live Plan Panel
- **Multi-Mode Agent Execution ([`modes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/sandbox_nova/modes.py), [`RuntimeModePicker.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/RuntimeModePicker.tsx))**: Added first-class `agent`, `ask`, `plan`, and `debug` modes to the Nova sandbox loop, guiding model reasoning, tool constraints, and output formatting.
- **Dedicated Plan Panel ([`PlanPanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/PlanPanel.tsx), [`write_plan.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/sandbox_nova/tools/builtin/write_plan.py))**: Plans generated by Nova are saved as structured plan files and displayed alongside the chat conversation rather than interlaced in messages.
- **Active Session Cancellation ([`stop_session.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/http/sessions/application/stop_session.py))**: Users can stop running sessions gracefully via the API and UI.

#### Canvases beside Chat
- **Live Canvas Display ([`CanvasPanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/canvas/CanvasPanel.tsx), [`CanvasFrame.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/canvas/CanvasFrame.tsx))**: Interactive UI widgets, markdown documents, and data artifacts created by Nova can be inspected, refreshed, and rendered alongside conversation threads.
- **Canvas Kit & Runtime ([`kit.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/canvas/kit.tsx), [`runtime.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/canvas/runtime.tsx))**: Embedded sandboxed canvas runtime with security gates and UI design tokens.

#### Portal Sidebar & Settings Architecture
- **Dedicated Portal Navigation ([`PortalSidebar.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/portal/components/PortalSidebar.tsx), [`PortalSettingsPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/portal/pages/PortalSettingsPage.tsx))**: Streamlined app portal shell featuring standalone sidebar grouping, icon customization, and drag/drop order management.
- **User Identity Context Propagation ([`userContextMessage.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/portal/userContextMessage.ts), [`dependencies.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/governance/dependencies.py))**: Propagates signed-in user credentials and workspace context to embedded portal applications, enforcing catalog access policies seamlessly.

---

## [0.17.0] - 2026-11-15

### 🚀 Highlights

CompassX `0.17.0` introduces **Agent Runtime Background Tasks & Task Orchestration**, **Nova Sandbox Isolation**, **Unity Catalog Model Registry & Registered Models Scoring**, **Catalog Permissions Simplification**, and **Platform-Wide Architecture Facades**.

### ✨ Features & Enhancements

#### Agent Runtime Background Tasks & Queue Orchestration
- **Task Management Engine ([`tasks.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/tasks.py), [`models.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/models.py))**: Added task lifecycle state machine supporting `draft`, `running`, `waiting`, `done`, `failed`, and `cancelled` stages, queue ordering, dependency execution, and automated session release.
- **Task Orchestration UI ([`AgentRuntimeTasks.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/AgentRuntimeTasks.tsx), [`AgentRuntimePage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/AgentRuntimePage.tsx))**: Integrated live Tasks panel within the Agent Runtime interface for creating, inspecting, starting, restarting, and cancelling background tasks.
- **Database Schema & Migrations ([`0012_agent_runtime_tasks.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/alembic_system/versions/0012_agent_runtime_tasks.py), [`main.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/main.py))**: Added `agent_runtime_tasks` persistence table with workspace, project, and session indexing.

#### Nova Sandbox Isolation & Execution Loop
- **Isolated Nova Agent Runtime ([`sandbox_nova/`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/sandbox_nova/))**: Decoupled Nova execution to run inside containerized sandboxes with dedicated inbox loop, tool registry, and platform tool RPC handling.
- **Sandbox Platform Tools ([`sandbox_tools.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/sandbox_tools.py))**: Secure proxying of platform tools (notebooks, dashboards, data warehouse, MLflow) from the sandboxed agent into CompassX core.

#### Unity Catalog Model Registry & Scoring
- **Registered Model Catalog Integration ([`registered_models/`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/catalog/registered_models/))**: Unity Catalog model registry support for versioning, aliases, and model lineage alongside tables and volumes.
- **Model Scoring & Local Apps ([`DataCatalog.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/data/pages/DataCatalog.tsx))**: Real-time registered model invocation/scoring endpoints and manifest-driven local app execution.

#### Governance & Platform Facades
- **Simplified Catalog Permissions ([`PermissionsPanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/governance/components/PermissionsPanel.tsx), [`EffectivePermissions.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/governance/components/EffectivePermissions.tsx))**: Consolidated catalog privilege tables, grant dialogues, and fast effective permissions evaluation.
- **Modular Action Facades**: Refactored core modules behind dedicated application actions across AI gateway, catalog, agent runtime, and storage services.

---

## [0.16.0] - 2026-10-27

### 🚀 Highlights

CompassX `0.16.0` introduces **Ambient MLflow Experiment Tracking & Model Registry**, **Interactive Notebook Experiments Panel & Auto-Logging**, **Enterprise Gateway MLflow-Aware Kernel Specs**, and **Unified Notebook Asset Cataloging**.

### ✨ Features & Enhancements

#### Ambient MLflow Platform Architecture
- **In-Cluster MLflow Tracking Server ([`deployments/helm/compassx/templates/mlflow/`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/deployments/helm/compassx/templates/mlflow/), [`values.yaml`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/deployments/helm/compassx/values.yaml))**: Added native MLflow deployment templates and configuration supporting Postgres metadata storage (`mlflow` database) and remote object storage artifact logging (`mlflow-artifacts` bucket).
- **Platform Profile Integration ([`services.yaml`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/compassx/services.yaml), [`profiles/`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/compassx/profiles/))**: Registered MLflow as a core platform service with automated health checking across `docker`, `kubernetes-cloud`, `kubernetes-local`, and `local-dev` execution profiles.

#### Interactive Notebooks & Ambient Tracking UI
- **Notebook Experiments & Runs Panel ([`ExperimentsPanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/notebooks/components/Sidebar/ExperimentsPanel.tsx), [`NotebookRightSidebar.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/notebooks/components/Sidebar/NotebookRightSidebar.tsx))**: Introduced an Experiments sidebar tab in Notebook Studio for exploring MLflow runs, metrics, parameters, and logged models in real time without leaving the notebook.
- **Ambient Kernel Auto-Logging ([`kernelspecs.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/services/enterprise_gateway/kernelspecs.py), [`compassx_process_proxy.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/services/enterprise_gateway/compassx_process_proxy.py))**: Configured Enterprise Gateway process proxies to inject active workspace MLflow tracking URIs and experiment context automatically into spawned kernel pods.
- **Notebook Toolbar & State Integration ([`NotebookToolbar.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/notebooks/components/Toolbar/NotebookToolbar.tsx), [`useKernel.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/notebooks/hooks/useKernel.ts))**: Added quick links to the MLflow UI directly from the notebook header and synchronized kernel lifecycle tracking.

#### Notebook API & Catalog Asset Management
- **Notebook Route Expansion ([`notebook_routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/notebooks/routes/notebook_routes.py), [`jupyter_proxy.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/notebooks/routes/jupyter_proxy.py))**: Added endpoints for querying runs, metrics, parameters, and artifact trees directly through the CompassX backend API.
- **Asset Type Registration ([`asset_type.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/catalog/asset_type.py))**: Registered notebook and experiment asset definitions in the unified data and model catalog.

---

## [0.15.5] - 2026-10-26

### 🚀 Highlights

CompassX `0.15.5` introduces **Dev Terminal WebSocket Error Recovery & Logging**, **In-Cluster AI Gateway DNS Injection for Kubernetes Dev Pods**, and **Reinforced Shell Fallbacks**.

### ✨ Features & Enhancements

#### Dev Session & Terminal Reliability
- **Terminal WebSocket Client Stream Error Handling ([`dev_terminal_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/dev_terminal_service.py))**: Wrapped `driver.open_terminal_ws_client` in exception handling to intercept stream connection and attach failures, write diagnostic server logs, transmit colored ANSI error messages to the frontend terminal, and safely close the WebSocket (`code=1011`).
- **In-Cluster AI Gateway DNS Endpoint Injection ([`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Resolved and exported cluster-internal AI Gateway URL (`http://compassx-backend.{ns}.svc.cluster.local:8000/api/v1/ai-gateway/v1`) in Kubernetes dev container shell sessions, ensuring reliable communication with the AI Gateway.
- **Reinforced Interactive Shell Fallback ([`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Added fallback login bash shells to tmux session creation and command pipelines to guarantee terminal accessibility even if agent commands encounter faults.

---

## [0.15.4] - 2026-10-23

### 🚀 Highlights

CompassX `0.15.4` introduces **Interactive Terminal Shell Fallback on Agent Exit**, **Streamlined Agent CLI Commands**, and **Simplified New Session Creation UX**.

### ✨ Features & Enhancements

#### Dev Session & Terminal Shell Resilience
- **Interactive Bash Fallback on CLI Termination ([`dev_session_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/dev_session_service.py), [`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/docker_driver.py), [`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Configured `|| exec /bin/bash -l` on agent command execution (`agy`, `pi`, `opencode`), ensuring that if an agent CLI exits or encounters an unexpected termination, developers are smoothly dropped into an interactive login bash shell rather than closing the terminal session.
- **Streamlined Agent CLI Command Execution ([`dev_session_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/dev_session_service.py))**: Streamlined CLI execution parameters for `opencode`, `pi`, and `antigravity`, delegating model routing to the platform's AI Gateway configuration.

#### Dev Session UI & Modal Optimization
- **Streamlined Session Creation Modal ([`NewSessionModal.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/components/NewSessionModal.tsx), [`AppBuildPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/pages/AppBuildPage.tsx))**: Removed redundant AI model selection picker from the New Session modal, aligning session launch with platform AI Gateway defaults and reducing creation friction.

---

## [0.15.3] - 2026-10-23

### 🚀 Highlights

CompassX `0.15.3` introduces **Hardened Dev Session Agent CLI & Shell Quoting**, **Robust Conversation Directory Fallback Resolution**, **Terminal Connection Failure Recovery & 6s Watchdog**, and **Safe Multi-Session Switching State Lifecycle**.

### ✨ Features & Enhancements

#### Dev Session & Agent CLI Resilience
- **Robust Python PTY Launcher Quoting ([`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/docker_driver.py))**: Used Python `repr()` interpolation for commands executed inside `pty.fork()` POSIX PTY sessions (`cmd_arg = repr(f"{clean_cmd} || bash")`), completely preventing single-quote syntax corruption when launching persistent tmux sessions or interactive AI agent CLIs.
- **Double-Quoted Session Path & Conversation Fallback ([`dev_session_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/dev_session_service.py), [`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Replaced complex `sed` pipelines with direct `basename` extraction to reliably capture conversation directory IDs from `/root/.gemini/antigravity/brain/*/`, and consistently double-quoted `{sess_file}` paths across drivers to avoid subshell evaluation failures.

#### Terminal UI & Dev Session Switching Lifecycle
- **Terminal Connection Error Handling & Safety Watchdog ([`DevTerminal.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/components/DevTerminal.tsx))**: Dismisses the session loader immediately if the WebSocket terminal connection closes or encounters an error (`connState?.kind === 'closed' || connState?.kind === 'error'`), and added an unconditional 6-second safety watchdog timer to prevent UI loaders from getting stuck indefinitely.
- **Fail-Safe Session Selection Lifecycle ([`AppBuildPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/pages/AppBuildPage.tsx))**: Wrapped session creation in `try...finally` ensuring switching loaders always reset, supplemented by a 500ms fallback auto-reset when switching between active dev sessions.

---

## [0.15.2] - 2026-10-23

### 🚀 Highlights

CompassX `0.15.2` introduces **Airflow Scheduler Dynamic Polling & Storage Cost Optimization**, **Live Scheduler Tuning Patching**, **Interactive Account Settings Profile Controls**, and **Enhanced SQL Warehouse Remote Error Formatting**.

### ✨ Features & Enhancements

#### Airflow Scheduler Storage Cost & Polling Optimization
- **Dynamic Scheduler Interval Tuning ([`manager.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/services/airflow/manager.py), [`manifests.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/services/airflow/manifests.py))**: Added configurable DAG directory list intervals (`AIRFLOW__SCHEDULER__DAG_DIR_LIST_INTERVAL`, default 300s), min file processing intervals (`AIRFLOW__SCHEDULER__MIN_FILE_PROCESS_INTERVAL`, default 120s), and parsing process concurrency (`AIRFLOW__SCHEDULER__PARSING_PROCESSES`, default 2) to drastically cut Azure Files transaction costs and IOPS load.
- **Live Deployment Patching ([`manager.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/services/airflow/manager.py), [`account_routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/workspace/account_routes.py))**: Added `update_scheduler_tuning` to dynamically patch running Airflow scheduler deployments on Kubernetes in real time without downtime.

#### Account Settings UI & Profiles
- **Tuning Profiles & Progressive Disclosure ([`AccountSettingsPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/pages/account/AccountSettingsPage.tsx), [`accountSettingsApi.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/lib/accountSettingsApi.ts))**: Introduced dedicated "Airflow Scheduler & Storage Optimization" section with 4 tuning presets (Cost-Optimized, Balanced, High-Frequency, Custom) and fine-grained controls for file scan frequency and parsing worker concurrency.

#### Compute & SQL Warehouse Improvements
- **Compute DuckDB Runtime Packaging ([`Dockerfile.compute-duckdb`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/Dockerfile.compute-duckdb))**: Baked `pytz` into `compute-duckdb` container image for timezone-aware query transformations.
- **Remote Query Error Detail Extraction ([`duckdb_adapter.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/engine/duckdb_adapter.py))**: Extracts structured backend exception payloads (`detail`) when remote warehouse daemon queries encounter failures, providing clearer feedback in SQL Studio.

---

## [0.15.1] - 2026-10-22

### 🚀 Highlights

CompassX `0.15.1` introduces **Kubernetes Service Auto-Provisioning for Containerized Warehouses**, **Eager Pod Readiness Polling**, **Fault-Tolerant Daemon Setup SQL Execution**, **Lazy Catalog Table Resolution**, and **Enhanced Query Explain Error Bubbling**.

### ✨ Features & Enhancements

#### Kubernetes Service Auto-Provisioning & DNS Routing
- **Automatic ClusterIP Service Management ([`pod_orchestrator.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/warehouse/pod_orchestrator.py))**: Automatically creates and cleans up namespaced `compassx-{runtime_id}` ClusterIP Kubernetes Services with port mappings (8080 for DuckDB, 8123/9000 for ClickHouse), ensuring reliable intra-cluster DNS routing (`http://compassx-{runtime_id}.{ns}.svc.cluster.local`) across Kubernetes cloud environments.
- **Boot Readiness Synchronization ([`pod_orchestrator.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/warehouse/pod_orchestrator.py))**: Implemented eager readiness health polling upon warehouse pod creation, preventing immediate user queries from encountering connection drops while the daemon container initializes.

#### Warehouse Compute Daemon Fault Tolerance
- **Resilient Setup SQL Ingestion ([`server.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/services/warehouse_daemon/server.py))**: Wrapped per-statement table registrations and extensions in `try...except` error handlers, ensuring non-fatal setup warnings do not fail query execution or explanation.

#### Query Execution & Catalog Performance
- **Lazy Catalog Table Resolution ([`duckdb_resolver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/catalog/duckdb_resolver.py), [`executor.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/query/executor.py))**: Optimized `build_duckdb_catalog_plan` to accept the query string and only construct scan plans for Iceberg/Delta tables actually referenced in the query, significantly reducing cold query latency and remote metadata scans.
- **Robust Explain Error Bubbling ([`duckdb_adapter.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/engine/duckdb_adapter.py))**: Surfaced explicit JSON error payloads and HTTP error details when explaining query execution plans via remote warehouse pods.

---

## [0.15.0] - 2026-10-21

### 🚀 Highlights

CompassX `0.15.0` introduces **Containerized Multi-Engine SQL Warehouses (DuckDB Compute Daemon & ClickHouse)**, **Automated Warehouse Pod Lifecycle Management & Readiness Polling**, **Workspace Default Warehouse Scoping & Auto-Resolution**, and **Interactive Studio & Editor Default Indicators**.

### ✨ Features & Enhancements

#### Containerized SQL Warehouse Architecture & Daemon Service
- **FastAPI DuckDB Warehouse Daemon ([`server.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/services/warehouse_daemon/server.py), [`Dockerfile.compute-duckdb`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/Dockerfile.compute-duckdb))**: Introduces a high-performance REST execution interface for isolated DuckDB compute containers, exposing `/healthz`, `/v1/query` with execution timeouts, dynamic thread/memory limits, JSON query profiling, and live query cancellation handles.
- **Remote Warehouse Dispatch with In-Process Fallback ([`duckdb_adapter.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/engine/duckdb_adapter.py), [`router.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/engine/router.py))**: Updated `DuckDBAdapter` to route query execution, query explanation, health checking, and query cancellation to containerized warehouse endpoints via HTTP, while falling back gracefully to in-process execution if pods are unreachable.

#### Warehouse Pod Orchestration & Lifecycle Automation
- **Platform Driver Pod Orchestration ([`pod_orchestrator.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/warehouse/pod_orchestrator.py), [`routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/routes.py))**: Implemented `WarehousePodOrchestrator` to automatically build `RuntimeSpec` configurations, allocate memory/CPU resource policies, and provision, start, stop, delete, and health-poll warehouse pods across Docker Compose and Kubernetes cloud profiles.
- **On-Demand Auto-Resumption ([`routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/routes.py))**: SQL execution automatically wakes up and provisions suspended or stopped warehouses on demand before running queries.

#### Database Persistence & Default Warehouse Auto-Resolution
- **Alembic Schema Migration ([`0010_sql_warehouse_container_support.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/alembic_system/versions/0010_sql_warehouse_container_support.py), [`models.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/models.py))**: Added `is_default`, `runtime_id`, and `endpoint_url` columns to `sql_warehouse_warehouses` with schema inspection for both compute and default schemas.
- **Default Warehouse Management ([`manager.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sql_warehouse/warehouse/manager.py), [`workspace_defaults.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/compute/services/workspace_defaults.py))**: First created warehouse in any workspace automatically becomes default; allows setting default via `POST /api/v1/warehouses/{id}/set-default`; queries without `warehouse_id` automatically resolve to the workspace default warehouse.

#### Frontend SQL Studio & Editor Enhancements
- **Default Warehouse UI & Action ([`SqlWarehousePage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/sql_warehouse/SqlWarehousePage.tsx))**: Added visual "DEFAULT" pill badge in warehouse lists and one-click star action to designate any warehouse as the active workspace default.
- **Modular Editor Selector ([`ModularSqlEditor.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/sql_warehouse/components/ModularSqlEditor.tsx))**: Enhanced warehouse dropdown selector with engine type display and `[Default]` tags, automatically syncing with the default warehouse on workspace load.

---

## [0.14.10] - 2026-10-21

### 🚀 Highlights

CompassX `0.14.10` introduces **Persistent AI Agent Session Storage & State Continuity**, **Automated Conversation Tracking & Brain Reattachment**, **Structured Transcript Log Ingestion**, and **Driver-Agnostic Tmux Execution**.

### ✨ Features & Enhancements

#### Persistent AI Agent Storage & Conversation Continuity
- **Persistent Agent Volume Mounting ([`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/docker_driver.py), [`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py), [`app_dev_routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/routes/app_dev_routes.py))**: Added dedicated persistent storage mapping for agent homes (`/root/.gemini`, `/root/.pi`, `/root/.opencode`) across Docker sandbox containers and Kubernetes developer pods, ensuring OAuth credentials, brain artifacts, and conversation history survive container restarts.
- **Conversation State Tracking & Seamless Reattachment ([`dev_session_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/dev_session_service.py), [`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/docker_driver.py), [`k8s_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/k8s_driver.py))**: Automatically captures and records the active conversation ID in `/root/.gemini/sessions/{session.id}.conv_id` upon session launch, automatically passing `--conversation <conv_id>` when resuming sessions to restore the exact agent state and conversation history.
- **Structured Transcript Log Parsing ([`omnigent_dev_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/omnigent_dev_service.py))**: Ingests Antigravity `transcript.jsonl` logs directly into structured user turns and assistant tool call event histories, providing accurate, high-fidelity message streams in Studio view.
- **Driver-Agnostic Tmux Command Dispatch ([`omnigent_dev_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/omnigent_dev_service.py))**: Replaced hardcoded Docker CLI subprocess invocations with `dev_driver.exec_command_in_dev`, enabling reliable tmux session management, prompt delivery, and pane capture across both Docker and Kubernetes cloud deployment profiles.

---

## [0.14.9] - 2026-10-20

### 🚀 Highlights

CompassX `0.14.9` introduces **Sandbox Dev-Driver Execution Timeouts**, **Concurrent Dependency Lock Coordination**, **Piped Script Failure Detection**, and **Frontend Startup Wizard Dismissal Controls**.

### ✨ Features & Enhancements

#### Sandbox Dev-Driver Execution Timeouts & Lock Coordination
- **Driver Execution Timeouts ([`base.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/base.py), [`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/docker_driver.py), [`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py), [`local_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/local_driver.py))**: Added configurable `timeout` support across all dev drivers for commands executed in developer sandboxes.
- **Concurrent Dependency Installation Protection ([`omnigent_dev_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/omnigent_dev_service.py))**: Implemented container process inspection (`is_busy`) in `OmnigentDevService` to detect background package installation (`npm install`, `pip install`) and wait gracefully up to 270s, preventing file lock corruption and duplicate parallel installs.
- **Piped Install Return Code Validation ([`omnigent_dev_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/omnigent_dev_service.py))**: Integrated `${PIPESTATUS[0]}` checks in installation scripts to ensure that pipe redirection to `/tmp/workspace_setup.log` does not mask install failures, setting explicit `__CX_INSTALL_FAILED__` markers.

#### Frontend Startup Wizard & Timeout Handling
- **Startup Wizard Close / Dismiss ([`LivePreviewCanvas.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/components/build/LivePreviewCanvas.tsx), [`AppBuildPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/pages/AppBuildPage.tsx))**: Added a dedicated "Close" button to the startup overlay, allowing developers to close the 4-step wizard at any time to inspect their workspace files, code, or terminal.
- **Client-Side Timeout Extensions ([`useApps.ts`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/hooks/useApps.ts))**: Extended client Axios request timeouts to 300s for dependency installations and arbitrary command execution, and 120s for starting dev runtimes.

---

## [0.14.8] - 2026-10-19

### 🚀 Highlights

CompassX `0.14.8` introduces an **Intelligent Application Framework Detector**, **Automated Multi-Framework Dev-Runner Configuration**, **Sensitive Token Sanitization**, and **Idempotent Alembic Database Migrations**.

### ✨ Features & Enhancements

#### Intelligent Application Framework Detection & Dev-Runner
- **Framework Detector Subsystem ([`framework_detector/`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/framework_detector/))**: Added modular and standalone framework inspection (`detector.py`, `frontend_detector.py`, `backend_detector.py`, `manifest_detector.py`, `detect_framework_standalone.py`) to accurately resolve frontend (Vite, Next.js, React, Vue, HTML), backend (FastAPI, Flask, Streamlit, Django), and custom `app.yaml` manifests.
- **Dev-Runner Dynamic Configuration ([`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/docker_driver.py), [`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Dev-runners now dynamically execute detected commands, patch Vite `allowedHosts: true` to prevent invalid host header errors in Kubernetes ingresses, and safely fall back to workspace `node_modules` symlinking.
- **No-Service Graceful Fallback & UI Guidance ([`omnigent_dev_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/omnigent_dev_service.py), [`AppBuildPage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/pages/AppBuildPage.tsx))**: Emits `STATUS:NO_SERVICE_DETECTED` and serves an interactive guidance page when no runnable application entry point is found, with informative feedback in the Build Page UI.
- **Sensitive Token Sanitization ([`omnigent_dev_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/omnigent_dev_service.py))**: Added `_sanitize_sensitive_output` to redact access tokens (e.g. `ghp_*`) from terminal logs, git operations, and API responses.
- **Alembic Migration Idempotency ([`0009_agent_runtime_sessions.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/alembic_system/versions/0009_agent_runtime_sessions.py))**: Added database schema reflection to prevent duplicate table/index creation errors on restarts and pre-upgrade hooks.

---

## [0.14.7] - 2026-10-19

### 🚀 Highlights

CompassX `0.14.7` introduces **PostgreSQL Multi-Replica Persistence & Workspace Scoping for Agent Runtime Sessions**, Alembic migration `0009_agent_runtime_sessions`, and session cleanup synchronization.

### ✨ Features & Enhancements

#### Agent Runtime PostgreSQL Persistence & Workspace Scoping
- **PostgreSQL Session Storage ([`models.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/models.py), [`service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/service.py))**: Transitioned Agent Runtime sessions and conversation histories from purely local JSON to primary PostgreSQL persistence (`agent_runtime_sessions` table in `system_db`) with fast in-memory caching and fallback, ensuring high availability and session durability across multi-replica backend deployments.
- **Workspace-Scoped Session Filtering ([`routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/routes.py), [`service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/agent_runtime/service.py))**: Added `workspace_id` query parameter support in session endpoints (`GET /api/v1/agents/sessions`), filtering session listings strictly to the caller's active workspace scope.
- **Alembic Migration & Lifespan Verification ([`0009_agent_runtime_sessions.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/alembic_system/versions/0009_agent_runtime_sessions.py), [`main.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/main.py))**: Added Alembic system revision `0009_agent_runtime_sessions` and startup schema auto-verification with indexing on `workspace_id` and `sandbox_id`.
- **Unit Test Coverage ([`test_agent_runtime.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/tests/test_agent_runtime.py))**: Added unit tests verifying multi-workspace session isolation and filtering.

---

## [0.14.6] - 2026-10-18

### 🚀 Highlights

CompassX `0.14.6` introduces **Fullstack App Gateway Streaming SSE & MCP Support**, **Subshell Static Dir Resolution Fixes**, and **App Root Discovery Guarding**.

### ✨ Features & Enhancements

#### Gateway SSE Streaming & App Root Discovery
- **Gateway SSE / MCP Streaming Proxy ([`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Extended `is_api_req` to include `/mcp`, `/sse`, `/messages`, and `/tools`. Added unbuffered line-by-line SSE flushing with `Cache-Control: no-cache`, `Connection: keep-alive`, and `X-Accel-Buffering: no` in the Python fullstack gateway, and extended timeouts to 3600s for persistent event streams.
- **Root Directory Discovery Guard ([`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/docker_driver.py), [`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Guarded subfolder root iteration so projects already containing `frontend`, `backend`, `client`, `web`, `ui`, `package.json`, or entrypoint scripts at the root level are not erroneously recursed into nested directories.
- **Subshell Static Directory Scoping ([`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Lifted `STATIC_DIR` assignment outside of subshell parentheses in the build script so static directories (`dist`/`build`) are correctly populated in the environment.
- **Cross-Profile Driver Unit Tests ([`test_cross_profile_dev_drivers.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/tests/test_cross_profile_dev_drivers.py))**: Added unit tests validating the discovery guard logic for `KubernetesAppDriver`.

---

## [0.14.5] - 2026-10-18

### 🚀 Highlights

CompassX `0.14.5` introduces **Canonical GHCR Image Fallbacks for App Dev Sandboxes & Workspaces**, resolving pod image pull errors in Kubernetes environments, and fixes fullstack app gateway shell script EOF formatting.

### ✨ Features & Enhancements

#### App Dev Sandbox & Runtime Driver Image Resolution
- **Canonical GHCR Sandbox Host Image ([`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py), [`app_dev_routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/routes/app_dev_routes.py))**: Configured `DEFAULT_SANDBOX_IMAGE = "ghcr.io/compassx-platform/compassx-sandbox-host:latest"` as the standard fallback image across `KubernetesAppDriver`, `KubernetesDevDriver`, and dev sandbox provisioning, preventing image pull failures when `COMPASSX_SANDBOX_IMAGE` is unset.
- **Gateway Script EOF Fix ([`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Fixed a syntax error in the python fullstack gateway inline heredoc script delimiter.
- **Driver Unit Tests ([`test_cross_profile_dev_drivers.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/tests/test_cross_profile_dev_drivers.py))**: Updated cross-profile dev driver unit tests to assert canonical GHCR sandbox host image resolution.

---

## [0.14.4] - 2026-10-18

### 🚀 Highlights

CompassX `0.14.4` introduces **Automated Scale-to-Zero Auto-Suspension for Databricks Omnigent Server**, **Activity Touch Reconciliation across Dev Sandboxes and Sessions**, and **AI Gateway Remote MCP Server Routing Alignment**.

### ✨ Features & Enhancements

#### Databricks Omnigent Server Auto-Suspension & Scale-to-Zero
- **Unified Idle Sweeper Integration ([`sandbox_reaper_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/sandbox_reaper_service.py))**: Extended the Unified Reaper Service with `_sync_sweep_idle_omnigent_server` to automatically detect Omnigent Server inactivity (> 30 minutes idle with 0 active dev workspaces, 0 online hosts, and 0 running tasks) and safely suspend compute (scaling K8s deployment to 0 replicas / stopping Docker container) while preserving all persistent volumes and data.
- **Compute Suspension & Resume APIs ([`manager.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/services/omnigent/manager.py), [`router.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/services/omnigent/router.py))**: Added `suspend()` method, updated `stop()`, and added new POST endpoints `/api/v1/services/omnigent/suspend` and `/api/v1/services/omnigent/resume` with deployment replica state tracking and suspended status reporting.
- **Activity Touch Hooks ([`app_dev_routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/routes/app_dev_routes.py), [`omnigent_dev_service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/omnigent_dev_service.py))**: Wired `touch_omnigent_activity()` into dev sandbox interactions, workspace touches, and start/resume requests to ensure idle timers reset transparently during active development.

#### AI Gateway Remote MCP Routing
- **Server URL Normalization ([`omnigent_sync.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/ai_gateway/mcp/omnigent_sync.py))**: Fixed remote MCP server endpoints to route correctly through the CompassX AI Gateway `/api/v1/ai-gateway/mcp/servers/{name}/sse` proxy and updated `EAM_MCP` endpoint resolution.

---

## [0.14.3] - 2026-10-17

### 🚀 Highlights

CompassX `0.14.3` introduces **Interactive CLI Sandbox Terminal Integration & Headless Agent Execution**, featuring streamlined PTY streaming for AI coding harnesses (`agy`, `antigravity`, `pi`, `opencode`), tmux persistent sessions, banner suppression for native TUIs, and maximized full-height terminal viewports.

### ✨ Features & Enhancements

#### Agent Sandbox Terminal Integration & Interactive CLI Mode
- **Native TUI & Agent Streaming ([`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/docker_driver.py), [`k8s_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/k8s_driver.py))**: Enhanced `open_terminal_stream` to automatically route `agent` and `session_id` query parameters directly into container/pod execution. Configured session attachment with `tmux` for persistent background workflows and set proper non-interactive/workspace trust flags.
- **WebSocket Protocol Extension ([`routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/routes.py), [`service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/service.py))**: Extended `/api/v1/sandboxes/{id}/terminal/ws` endpoint with `agent` and `session_id` parameters. Suppressed the connection welcome banner during interactive agent CLI sessions to preserve TUI rendering integrity.
- **Terminal UI Clean Layout ([`SandboxTerminal.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/components/sandbox/SandboxTerminal.tsx), [`OmnigentChatPanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/components/build/OmnigentChatPanel.tsx))**: Propagated active agent and session metadata from `OmnigentChatPanel` into `SandboxTerminal`. Automatically hid the bottom generic command prompt bar when running interactive CLI agents, maximizing terminal screen estate for agent output.

---

## [0.14.2] - 2026-10-15

### 🚀 Highlights

CompassX `0.14.2` introduces **Streamable HTTP MCP Protocol Support (Spec 2025-03-26)** with direct POST endpoints for Antigravity CLI and modern MCP clients.

### ✨ Features & Enhancements

#### Streamable HTTP MCP Endpoints
- **Spec 2025-03-26 Compliance ([`mcp_routes.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/ai_gateway/routes/mcp_routes.py), [`sse_server.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/ai_gateway/mcp/sse_server.py))**: Implemented direct `POST /api/v1/mcp/sse/{server_id}` and `POST /api/v1/mcp/stream/{server_id}` endpoints accepting JSON-RPC messages and responding with Server-Sent Events (SSE) or streaming chunks, enabling instant compatibility with Antigravity CLI and modern MCP tooling.
- **Bi-directional Session Framing**: Added robust transport framing supporting both stateless request-response MCP calls and stateful bi-directional session channels with auto-generated session IDs.

---

## [0.14.1] - 2026-10-15

### 🚀 Highlights

CompassX `0.14.1` introduces **Antigravity CLI Toolbox Resilience & Non-Root Workspace Trust**, **Decoupled Local SQLite State from CIFS/Azure Files**, and **Extended MCP Config & Sandbox Driver Seeding**.

### ✨ Features & Enhancements

#### Antigravity CLI Sandbox Stability & Workspace Trust
- **Workspace Trust & Permissions ([`Dockerfile.sandbox-host`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/Dockerfile.sandbox-host), [`k8s_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/k8s_driver.py), [`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/docker_driver.py))**: Seeded non-root workspace trust and environment configurations to prevent premature toolbox terminations and permission errors when launching AI coding harnesses.
- **Rootfs & Database CIFS Decoupling ([`kubernetes_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/services/drivers/kubernetes_driver.py))**: Eliminated CIFS symlinking of `/root/.gemini` to local volumes, resolving SQLite lock timeouts and stale file handles on network-attached storage.

#### Extended MCP Protocol & Driver Seeding
- **Omnigent MCP Sync ([`omnigent_sync.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/ai_gateway/mcp/omnigent_sync.py))**: Added dual support for `serverUrl` and `url` keys in remote MCP server definitions and decoupled local tool rootfs caches from CIFS shares.
- **Sandbox MCP Seeding ([`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/docker_driver.py), [`k8s_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/k8s_driver.py))**: Pre-seeded MCP configurations automatically during sandbox provisioning.

---

## [0.14.0] - 2026-10-15

### 🚀 Highlights

CompassX `0.14.0` introduces **Automatic Antigravity & Gemini Auth Synchronization across Compute Sandboxes**, ensuring seamless, transparent authentication for CLI agents and interactive tools across both Docker and Kubernetes runtime drivers.

### ✨ Features & Enhancements

#### Automatic Antigravity / Gemini Auth Synchronization
- **Kubernetes Sandbox Driver ([`k8s_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/k8s_driver.py))**: Automatically injects and mounts user Antigravity and Gemini credentials into sandbox pods, configuring runtime environment variables and secret tokens transparently for coding harnesses and CLI utilities.
- **Docker Sandbox Driver ([`docker_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/docker_driver.py))**: Synchronizes authentication configuration into local container sandbox runtimes.

---

## [0.13.6] - 2026-10-14

### 🚀 Highlights

CompassX `0.13.6` introduces **Agent Studio UI Design System Unification**, reusing the refined `OmnigentChatPanel` with conversational agent execution, live status indicator, and seamless session management.

### ✨ Features & Enhancements

#### Agent Studio UI Design System Unification
- **Modular Chat Panel Integration ([`OmnigentChatPanel.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/apps/components/build/OmnigentChatPanel.tsx))**: Refactored the core chat panel to support generic prompt sending, session action controls, and status telemetry adaptable across App Dev and Agent Studio.
- **Agent Studio Redesign ([`AgentRuntimePage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/AgentRuntimePage.tsx))**: Replaced disparate ad-hoc controls with unified App UI components, standardized sidebars, interactive session switcher, and responsive terminal split panels.
- **Interactive Session Provisioning ([`CreateAgentSessionModal.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/components/CreateAgentSessionModal.tsx))**: Updated session creation modal styling and preset pickers to conform to platform design tokens.

---

## [0.13.5] - 2026-10-14

### 🚀 Highlights

CompassX `0.13.5` introduces **Automated GHCR Sandbox Host Image Publishing & Public OCI Metadata Linking** alongside **Workflow Dispatch Auxiliary Build Controls**.

### ✨ Features & Enhancements

#### GHCR Sandbox Host Image Publishing & Public OCI Linking
- **OCI Metadata Labels ([`Dockerfile.sandbox-host`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/Dockerfile.sandbox-host))**: Added `org.opencontainers.image.source`, `org.opencontainers.image.description`, and `org.opencontainers.image.licenses` labels linking `compassx-sandbox-host` directly to the public GitHub repository.
- **Workflow Dispatch Auxiliary Force Flag ([`.github/workflows/release.yml`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/.github/workflows/release.yml))**: Added `force_auxiliary` input flag and change detection to guarantee auxiliary container builds on release triggers.

---

## [0.13.4] - 2026-10-14

### 🚀 Highlights

CompassX `0.13.4` introduces **Sandbox Contract Lifecycle Enforcement & Container Diagnostics**, **Automated Sandbox Host Auxiliary Build Pipeline**, and **Enhanced Agent Runtime Console UX**.

### ✨ Features & Enhancements

#### Sandbox Contract Lifecycle & Container Diagnostics
- **Kubernetes Sandbox Diagnostics ([`k8s_driver.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/drivers/k8s_driver.py))**: Enhanced container lifecycle diagnostics to detect `ImagePullBackOff`, `CrashLoopBackOff`, and container termination exit codes with precise root cause error messages.
- **Strict Readiness & Timeout Handling ([`service.py`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/backend/app/sandbox/service.py))**: Enforced robust sandbox contract verification during startup and execution, ensuring sandboxes transition cleanly between provisioning, ready, and failed states.

#### Auxiliary Image CI Build Pipeline
- **Sandbox Host Image Automation ([`.github/workflows/release.yml`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/.github/workflows/release.yml))**: Added automated build and push steps for `compassx-sandbox-host:latest` to GitHub Container Registry as part of the release workflow.

#### Enhanced Agent Runtime Console UX
- **Interactive Session Management ([`AgentRuntimePage.tsx`](file:///d:/vishal_vora/personal/external_compass/repos/compassx/frontend/src/modules/agents/pages/AgentRuntimePage.tsx))**: Upgraded session cards with live telemetry badges, direct sandbox terminal tab integration, and quick session termination controls.

---

## [0.13.3] - 2026-10-13

### 🚀 Highlights

CompassX `0.13.3` introduces the **Dedicated Agent Runtime Service & API**, **Agent Runtime Frontend Management Console & Navigation**, and **Sandbox Preset Polish**.

### ✨ Features & Enhancements

#### Dedicated Agent Runtime Service & API
- **Modular Agent Runtime Backend (`backend/app/agent_runtime/`)**: Added dedicated `service.py`, `models.py`, and `routes.py` providing session lifecycle management, active execution tracking, and driver abstraction for agent execution environments.
- **Agent Runtime Endpoints Mounted (`backend/app/main.py`)**: Mounted `/api/v1/agent-runtime` routes into the core FastAPI application.
- **Comprehensive Agent Runtime Unit Tests (`backend/tests/test_agent_runtime.py`)**: Added full unit test suite covering session provisioning, execution telemetry, and lifecycle cleanup.

#### Agent Runtime Frontend Management Console & Navigation
- **Dedicated Agent Runtime Route & Console (`AgentRuntimePage.tsx`, `App.tsx`)**: Created `/agent-runtime` and `/agent-runtime/:sessionId` interactive console with live telemetry, session controls, and inspection.
- **Interactive Session Creation Modal (`CreateAgentSessionModal.tsx`)**: Added modal for launching agent sessions with customizable runtime drivers, timeout limits, and memory policies.
- **Platform Navigation Integration (`appNavigation.ts`)**: Added "Agent Runtime" under the "AI & Meaning" navigation group with dedicated terminal square iconography.

#### Sandbox Preset Polish
- **Default Sandbox Host Image (`CreateSandboxModal.jsx`, `docker_driver.py`)**: Defaulted new sandbox creation to pinned `compassx-sandbox-host:latest` and deprecated legacy remote omnigent host references.

---

## [0.13.2] - 2026-10-13

### 🚀 Highlights

CompassX `0.13.2` introduces the **In-House Pinned Sandbox Host Runtime Container**, **Dedicated Fullscreen Compute Sandbox Terminal View**, and **Compute Sandboxes Table Interactive Navigation**.

### ✨ Features & Enhancements

#### In-House Pinned Sandbox Host Runtime
- **Dedicated Multi-Tool Sandbox Host Image (`backend/Dockerfile.sandbox-host`)**: Pinned base image `compassx-sandbox-host:latest` with pre-installed Node.js 22 LTS, Python 3.12, system build essentials, curl, git, procps, and popular agent CLIs.
- **Consistent Driver Image Defaults (`k8s_driver.py`, `docker_driver.py`, `app_dev_routes.py`)**: Updated Kubernetes and Docker sandbox drivers as well as app dev routes to default to the pinned in-house sandbox host image rather than unpinned external base images.
- **Cross-Profile Dev Drivers Testing (`test_cross_profile_dev_drivers.py`, `test_sandbox.py`)**: Verified seamless driver image selection, terminal command invocation, and lifecycle across both Docker and Kubernetes profiles.

#### Dedicated Fullscreen Compute Sandbox Terminal View
- **Fullscreen Terminal Route (`ComputeSandboxTerminalPage.tsx`, `App.tsx`)**: Added dedicated `/compute/sandboxes/:sandboxId/terminal` route offering an immersive fullscreen terminal experience with live status telemetry, copy-ID, quick start/stop controls, and external service links.
- **URL Tab Persistence in Compute (`ComputePage.tsx`)**: Synchronized active tabs with URL query parameters (`?tab=sandboxes`) for consistent deep-linking and browser navigation.
- **Interactive Sandboxes Table UX (`ComputeSandboxesTable.jsx`)**: Enabled table row clicks and action buttons to open the dedicated fullscreen sandbox terminal view directly.

---

## [0.13.1] - 2026-10-13

### 🚀 Highlights

CompassX `0.13.1` introduces **Interactive Multi-Runtime Sandbox Terminal & PTY Streaming**, **Unified In-Browser Terminal UI for Compute Sandboxes**, and **Agent Runtime Sandbox Lifecycle Enhancements**.

### ✨ Features & Enhancements

#### Interactive Multi-Runtime Sandbox Terminal & PTY Streaming
- **Generic WebSocket Terminal Endpoint (`sandbox/routes.py`, `sandbox/service.py`)**: Added `/sandboxes/{sandbox_id}/terminal/ws` providing bidirectional, sub-millisecond PTY streaming into any compute sandbox across Kubernetes pods, Docker containers, and local processes.
- **Dynamic Terminal Resize Handling (`k8s_driver.py`, `docker_driver.py`)**: Implemented dynamic terminal window resizing (`resize_terminal`) on both Kubernetes executive channels and Docker/POSIX PTY processes based on viewport dimensions.
- **Universal Session Attachment (`interfaces.py`)**: Added `open_terminal_stream` and `resize_terminal` contracts to `SandboxDriver` interface, unifying interactive console access across all compute environments.

#### Unified In-Browser Terminal UI for Compute Sandboxes
- **Decoupled Terminal Component (`SandboxTerminal.tsx`)**: Created reusable, decoupled terminal component with connection state tracking, automatic reconnection, command bar, and smooth layout resizing.
- **Compute Sandboxes Console Drawer (`ComputeSandboxesTable.jsx`, `CreateSandboxModal.jsx`)**: Added interactive Terminal launch button and slide-out console drawer directly to the compute sandboxes management view.

#### Agent Runtime Sandbox Lifecycle Verification
- **Automated Agent Runtime Tests (`test_sandbox.py`)**: Added end-to-end sandbox lifecycle tests verifying provisioning, execution, and cleanup of Agent Runtime container sandboxes.

---

## [0.12.33] - 2026-10-11

### 🚀 Highlights

CompassX `0.12.33` introduces **Automatic Workspace Worktree Seeding & Default Isolation**, **Dynamic Kubernetes Ingress Provisioning with Let's Encrypt TLS**, and **Refined Workspace Branch Alignment**.

### ✨ Features & Enhancements

#### Automatic Workspace Worktree Seeding & Isolation
- **Auto-Provisioned Initial Dev Workspace (`omnigent_dev_service.py`)**: Automatically provisions and seeds an initial development workspace `workspace-1` (tracking `dev/workspace-1`) alongside the `default` workspace during Phase 1 verification, guaranteeing immediate isolation for code edits and AI builds.
- **Consistent Workspace Info Resolution (`omnigent_dev_service.py`)**: Standardized `_resolve_workspace_info` across all build and runtime execution stages to accurately determine target workspace IDs, paths, and branch names.

#### Dynamic Kubernetes Ingress & TLS Management
- **Automated Ingress with Let's Encrypt (`ingress_service.py`, `app_routes.py`)**: Implemented `ensure_app_ingress` to dynamically provision and reconcile Ingress resources with `cert-manager` TLS certificates for both app production (`{slug}.{base_domain}`) and development (`{slug}-dev.{base_domain}`) hostnames.
- **Path and Subdomain Routing (`ingress_service.py`)**: Added support for both root host mapping and `/apps/{slug}` prefix path routing to ensure dev previews are accessible regardless of ingress routing topology.

#### Workspace Branch Alignment & UI Indicators
- **Base Branch Alignment (`kubernetes_driver.py`, `docker_driver.py`)**: Aligned the `default` workspace branch fallback to target `git_ref` (e.g. `main`) instead of `dev/default`, preventing branch detachment.
- **Sandbox Selector Branch Labeling (`SandboxSelector.tsx`)**: Dynamic active branch labeling in the sandbox selector dropdown accurately reflects the base repository branch for `default` and feature branches (`dev/{name}`) for active sandboxes.

---

## [0.12.32] - 2026-10-10

### 🚀 Highlights

CompassX `0.12.32` introduces **Multi-Channel In-Pod Log Aggregation**, **10-Second Health-Check Polling with Auto Log Fallback**, and **Extended Sandbox Initialization Timeouts**.

### ✨ Features & Enhancements

#### Multi-Channel In-Pod Log Aggregation
- **Structured Multi-Service Log Collection (`kubernetes_driver.py`, `docker_driver.py`)**: `get_dev_logs` collects and formats runtime logs across all container subsystems (Workspace Setup Phases, Application Supervisor, Backend Server, Frontend Server, and Caddy / Gateway Proxy) into clear, partitioned sections.
- **Container Log Deduplication (`kubernetes_driver.py`, `docker_driver.py`)**: Filters out raw container `tail -f` noise and formats live pod / docker container stdout alongside in-pod file logs.

#### Resilient Health-Check Polling & Automated Error Diagnostics
- **10-Second Readiness Polling Loop (`omnigent_dev_service.py`)**: Replaced single-shot sleep with iterative 10-second polling across gateway (`8080`), backend API (`8000`), and web UI (`3000`/`5173`) ports to accommodate slow server cold-starts.
- **Automatic Error Diagnostic Fallback (`omnigent_dev_service.py`)**: If dev services do not respond within the polling window, automatically captures and appends the last 15 lines of `/tmp/app_backend.log`, `/tmp/app_frontend.log`, and `/tmp/auto_start.log` directly into Phase 4 setup logs.

#### Sandbox Provisioning Resiliency
- **Extended Init Script Timeout (`models.py`)**: Increased default sandbox `InitScript` timeout from 120s to 600s, ensuring large monorepo builds, dependency installations, and complex setup scripts complete without premature timeouts.

---

## [0.12.31] - 2026-10-10

### 🚀 Highlights

CompassX `0.12.31` introduces **App Slug-Aware Pod Resolution**, **Dynamic Fallback Workspace Resolution**, **Combined Environment Variable Propagation**, and **Base64-Protected In-Pod Auto-Start Gateway Proxy**.

### ✨ Features & Enhancements

#### App Slug-Aware Pod Resolution & Resilient Workspace Directory Discovery
- **App Slug-Aware Pod Locator (`kubernetes_driver.py`)**: Enhanced `_find_running_pod_name` to search dev sandbox pods by both ID (`clean_id`, `raw_uuid`) and `app_slug` prefix across standard label selectors and pod name heuristics.
- **Dynamic Non-Empty Workspace Discovery (`kubernetes_driver.py`)**: `exec_command_in_dev` checks directory non-emptiness dynamically and auto-resolves subdirectories in `/workspaces`, `/workspace`, and `/app` before defaulting, preventing empty directory execution errors.

#### Combined App Config & Manifest Environment Propagation
- **Combined Variable Export (`omnigent_dev_service.py`)**: Seamlessly aggregates environment variables configured in App Settings (`app.config.env_vars`) and declared in `app.yaml`/`app.yml` manifest files (`env`/`environment`/`env_vars`), exporting them across runtime and dev service executions.
- **Persistent Profile Exports (`app_dev_routes.py`)**: Automatically mirrors `/workspace/.env` into `/etc/profile.d/compassx_env.sh` and bash startup profiles, ensuring interactive terminal and background tasks inherit custom environment variables.

#### Base64-Protected In-Pod Auto-Start Runtime
- **Robust Auto-Start Gateway Proxy (`app_dev_routes.py`)**: Re-encoded in-pod auto-start proxy script via base64 payload to eliminate bash escaping and multiline string syntax parsing errors during container bootstrap.
- **Non-Failing Dependency Installation (`app_dev_routes.py`)**: Guarded `pip install -r requirements.txt` with existence checks so workspaces without python requirements proceed directly to JavaScript package installation.

---

## [0.12.30] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.30` introduces **Automated Error Inspection & Interactive Log Drawer Auto-Open** and **Resilient Multi-Stage Failure Recovery in App Studio**.

### ✨ Features & Enhancements

#### Automated Error Inspection & Log Drawer Auto-Open
- **Automatic Log Expansion on Failure (`AppBuildPage.tsx`, `LivePreviewCanvas.tsx`)**: Whenever any pipeline phase (Code Verification, Dependency Installation, or Application Startup) fails or returns an error, the build error message is captured, the step is halted, and the interactive terminal log viewer is automatically opened and expanded.
- **Fail-Fast Stage Gating (`AppBuildPage.tsx`)**: Explicitly checks `res.success === false` across all build mutations, preventing accidental progression into subsequent phases when pre-requisite build tasks encounter non-zero exits or errors.

---

## [0.12.29] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.29` introduces **Dynamic Custom App Environment Variable Injection**, **Optimized Live Preview Reachability Probing**, and **Seamless Iframe Transition Handling**.

### ✨ Features & Enhancements

#### Dynamic Custom App Environment Variable Injection
- **App Settings Environment Variable Propagation (`kubernetes_driver.py`, `omnigent_dev_service.py`)**: Automatically parses custom environment variables configured in App Settings (`app.config.env_vars`, `app.config.environment`, `app.config.env`) across dictionaries, list of key/value pairs, and raw key=value strings.
- **Container Spec & Runtime Injection (`kubernetes_driver.py`, `omnigent_dev_service.py`)**: Injects all custom variables directly into Kubernetes container pod definitions (`client.V1EnvVar`) and pre-exports them in shell execution scripts and `app.yaml` service runners.

#### Optimized Live Preview & Iframe Transitions
- **Short-Circuited Reachability Probing (`LivePreviewCanvas.tsx`)**: Eliminates redundant polling loops once the sandbox dev server is confirmed reachable.
- **Smooth Iframe Reload Handling (`LivePreviewCanvas.tsx`)**: Tracks reload keys using persistent component references, preventing unwanted flashing and flickering during live preview updates.

---

## [0.12.28] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.28` introduces **Comprehensive Vite 5/6 Allowed Hosts & Server Configuration Injection** and **Universal Sandbox Cross-Origin Preview Support**.

### ✨ Features & Enhancements

#### Vite 5/6 Allowed Hosts & Sandbox Server Injection
- **Universal Vite Server Configuration (`omnigent_dev_service.py`)**: Automatically scans and updates all Vite configuration file variants (`vite.config.ts`, `vite.config.js`, `vite.config.mjs`, `vite.config.cjs`, `vite.config.mts`) during repository preparation and dependency installation.
- **Zero-Block Host Security Bypass**: Injects `server: { host: "0.0.0.0", allowedHosts: true, cors: true }` and overrides restrictive `allowedHosts` arrays or missing `server:` blocks, eliminating Vite 6 "Blocked request: The requested host is not allowed" errors across reverse proxy, ingress, and iframe live previews.

---

## [0.12.27] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.27` introduces **Multi-Variant Sandbox Pod Locator & Identifier Resolution**, **App Manifest Execution Feedback Reporting**, and **PostgreSQL Connection Pool Recycling**.

### ✨ Features & Enhancements

#### Multi-Variant Sandbox Pod Locator & Identifier Resolution
- **Broad Variant Sandbox Pod Matching (`kubernetes_driver.py`)**: Enhanced pod discovery in Kubernetes runtime drivers to reliably match all sandbox ID variants (`clean_id`, `raw_uuid`, `underscore_id`, `compassx-sb-dev-app-{raw_uuid}`, prefix labels and annotations).
- **Zero-Failure Terminal & Exec Resolution (`kubernetes_driver.py`)**: Resolves terminal connections, code synchronization, and dev supervisor execution commands across sandboxes launched with raw UUID schemas.

#### Manifest Execution Feedback
- **Structured Execution Status Reporting (`omnigent_dev_service.py`)**: Directly captures output logs, success markers, and error messages from `app.yaml`/`app.yml` execution pipelines, providing clear user feedback in App Studio builds.

---

## [0.12.26] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.26` introduces **Antigravity Non-Interactive Workspace Trust Configuration**, **Full 4-Step Auto-Progression Pipeline in App Studio**, and **Enhanced Workspace Seeding for Terminal CLI Agents**.

### ✨ Features & Enhancements

#### Antigravity Workspace Trust & Non-Interactive CLI Setup
- **Automated Workspace Trust Configuration (`docker_driver.py`, `kubernetes_driver.py`)**: Pre-configures `trustedFolders` and `trustedWorkspaces` (`trustAllWorkspaces: true`) across `/root/.gemini/antigravity/`, `/root/.gemini/antigravity-cli/`, `/root/.config/antigravity/`, and persistent storage directories (`/workspace/.gemini_auth`, `/workspaces/.shared_auth/.gemini`), eliminating interactive workspace trust prompts when launching Antigravity in sandboxes.
- **Environment Trust Flag Exports (`docker_driver.py`, `kubernetes_driver.py`)**: Automatically exports `AGY_TRUST_ALL=true`, `ANTIGRAVITY_TRUST_ALL_WORKSPACES=true`, and `AGY_NON_INTERACTIVE=true` when launching `agy --dangerously-skip-permissions`.

#### App Studio Pipeline Auto-Progression
- **Hands-free 4-Step Build Flow (`AppBuildPage.tsx`, `LivePreviewCanvas.tsx`)**: Fully automates progression through all stages: Step 1 (Compute Provisioning) -> Step 2 (Code Verification & Sync) -> Step 3 (Dependency Installation) -> Step 4 (Application Startup & Live Preview) without requiring manual button clicks between steps.
- **Dynamic Transition States (`LivePreviewCanvas.tsx`)**: Refined step completion logic and waiting indicators to ensure smooth UI updates and continuous progress feedback during automated multi-stage builds.

---

## [0.12.25] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.25` introduces **Resilient Reverse Proxy & Dynamic App Gateway on Port 8080**, **Zero-502 Live Compilation Splash Handling**, **Automatic Heuristic Backend & Frontend Service Discovery**, and **Unified Cross-Driver Manifest Resolution**.

### ✨ Features & Enhancements

#### Resilient Reverse Proxy & App Gateway
- **Zero-502 Live Preview Gateway (`kubernetes_driver.py`, `app_dev_routes.py`)**: Implemented a built-in reverse proxy gateway listening on port 8080 that buffers incoming browser requests and serves a live loading splash page with auto-refresh while backend/frontend services initialize, eliminating 502 Bad Gateway and connection refused errors.
- **Intelligent API & Route Forwarding**: Automatically routes `/api`, `/ws`, `/docs`, and `/openapi.json` requests directly to backend services (port 8000) while proxying static and SPA route traffic to the active frontend server (port 4000).
- **Heuristic Project Discovery (`kubernetes_driver.py`, `app_dev_routes.py`)**: Automatically detects and launches Python backends (`app.py`, `main.py`, `server.py`) and Node frontend applications (`package.json`) across nested directories even when an explicit `app.yaml` manifest is not present.
- **Synchronous Manifest Resolution (`kubernetes_driver.py`)**: Enhanced `app.yaml`/`app.yml` discovery across multiple root folders (`$BASE_DIR`, `$ACTIVE_DIR`, `/workspace`, `/app`) with environment variable exports and multi-service command resolution.

---

## [0.12.24] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.24` introduces **Persistent Antigravity & AI Agent Authentication Across Sandbox Pod Restarts**, **Automated Shared Storage PVC Auto-Mounting (`compassx-shared-storage`)**, and **Bi-directional Daemonized Agent Credential Synchronization**.

### ✨ Features & Enhancements

#### Persistent Antigravity & AI Agent Authentication
- **Dual-Layer Token Persistence (`k8s_driver.py`, `app_dev_routes.py`, `kubernetes_driver.py`)**: Persists Antigravity OAuth tokens (`antigravity-oauth-token`, `oauth_creds.json`, `jetski_state.pbtxt`, `installation_id`, `config.json`, `mcp_config.json`) across container restarts by backing them up to both the persistent workspace repo volume (`/workspace/.gemini_auth`) and the cluster shared storage PVC (`/workspaces/.shared_auth/.gemini`).
- **Cluster Shared Storage PVC Auto-Mounting (`k8s_driver.py`)**: Automatically detects and mounts `compassx-shared-storage` PVC at `/workspaces` (with subPath `workspaces`) whenever present in the cluster namespace, enabling seamless cross-pod credential and asset sharing.
- **Continuous Auth Sync Daemon (`app_dev_routes.py`)**: Runs an asynchronous background sync loop in sandboxes every 5 seconds, capturing refreshed OAuth tokens and state changes in `/root/.gemini/` and syncing them instantly to persistent storage without disrupting running dev servers.
- **Terminal Session Pre-Seeding (`kubernetes_driver.py`, `docker_driver.py`)**: Automatically ensures `/root/.gemini` authentication files are restored and permissions set upon terminal attachment and exec command execution.

---

## [0.12.23] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.23` introduces **Universal Clipboard Support with Seamless Non-Secure/HTTP Fallbacks**, **Native OSC 52 Terminal Clipboard Sequence Handling**, **Enhanced Multi-Key Selection & Copy-Paste Shortcuts**, and **Tmux Driver Clipboard Integration**.

### ✨ Features & Enhancements

#### Universal Terminal Clipboard Architecture
- **Universal Clipboard Fallback Engine (`terminalClipboardWriter.ts`)**: Implemented dual-mode clipboard write/read handlers with seamless fallback to offscreen `textarea` selection and `document.execCommand('copy')` when running on non-secure origins (HTTP or direct IP addresses) where `navigator.clipboard` is restricted.
- **Native OSC 52 Protocol Support (`TerminalSession.ts`)**: Added parser hooks for OSC 52 clipboard write escape sequences (`\x1b]52;...`), allowing terminal applications like `tmux`, `vim`, `emacs`, and CLI tools to copy text directly to the user's system clipboard.
- **Enhanced Select-to-Copy & Mouse Actions (`TerminalSession.ts`, `TerminalView.tsx`)**: Auto-copy on mouse highlight and container `mouseup` triggers across both xterm buffer selections and fallback DOM text selections.
- **Multi-Key Copy/Paste Keyboard Shortcuts (`TerminalSession.ts`)**: Added support for `Ctrl+C`, `Cmd+C`, `Ctrl+Shift+C`, and `Ctrl+Insert` (copying selected text without sending `SIGINT` \x03 to terminal processes), as well as `Shift+Insert` and `Ctrl+V` for clipboard pasting.
- **Context Menu Actions (`TerminalView.tsx`)**: Direct context menu copy and paste handlers utilizing universal clipboard helpers.

#### Tmux & Container Driver Integration
- **Driver Clipboard Settings (`docker_driver.py`, `kubernetes_driver.py`)**: Configured tmux session defaults with `set -s set-clipboard on`, `set -g allow-passthrough on`, mouse drag end copy bindings, and copy-mode `y` keybindings.
- **Pre-initialized Pod Tmux Configuration (`kubernetes_driver.py`)**: Pre-populates `/root/.tmux.conf` on Kubernetes terminal session launch to ensure consistent copy-paste behavior across all pod exec sessions.

---

## [0.12.22] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.22` introduces **Automated Git Authentication & Auto-Start in Kubernetes Sandboxes**, **Robust Multi-Repo Base Detection with Remote Reconfiguration**, and **Cross-Container App Manifest Live Synchronization**.

### ✨ Features & Enhancements

#### Automated Kubernetes Sandbox Provisioning & Auto-Start
- **Authenticated Repo Init & Auto-Clone (`app_dev_routes.py`)**: Sandboxes automatically configure Git credentials (`x-access-token` for GitHub, `oauth2` for other providers), clone workspace repositories into `/workspace`, install multi-tier dependencies (`pip`, nested `npm`), and launch background process supervisors with built-in port 8080 reverse proxying.
- **Robust Base Repository Detection (`kubernetes_driver.py`)**: Detects valid Git repositories via `git rev-parse --verify HEAD` avoiding empty or stale initialized directories, and automatically updates remote origin URLs.

#### Live Manifest Synchronization
- **Live Container Manifest Sync (`app_dev_routes.py`, `omnigent_dev_service.py`)**: Updating `app.yaml` in the UI immediately broadcasts and writes the configuration into running sandbox pods (`/workspace/app.yaml`, `/workspaces/*/*/app.yaml`).
- **Extended Manifest Probing (`omnigent_dev_service.py`)**: Resolves app manifests across full container workspace hierarchies when not directly mounted on the host filesystem.

---

## [0.12.21] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.21` introduces **Full-Stack Runtime Configuration & `app.yaml` Editor in App Settings**, **Streamlined Python Reverse Proxy Sandbox Execution**, and **Real-Time Gateway Port Synchronization**.

### ✨ Features & Enhancements

#### Visual `app.yaml` & Runtime Configuration in App Details
- **Multi-Service Visual Editor (`AppDetailPage.tsx`, `useApps.ts`)**: Added dedicated configuration panels for Frontend UI Service (startup command, internal port, working directory) and Backend API Service (startup command, internal port, working directory) within App Detail Settings.
- **Custom Dependency Installer (`AppDetailPage.tsx`)**: Configurable pre-startup installation command (`npm install`, `pip install -r requirements.txt`) executing prior to service launch.
- **Port 8080 Routing Topology Visualizer (`AppDetailPage.tsx`)**: Interactive routing visualizer highlighting traffic flow (`/*` to frontend UI, `/api/*` and `/ws/*` to backend API).

#### Streamlined Sandbox Reverse Proxy Launch
- **Pure-Python Reverse Proxy Daemon (`omnigent_dev_service.py`)**: Dev sandboxes launch a lightweight zero-dependency Python reverse proxy (`/tmp/reverse_proxy.py`) on port 8080 during container startup for reliable multi-service multiplexing across local and Kubernetes profiles.

---

## [0.12.20] - 2026-10-09

### 🚀 Highlights

CompassX `0.12.20` introduces **Full-Stack App Reverse Proxying & Caddyfile Generation**, **Seamless Port 8080 Gateway Routing**, **Enhanced Dev Terminal Resizing & Session Lifecycle**, and **Cross-Profile Dev Driver Testing**.

### ✨ Features & Enhancements

#### Full-Stack App Reverse Proxying & Port 8080 Gateway
- **Automated Caddy & Proxy Scripts (`app_manifest_service.py`)**: Added `generate_caddyfile` and `generate_proxy_script` fallback generator in `AppManifestService` to route frontend UI traffic (`/`) and backend API traffic (`/api`, `/ws`, `/docs`, `/openapi.json`) cleanly through unified port 8080.
- **Flexible Service Manifest Parsing (`app_manifest_service.py`)**: Enhanced manifest resolution to automatically parse multi-service configurations (`services.api`, `services.web`, `backend_port`, `frontend_port`, `gateway_port`, `backend_path`, `frontend_path`).
- **Dynamic Gateway Startup (`omnigent_dev_service.py`)**: Sandboxes automatically launch the unified reverse proxy gateway when full-stack multi-process applications are detected.

#### Terminal Session & UI Reliability
- **Interactive Terminal Lifecycle (`TerminalSession.ts`, `TerminalView.tsx`)**: Upgraded terminal resize debouncing, auto-fit geometry synchronization, reconnect resilience, and proper session teardown for the Output Drawer dev terminal.

---

## [0.12.19] - 2026-10-08

### 🚀 Highlights

CompassX `0.12.19` introduces **AI Agent Studio Workspace Refactoring**, **Isolated Interactive Shell & Dev Terminal Output Drawer**, **Multi-Branch Base Selection in Browser Toolbar**, and **Hardened Driver Session Management**.

### ✨ Features & Enhancements

#### AI Agent Studio & Workspace Architecture
- **Dedicated Left Studio Layout (`AppBuildPage.tsx`, `OmnigentChatPanel.tsx`)**: Refactored the left panel exclusively for AI Agent Studio chat, code editing, and split view workflows with streamlined tab navigation.
- **Dedicated Shell & Terminal Drawer (`OutputDrawer.tsx`)**: Replaced cramped side-panel terminal switches with a bottom collapsible output drawer supporting full interactive Dev Terminals, live runtime container logs, and diagnostic tracing.
- **Dynamic Branch & Base Target Switching (`BrowserToolbar.tsx`)**: Added support for base branch resolution (`git_branch` / `main`) and direct branch context display in the live preview toolbar.

#### Hardened Driver Session & Process Management
- **Tmux Session Isolation (`omnigent_dev_service.py`)**: Filtered out shell sessions (`cx_shell_`, `shell_`) from AI agent prompt forwarding and terminal buffer capture, preventing session collisions between user interactive terminals and background AI coding agents.
- **Timestamped Setup Diagnostics (`omnigent_dev_service.py`)**: Added phase logging with timestamps to `/tmp/workspace_setup.log` for deterministic visibility into workspace repository cloning, dependency installs, and service health probes.

---

## [0.12.18] - 2026-10-08

### 🚀 Highlights

CompassX `0.12.18` introduces **Unified Sandbox Pod Resolution**, **Dynamic Phase Lifecycle Tracking**, and **Platform-Wide Typing & Route Cleanups**.

### ✨ Features & Enhancements

#### Unified Sandbox Pod & Annotation Resolution
- **Multi-Selector Kubernetes Resolution (`kubernetes_driver.py`)**: `_get_dev_pod_name` resolves active pods across both unified sandbox label selectors (`compassx.sandbox-id`, `compassx.consumer-key`, `compassx.app_id`) and legacy deployment names, including annotation matching (`compassx.sandbox.id`, `compassx.sandbox.consumer_key`).
- **Dynamic Phase Tracking (`k8s_driver.py`, `docker_driver.py`)**: Tracks pod lifecycle transitions (`Running`, `Provisioning`, `Failed`) accurately during creation and discovery rather than assuming immediate running state.

#### Codebase & Type Cleanup
- **SQLAlchemy & Pydantic Cleanups**: Cleaned up schema imports and typing annotations across chat, catalog connections, dashboards, dataset, notebooks jupyter proxy, dev routes, omnigent dev service, and workspace account routes.

---

## [0.12.17] - 2026-10-08

### 🚀 Highlights

CompassX `0.12.17` introduces **Fuzzy & Normalized Sandbox Discovery**, **Accurate Kubernetes Endpoint Resolution**, and **Enhanced Live Preview Controls**.

### ✨ Features & Enhancements

#### Fuzzy & Normalized Sandbox Discovery
- **Cross-Identifier Reconciliation (`backend/app/sandbox/service.py`)**: Added `_normalize_key` matching across sandbox IDs, consumer keys (`app_<id>`), pod labels (`compassx.consumer-key`, `compassx.sandbox-id`), and app metadata to resolve existing instances accurately without duplicate provisioning.
- **Dynamic Kubernetes Driver Discovery (`backend/app/sandbox/drivers/k8s_driver.py`)**: Directly discovers and updates running dev sandboxes, pod names, and port endpoints across cluster namespaces.

#### Enhanced Live Preview Canvas & Embedded Controls
- **Top Navigation Bar (`LivePreviewCanvas.tsx`, `AppBuildPage.tsx`)**: Added integrated top-bar preview controls with address bar, refresh button, open-in-new-tab action, responsive viewport modes (Desktop, Tablet, Mobile), and in-flight health probing indicators.

---

## [0.12.16] - 2026-10-08

### 🚀 Highlights

CompassX `0.12.16` delivers **Compute Sandbox Environment Management**, **App Dev Sandbox Lifecycle Hardening**, and **Dedicated Compute Pool Node Routing**.

### ✨ Features & Enhancements

#### Unified Compute Sandboxes
- **Multi-Driver Sandbox Framework (`backend/app/sandbox/`)**: Added complete architecture for self-contained, isolated development sandboxes supporting Docker, Kubernetes, and Local execution drivers with automated port routing and lifecycle controls.
- **Compute Sandboxes UI (`ComputePage.tsx`, `ComputeSandboxesTable.jsx`, `CreateSandboxModal.jsx`)**: Integrated sandboxes tab into the Compute Management hub to inspect, launch, suspend, and configure compute sandboxes with customizable CPU/memory profiles and image specifications.

#### App Dev Sandbox Lifecycle & Live Preview
- **Targeted Sandbox Creation & Ensure Routes (`app_dev_routes.py`, `useApps.ts`)**: Added dedicated `ensure_dev_environment` and branch-scoped sandbox provisioning endpoints with optimistic state updates in `AppBuildPage.tsx`.
- **Live Preview Canvas Resilience (`LivePreviewCanvas.tsx`)**: Enhanced frame reloading and fallback error handling during sandbox branch switching.

#### Infrastructure & Node Pool Scheduling
- **Compute Pool Node Routing (`kubernetes_driver.py`)**: Dev sandboxes and compute workloads now explicitly schedule onto the dedicated autoscaling `computepool` (`aks-computepool-*`) nodes.
- **Standardized DB Port Default (`config.py`)**: Unified default PostgreSQL port to standard `5432`.

---

## [0.12.15] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.15` introduces **Automated Ingress & nip.io Host Allowance for Vite Dev Sandboxes** across Docker and Kubernetes runtime drivers.

### ✨ Features & Enhancements

#### Vite Dev Host Dynamic Patching
- **Recursive Configuration Discovery (`docker_driver.py`, `kubernetes_driver.py`)**: Recursively scans all workspace directories for `vite.config.*` (`.ts`, `.js`, `.mjs`, `.cjs`, `.mts`) and dynamically patches `allowedHosts: true`, preventing `Blocked request: Host is not allowed` errors on `nip.io` and custom ingress domains.
- **Auto-Provisioning Fallback (`kubernetes_driver.py`)**: Automatically creates a preconfigured `vite.config.js` with `allowedHosts: true` and HMR port mappings if a project contains Vite dependencies but lacks an explicit Vite config file.

---

## [0.12.14] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.14` introduces a **Production Fullstack Gateway** for unified static asset serving and backend API proxying in production containers.

### ✨ Features & Enhancements

#### Production Fullstack Gateway & API Routing
- **Integrated Python Gateway (`kubernetes_driver.py`)**: Built an embedded, lightweight `ThreadingHTTPServer` (`/tmp/cx_gateway.py`) inside production app containers to simultaneously serve built frontend assets (`dist/`, `build/`) on port 8080 and transparently proxy `/api/*`, `/healthcheck`, and backend endpoints to the co-located Python backend on port 8000.
- **Auto-Detection for Fullstack & Static Layouts (`kubernetes_driver.py`)**: Seamlessly handles fullstack setups (frontend static dist + Uvicorn/FastAPI backend), standalone backend frameworks (FastAPI, Streamlit, Flask, Bottle), and pure static single-page apps without requiring separate ingress rewrites or external reverse proxies.

---

## [0.12.13] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.13` introduces a **Zero-502 Dev Splash Supervisor**, **Direct Source Subdirectory (`git_subdir`) Binding**, and **Recursive Multi-Layer `node_modules` Symlinking**.

### ✨ Features & Enhancements

#### Zero-502 Splash Supervisor & Port 8080 Handover
- **Instant Live Splash Screen (`docker_driver.py`, `kubernetes_driver.py`)**: Dev-runner immediately boots a responsive splash page on port 8080 during sandbox start/reload, eliminating initial 502 Bad Gateway / connection refused errors while dependencies and dev servers initialize.
- **Clean Handover & Watchdog (`kubernetes_driver.py`)**: Dev-runner cleanly terminates the splash supervisor and frees port 8080 immediately before launching the active frontend/backend process; includes an 8-second watchdog to auto-serve built static outputs (`dist/`, `build/`) if the dynamic dev server fails to bind.

#### Source Subdirectory (`git_subdir`) Path Resolution
- **Subdirectory Binding (`kubernetes_driver.py`, `docker_driver.py`)**: Dev-runner and production container builders directly honor `git_subdir` / `APP_SUBDIR` across workspaces, allowing nested multi-package apps to launch and build cleanly without directory ambiguity.

#### Recursive Multi-Layer `node_modules` Symlinking
- **Deep Dependency Linking (`kubernetes_driver.py`)**: Recursively locates pre-installed `node_modules` across parent and sibling workspace paths up to 5 levels deep, significantly accelerating startup and avoiding redundant npm install operations.
- **AGY Security Trusted Bypass (`kubernetes_driver.py`)**: Automatically configures trusted workspace security overrides in dev environments to prevent blocking modal prompts during automated tool execution.

---

## [0.12.12] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.12` delivers **Production Auto-Reload Protection & Directory Targeting**, **Dev Pod Metadata Discovery**, and **Fuzzy App Matching in Sandbox Reaper**.

### ✨ Features & Enhancements

#### Production Auto-Reload Protection & Target Directory Scoping
- **Cloud/Pod Auto-Reload Disabling (`app.py`, `values.yaml`)**: Explicitly disables Uvicorn watchfiles auto-reload when running in Kubernetes or cloud production (`COMPASSX_BACKEND_RUNTIME=pod`, `COMPASSX_ENV=production`), preventing worker restart loops caused by high-frequency shared filesystem events.
- **Scoped Watch Directories (`app.py`)**: Restricts local dev auto-reload tracking explicitly to the `app/` directory while excluding `storage/`, `workspaces/`, `node_modules/`, `.git/`, and build directories.

#### Multi-Source Dev Pod App Metadata Discovery
- **Comprehensive Identifier Discovery (`kubernetes_driver.py`)**: Enhanced `list_running_dev_app_ids()` to inspect pod annotations (`compassx.io/app-id`), environment variables (`APP_ID`), and pod labels (`compassx/app-id`) across running dev deployments, ensuring accurate reconciliation even during partial updates.

#### Fuzzy App Matching & Reaper Resilience
- **Fuzzy Identifier Normalization (`sandbox_reaper_service.py`)**: Added hyphen/underscore normalization and alphanumeric fuzzy matching to prevent false-positive orphan detection and unintentional teardown of active dev workloads.
- **Reaper Bug Fix**: Resolved missing regex module import in idle reaper background sweep task.

---

## [0.12.11] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.11` introduces a **Single Active Dev Pod Guarantee**, **Cluster-Wide Idle Dev Pod Sweeping**, and **Optimistic React Sandbox Switching State**.

### ✨ Features & Enhancements

#### Single Active Dev Pod Guarantee & Lifecycle Hardening
- **Single Active Pod per App (`omnigent_dev_service.py`)**: `start_dev` and `switch_active_sandbox` verify existing pod presence before provisioning, reusing active pods and dispatching in-place dev-runner reload commands to avoid duplicate pods.
- **Synchronized Status Updates (`omnigent_dev_service.py`)**: Comprehensive database updates transition all active DevWorkspace rows to `stopped` or `suspended` when dev environments are stopped or reaped.

#### Cluster-Wide Idle Dev Pod Reaper
- **Direct Cluster Workload Discovery (`sandbox_reaper_service.py`, `kubernetes_driver.py`, `docker_driver.py`)**: Added `list_running_dev_app_ids()` across runtime drivers to detect all actively running dev deployments/containers in the cluster and reconcile them against activity timestamps and idle timeouts.
- **Orphaned Pod Sweeping (`sandbox_reaper_service.py`)**: Automatically detects and tears down orphaned or deleted app dev pods directly from Kubernetes/Docker.

#### Optimistic React Sandbox State Management
- **Instant Sandbox Selection (`AppBuildPage.tsx`)**: Added local selection state in React to immediately update active sandbox indicators, tabs, and file trees before backend queries resolve.
- **Auto-Selection of Newly Created Sandboxes (`AppBuildPage.tsx`)**: Automatically selects and activates new sandboxes upon branch creation.

---

## [0.12.10] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.10` brings **Leaf Sandbox Workspace Discovery**, **Isolated Fallback Placeholder Serving**, and **Expanded Backend/Frontend Framework Dispatching**.

### ✨ Features & Enhancements

#### Leaf Sandbox Directory Discovery & Root Resolution
- **Nested Monorepo Root Resolution (`docker_driver.py`, `kubernetes_driver.py`, `omnigent_dev_service.py`)**: Added recursive directory scan for project markers (`package.json`, `requirements.txt`, `app.py`, `main.py`, `vite.config.*`, `next.config.*`) up to 3 levels deep to locate and bind the active codebase within multi-layer monorepo structures.
- **Dedicated Fallback Isolation (`docker_driver.py`, `kubernetes_driver.py`)**: Provisioned sandbox initialization fallback HTML in `/tmp/cx_fallback/index.html` instead of the active workspace folder, preventing unintended workspace file pollution and git dirtying.

#### Multi-Framework Dispatching & Server Automation
- **Multi-Entry Backend Dispatcher (`docker_driver.py`, `kubernetes_driver.py`)**: Dispatches `app.py`, `main.py`, `server.py`, and `api.py` with automatic detection for FastAPI, Starlette, Flask, Bottle, and Streamlit.
- **Resilient Frontend Dev Scripting (`docker_driver.py`, `kubernetes_driver.py`)**: Prioritizes local `./node_modules/.bin/vite` and `./node_modules/.bin/next` executables before falling back to `npx`, and seamlessly hosts built static outputs (`dist/`, `build/`).

---

## [0.12.9] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.9` delivers **Dynamic Framework Detection in Dev Runner**, **Multi-Target Port Allocation**, **Deep Worktree Population Verification**, and **Branch Creation Cache Synchronization**.

### ✨ Features & Enhancements

#### Dynamic Dev-Runner Framework Detection & Port Allocation
- **Multi-Framework Runner Detection (`docker_driver.py`, `kubernetes_driver.py`)**: Added intelligent discovery and auto-launching for Next.js (`npx next dev -p 8080`), Vite dev server (`npx vite --port 8080`), Streamlit (`streamlit run app.py --server.port 8080`), custom npm scripts (`npm run dev`, `npm start`), and static web fallbacks (`npx serve`, `python -m http.server`).
- **Dynamic Port Assignment (`docker_driver.py`, `kubernetes_driver.py`)**: Dev-runner automatically assigns port 8000 for backend services when a frontend client is present, or port 8080 for standalone Python/Streamlit services.

#### Deep Worktree Population Verification
- **Non-Empty Tree Validation (`omnigent_dev_service.py`)**: Improved worktree verification to check for meaningful source code files beyond `.git` and placeholder `index.html` before flagging sandboxes as initialized.

#### Branch Creation React Cache Invalidation
- **Workspace Invalidation & Preview Reload (`AppBuildPage.tsx`)**: Invalidate React Query caches (`app-dev-files`, `app-dev-status`, `app-dev-workspaces`) and trigger live preview reload keys on branch and workspace creation.

---

## [0.12.8] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.8` introduces a **Unified Dev-Runner Process Supervisor**, **Instant Dev Sandbox Switching**, and **React Query Cache Synchronization for Live Preview**.

### ✨ Features & Enhancements

#### Unified Dev-Runner Process Supervisor
- **Robust In-Container Supervisor (`docker_driver.py`, `kubernetes_driver.py`)**: Introduced `/usr/local/bin/dev-runner.sh` script dynamically provisioned in dev containers and Kubernetes dev pods with `start`, `stop`, and `reload` lifecycle controls, clean PID tracking and signal dispatching, automated `requirements.txt` installation, and separate logging to `/tmp/backend.log` and `/tmp/frontend.log`.
- **Streamlined Dev Service Switching (`omnigent_dev_service.py`)**: Delegated sandbox switching directly to dev drivers, unifying runtime health checks across local and cloud environments.

#### Live Preview & Sandbox State React Invalidation
- **Live Preview Canvas Reload Key (`LivePreviewCanvas.tsx`)**: Added combined target URL and reload timestamp key to iframe rendering, ensuring instantaneous DOM rebuilds upon active workspace switches.
- **Cache Invalidation & Query Refetches (`AppBuildPage.tsx`)**: Automated invalidation and refetching of `app-dev-files`, `app-dev-status`, and `app-dev-workspaces` when switching active sandboxes.

---

## [0.12.7] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.7` delivers **Multi-Candidate Workspace Path Resolution**, **Verified Git Worktree Provisioning**, and **Resilient Shared Local Repo Cloning**.

### ✨ Features & Enhancements

#### Resilient Worktree & Sandbox Root Discovery
- **Multi-Candidate Workspace Path Resolution (`omnigent_dev_service.py`)**: Added candidate directory discovery fallbacks (`/workspaces/{app_id}/default`, `/workspaces/{app_id}/main`, `/workspaces/{app_id}`, `/workspaces/default`, `/app`) for live file tree rendering, file reading, and inline saving across dev containers and Kubernetes dev pods.
- **Verified Worktree Integrity (`omnigent_dev_service.py`)**: Enhanced worktree checks to verify both directory presence and non-empty file contents / valid `.git` references before initiating operations.
- **Shared Local Repo Cloning & Fallbacks (`docker_driver.py`, `kubernetes_driver.py`)**: Enhanced git worktree creation routines with fallback local cloning (`git clone --shared`) and direct git checkout for sandbox worktrees.

---

## [0.12.6] - 2026-10-07

### 🚀 Highlights

CompassX `0.12.6` delivers **Git Commit History Popover**, **Rich Omnigent Tool Streaming & Diffs**, **Contextual Folder Tree File Operations**, and **Enhanced Workspace Dev Drivers**.

### ✨ Features & Enhancements

#### Git Commit History & Sandbox Versioning
- **Interactive Git Commit History (`GitCommitHistoryPopover.tsx`, `AppBuildPage.tsx`, `useApps.ts`, `app_dev_routes.py`)**: Added dedicated popover component and API endpoint to inspect recent workspace git commits, commit authors, relative timestamps, and short hashes directly from the Build Studio header.

#### Omnigent Chat & Tool Streaming Enhancements
- **Rich Tool Call Execution & Structured Diffs (`OmnigentChatPanel.tsx`)**: Upgraded Omnigent Chat panel with grouped tool call badges, collapsible tool outputs, structured diff preview chips, thought blocks, and interactive user prompts.
- **Resilient Tool Input Fallbacks (`OmnigentChatPanel.tsx`)**: Robust parsing and formatting of heterogeneous tool argument schemas across all agent providers.

#### Workspace File Operations & Folder Tree Actions
- **Contextual File Management (`FolderTree.tsx`, `FilesPanel.tsx`, `FileExplorerSidepanel.tsx`, `omnigent_dev_service.py`)**: Added context actions for creating files/folders, inline renaming, deletion, real-time expansion tracking, and active file highlights.
- **Cross-Profile Dev Driver Extensions (`kubernetes_driver.py`, `omnigent_dev_service.py`, `test_cross_profile_dev_drivers.py`)**: Improved command execution and container file path binding across local Docker and Kubernetes dev pods.

---

## [0.12.5] - 2026-10-06

### 🚀 Highlights

CompassX `0.12.5` delivers **Modular Build Studio Canvases**, **Interactive Live Browser Preview & Toolbar**, **Dedicated Code Editor Canvas**, **Collapsible Output Drawer**, and **Refined File Explorer & Session Navigation**.

### ✨ Features & Enhancements

#### Modular Build Studio Architecture & Canvases
- **Modular Studio Layout (`AppBuildPage.tsx`)**: Completely redesigned App Build Studio with modular, resizable canvases for Live Preview, Code Editor, and Omnigent Chat.
- **Interactive Live Preview Canvas & Browser Toolbar (`LivePreviewCanvas.tsx`, `BrowserToolbar.tsx`)**: Embedded application preview canvas with responsive viewport modes (Desktop, Tablet, Mobile), URL navigation, refresh controls, and sandbox preview proxying.
- **Dedicated Code Editor Canvas (`CodeEditorCanvas.tsx`)**: High-performance multi-tab code editor with language syntax highlighting, unsaved change indicators, and quick save bindings.
- **Collapsible Bottom Output Drawer (`OutputDrawer.tsx`)**: Integrated bottom drawer housing dev terminal, build logs, and console outputs with collapsible height controls.

#### File Explorer & Session Navigation Refinements
- **Refined Files Panel & Folder Tree (`FileViewer.tsx`, `FilesPanel.tsx`, `FolderTree.tsx`)**: Clean modern file explorer with inline file creation, search filtering, smooth folder tree expanding/collapsing, and breadcrumb bar navigation.
- **Sleek Session History Popover (`SessionHistoryPopover.tsx`)**: Fast popup session switcher with search filtering, status indicators, and clean session lifecycle management.
- **Terminal View & Theme Polish (`TerminalView.tsx`, `DevTerminal.tsx`, `terminalThemePreferences.ts`)**: Streamlined terminal sizing, theme preference bindings, and seamless reconnects.

---

## [0.12.4] - 2026-10-06

### 🚀 Highlights

CompassX `0.12.4` delivers **Sandbox Remote Git Sync (`origin/main`)**, **Conflict-Aware Pre-Merge Auto-Stashing**, and **Flexible Base Branch Selection for Dev Sandboxes**.

### ✨ Features & Enhancements

#### Sandbox Remote Git Synchronization
- **Sync Active Sandbox with Remote Main (`SandboxSelector.tsx`, `useApps.ts`, `app_dev_routes.py`, `omnigent_dev_service.py`)**: Added dedicated sync endpoint and UI action to fetch and merge upstream remote changes (`origin/main` or configured base branch) into the active sandbox with behind-commit counting, conflict reporting, and automatic dependency re-evaluation.
- **Pre-Merge Auto-Stashing & Safe Merging (`omnigent_dev_service.py`)**: Automatically stashes uncommitted working tree changes before merging remote changes and restores them afterward to prevent work loss.

#### Dev Worktree & Branch Management
- **Base Branch Selection on Sandbox Creation (`NewSandboxModal.tsx`, `AppBuildPage.tsx`)**: Enabled selecting custom base branches (e.g. `main` or active branch) when launching new sandboxes, with automated remote repository pre-fetching.
- **Git Worktree Driver Extensions (`docker_driver.py`, `kubernetes_driver.py`)**: Enhanced worktree provisioning routines to support custom base branches during worktree branch initialization.

---

## [0.12.3] - 2026-10-06

### 🚀 Highlights

CompassX `0.12.3` delivers **Global Fast Shell Hotkey (`Ctrl+Shift+T`)**, **Precision Container Working Directory Resolution**, and **Polished Build Studio Session Navigation**.

### ✨ Features & Enhancements

#### Fast Shell Hotkeys & Terminal Shortcuts
- **Global Terminal Hotkey (`useNewShellHotkey.ts`, `AppBuildPage.tsx`)**: Added `Ctrl+Shift+T` / `Cmd+Shift+T` accelerator to spawn and focus new terminal shell sessions instantly inside the active workspace.
- **Terminal Focus & Keyboard Navigation (`TerminalSession.ts`)**: Streamlined keyboard event dispatching and auto-focus transitions.

#### Dev Driver & Container Shell Improvements
- **Container Working Directory Resolution (`docker_driver.py`, `kubernetes_driver.py`)**: Enhanced shell launch routines with precise directory binding and shell startup script seeding.
- **Studio Session Sidebar Polish (`SessionsSidebar.tsx`, `NewSessionModal.tsx`)**: Cleaner sessions layout, status indicators, and streamlined creation dialogs.

---

## [0.12.2] - 2026-10-05

### 🚀 Highlights

CompassX `0.12.2` delivers **Polished Build Studio UI & Session Modals**, **Streamlined Terminal Lifecycle Integration**, **Rich Multi-Agent Protocol Streaming**, and **File Explorer Sidepanel Refinements**.

### ✨ Features & Enhancements

#### Application Build Studio & Session Polish
- **Refined Sessions & Sandbox Management (`AppBuildPage.tsx`, `SessionsSidebar.tsx`, `SandboxSelector.tsx`, `NewSessionModal.tsx`, `NewSandboxModal.tsx`)**: Re-engineered modals with sleek backdrop blur, unified form layouts, interactive sandbox switching, and comprehensive error handling.
- **Terminal Lifecycle Streamlining (`DevTerminal.tsx`, `dev_terminal_service.py`)**: Simplified terminal mount/unmount logic, clean WebSocket lifecycle management, and seamless auto-reconnect on active sandbox transitions.

#### Omnigent Protocol & File Explorer Refinements
- **Rich Agent Message Streaming (`omnigent_dev_service.py`)**: Added support for granular tool call lifecycle events, multi-agent conversation contexts, and enhanced Docker container path resolution.
- **File Explorer Sidepanel Polish (`FileExplorerSidepanel.tsx`, `FileViewer.tsx`)**: Upgraded directory navigation with smooth transitions, breadcrumb updates, and quick path copy utilities.

---

## [0.12.1] - 2026-10-04

### 🚀 Highlights

CompassX `0.12.1` delivers **Resilient Kubernetes Dev Pod Discovery**, **Multi-Selector & Pod Prefix Binding**, and **Safe Python-Native Process Termination** for active workspace switching.

### ✨ Features & Enhancements

#### Kubernetes Driver Resilience
- **Multi-Selector & Prefix Pod Matching (`kubernetes_driver.py`)**: Added multiple fallback label selectors (`compassx/app-id`, `app.kubernetes.io/name`) and pod name prefix matching with creation timestamp ordering to reliably resolve running dev pod replicas during rollouts and restarts.
- **Python-Native Process Cleanup (`kubernetes_driver.py`)**: Implemented safe signal-based process termination for uvicorn, vite, and streamlit background servers when switching active workspace sandboxes without relying on host `pgrep`.
- **Gemini LLM Function Calling Test Fix (`test_llm_client.py`)**: Aligned Gemini test expectations with Google GenAI SDK `role="user"` conventions for function responses.

---

## [0.12.0] - 2026-10-04

### 🚀 Highlights

CompassX `0.12.0` is a **Major Milestone Release** delivering **Multi-Session Sandbox Architecture**, **Complete Dev Terminal & PTY Streaming Overhaul**, **Cross-Profile Dev Drivers with `app.yaml` Manifest Support**, **AI Gateway Streaming & Proxy Enhancements**, and **Interactive Build Studio File Explorer**.

### ✨ Features & Enhancements

#### Multi-Session Sandbox & Dev Sessions Architecture
- **Persistent Dev Sessions Lifecycle (`dev_session.py`, `dev_session_service.py`)**: Implemented persistent database models, active/archived state tracking, and multi-sandbox routing for application development sessions.
- **Session Switcher & Multi-Sandbox UI (`SessionSwitcher.tsx`, `SessionsSidebar.tsx`, `NewSessionModal.tsx`, `SandboxSelector.tsx`)**: Added interactive session management sidebar, quick session switcher, and sandbox creation modal in the App Build Studio.

#### Dev Terminal & PTY Streaming Overhaul
- **Interactive xterm.js Overhaul (`DevTerminal.tsx`, `TerminalSession.ts`, `dev_terminal_service.py`)**: Re-architected interactive terminal integration with direct PTY stream handling, reconnect resilience, automatic resize calculation, and touch scroll support.
- **Cross-Profile Dev Driver Support (`docker_driver.py`, `kubernetes_driver.py`, `base.py`)**: Added unified POSIX execution, container image resolution, and dynamic `app.yaml` manifest discovery across local, Docker, and Kubernetes profiles.

#### AI Gateway & Studio File Explorer
- **AI Gateway Streaming Proxy (`proxy_routes.py`, `gateway_service.py`, `openai_adapter.py`)**: Enhanced OpenAI proxy endpoints, tool calling synchronization with Omnigent agents, and completions streaming.
- **Build Studio File Explorer (`WorkspaceFileIcon.tsx`, `AppBuildPage.tsx`)**: Added in-studio directory tree navigation, code inspection, and file metadata visual cues.

---

## [0.11.11] - 2026-10-02

### 🚀 Highlights

CompassX `0.11.11` delivers a **Dedicated Full-Page Application Build Studio**, **Multi-Agent Coding Roster** (supporting Claude Code, Antigravity, Omnigent Polly, OpenCode, Codex UI, Gemini CLI, and DeepSeek Coder), and **Enhanced Studio Navigation & Quick Actions**.

### ✨ Features & Enhancements

#### Application Build Studio & Multi-Agent Roster
- **Dedicated Full-Page Build Studio (`AppBuildPage.tsx`, `App.tsx`)**: Introduced a full-page IDE and live preview workspace with draggable split panes, real-time iframe preview reload, and session management at `/apps/:applicationId/build`.
- **Expanded Agent Provider Catalog (`omnigent_dev_service.py`, `useOmnigentChat.ts`)**: Added a rich multi-agent roster supporting Claude Code, DeepMind Antigravity, Omnigent Polly, OpenCode, Codex UI, Gemini CLI, and DeepSeek Coder with provider branding, role tags, and interactive agent selection modal.
- **Studio Quick Actions & Navigation (`AppDetailPage.tsx`, `AppsHomePage.tsx`)**: Added quick "Open Build Studio" actions directly on the app card list, detail header, and tab bar.

---

## [0.11.10] - 2026-10-01

### 🚀 Highlights

CompassX `0.11.10` delivers **Morton Space-Filling Curve & Iceberg Z-Ordering Optimization**, **CompassX SQL DataFrame Clustering & Compact API**, and **Interactive AI Build Studio with Omnigent Chat**.

### ✨ Features & Enhancements

#### Iceberg Multi-Dimensional Z-Ordering & Compaction
- **Morton Curve Clustering (`zorder.py`, `iceberg_manager.py`)**: Implemented bit-interleaved Morton space-filling curves for multi-column clustering across DuckDB and Iceberg tables.
- **CompassX SQL Client Enhancements (`client.py`)**: Added `optimize_table` API and `z_order_by` argument to `write_table` and `pd.DataFrame.write_table`.

#### Application Build Studio
- **AI Build Studio Integration (`AppDetailPage.tsx`, `useOmnigentChat.ts`)**: Added dedicated AI Studio tab for interactive side-by-side app development and real-time Omnigent chat streaming.

---

## [0.11.9] - 2026-10-01

### 🚀 Highlights

CompassX `0.11.9` delivers **Workload Identity Header Resolution & M2M Service Principal Auth**, **Volume Directory Lifecycle & Keep Marker Management**, and **Polished Volume Explorer Modal UI**.

### ✨ Features & Enhancements

#### Workload Identity & M2M Authentication
- **Workload Identity Header Resolution (`middleware.py`, `dependencies.py`)**: Added automatic resolution for `x-workload-identity`, `compassx-workload-identity`, and case-insensitive headers to resolve App Service Principals directly into active workspace contexts.
- **Workspace ID & Header Fallbacks**: Supported `x-workspace-id` and `workspace-id` headers in addition to standard path slugs.

#### Volume Directory Lifecycle & Explorer Polish
- **Volume Manager Directory Operations (`volume_manager.py`)**: Added `.keep` marker file lifecycle management for empty storage directories, deduplication against raw object storage listings, and directory cleanups.
- **Enhanced Modal UI (`VolumeExplorer.tsx`)**: Upgraded modal dialogs for directory creation and item renaming with backdrop blur, keyboard shortcuts, and strict path validation.

---

## [0.11.8] - 2026-10-01

### 🚀 Highlights

CompassX `0.11.8` delivers **Modular Volume File Explorer Component**, **Refined Data Catalog Volume Management**, and **Interactive Directory Traversal & Filtering**.

### ✨ Features & Enhancements

#### Unified Volume File Explorer & Data Catalog UI
- **Modular Volume Explorer (`VolumeExplorer.tsx`)**: Extracted volume details, directory navigation, file table views, and upload handling into an encapsulated component.
- **Enhanced Search & Breadcrumb Traversal**: Improved directory level filtering, favorite toggling, and granular volume permissions management within the Unified Catalog view.

---

## [0.11.7] - 2026-09-30

### 🚀 Highlights

CompassX `0.11.7` delivers **Workload Identity Resolution & Environment Injections**, **App-Scoped Kubernetes Runtime Isolation**, and **Deterministic Sandbox Identity Binding**.

### ✨ Features & Enhancements

#### Kubernetes App & Sandbox Workload Identity Binding
- **Dynamic Workload Identity Resolution (`kubernetes_driver.py`)**: Automatic resolution and deterministic mapping of application identities (`COMPASSX_WORKLOAD_IDENTITY`) for both deployed container workloads and interactive developer sandboxes.
- **Enhanced Runtime Context Injections**: Injected `WORKSPACE_ID`, `COMPASSX_WORKLOAD_IDENTITY`, `APP_ID`, `APP_NAME`, and `APP_SLUG` into development container environments alongside host configuration files.

---

## [0.11.6] - 2026-09-25

### 🚀 Highlights

CompassX `0.11.6` delivers **Workspace-Wide MCP Configuration & Tool Propagation**, **Multi-Root OpenCode & Antigravity Native Config Injection**, and **Automated IDE Settings Synchronization**.

### ✨ Features & Enhancements

#### Model Context Protocol (MCP) Recursive Workspace Propagation & Settings
- **Recursive Workspace Syncing (`omnigent_sync.py`)**: Enhanced script generation to recursively scan and propagate `.mcp.json` and `mcp.json` across all workspace trees (`/workspaces/*`, `/workspaces/*/*`, and local workdirs).
- **IDE Settings Injection**: Automated creation and synchronization of `.gemini/settings.json` within every workspace directory alongside global configs (`/root/.config/opencode`, `/root/.opencode`).
- **Omnigent Native Path Discovery**: Automatic dynamic injection into `/root/.omnigent/antigravity-native/*/agy-home/.gemini/config/mcp_config.json` for seamless containerized agent workflows.

---

## [0.11.5] - 2026-09-25

### 🚀 Highlights

CompassX `0.11.5` delivers **Model Context Protocol (MCP) Server-Sent Events (SSE) Streaming Transport**, **Built-in Dashboard & Notebook MCP Connectors**, and **Omnigent IDE Real-Time Tool Synchronization & Driver Injections**.

### ✨ Features & Enhancements

#### Model Context Protocol (MCP) SSE Transport & Streaming
- **SSE Transport Server (`sse_server.py`)**: Built-in Server-Sent Events endpoint (`/api/v1/ai-gateway/mcp/sse/{server_name}`) allowing standard MCP clients to stream tools, execute prompts, and exchange bidirectional messages over HTTP SSE.
- **Built-in Dashboard Manager MCP (`dashboard_manager_mcp.py`)**: Native MCP server providing query execution, dashboard visualization, and metric aggregation tools to autonomous agents.
- **Built-in Notebook Manager MCP (`notebook_manager_mcp.py`)**: Native MCP server allowing agents to inspect notebooks, execute cell runs, propose edits, and analyze outputs.
- **Multi-Schema Catalog & SQL Expansion**: Added `list_schemas` and `get_table_schema` to `catalog_search_mcp.py` and enhanced query validation in `sql_warehouse_mcp.py`.

#### Omnigent Agent IDE Tool Sync & Container Runtime Injections
- **Real-Time MCP Tool Synchronization (`omnigent_sync.py`)**: Automated sync bridge between central MCP server registry and Omnigent Agent IDE sandboxes.
- **Driver Environment Injection**: Injected live MCP endpoints, authentication headers, and database connection pools into Docker and Kubernetes development containers (`docker_driver.py`, `kubernetes_driver.py`, `omnigent_dev_service.py`).

---

## [0.11.4] - 2026-09-24

### 🚀 Highlights

CompassX `0.11.4` delivers **Real-Time Agent Notebook Operations Streaming & Execution Engine**, **Live Multi-Agent Handoff & Plan Timeline Integration**, and **Granular Agent Cache Synchronization**.

### ✨ Features & Enhancements

#### Real-Time Agent Notebook Streaming & Execution
- **Dynamic Notebook Action Streaming (`AgentSidePanel.tsx`)**: Live handling and rendering of notebook operations (`edit_cell`, `propose_cell_edit`, `apply_notebook_edit`, `add_multiple_cells`, `run_cell`, `approve_cell_edit`, `reject_cell_edit`) directly into the active Notebook Studio session.
- **Batch Cell Insertion & Diffs**: Seamless batch creation of multiple code and markdown cells with cell explanation banners and inline diff previews.
- **Live Output Stream Rendering**: Real-time streaming capture of stdout, stderr, execution result objects, and execution counters dispatched from the agent runtime.

#### Multi-Agent Handoff & Plan Timeline Streaming
- **Handoff Tracking**: Live visual indicators when tasks are transferred between specialized agents with explicit reason metadata.
- **Interactive Plan Stepping**: Streaming timeline updates for `create_plan`, `mark_step`, and `approve_plan` tool execution.

#### Cache & Session State Synchronization
- **Optimistic Cache Invalidation**: Automatic real-time refresh of agent changes, context memory, and execution plans upon tool completion.

---

## [0.11.3] - 2026-09-24

### 🚀 Highlights

CompassX `0.11.3` delivers **AI Gateway with Multi-Provider LLM Orchestration & MCP Integration**, **Universal Context-Aware Agent Copilot & Side Panel**, **Enterprise Portal Customization Engine**, and **Decommissioning of Legacy Nova Sidebars**.

### ✨ Features & Enhancements

#### AI Gateway & Model Context Protocol (MCP) Integration
- **Centralized AI Gateway (`backend/app/ai_gateway/`)**: Unified LLM provider routing (OpenAI, Anthropic Claude, Google Gemini, Ollama) with automated retry, token accounting, inference logging, and fallback pipelines.
- **Model Context Protocol (MCP) Server & Client Tools**: Integrated MCP manager and built-in connectors (`catalog_search_mcp.py`, `sql_warehouse_mcp.py`) allowing autonomous agents to execute catalog inspections and live database analytics safely.

#### Universal Agent Copilot & Side Panel
- **Universal Copilot Side Panel (`AppShell.tsx`)**: Global, responsive AI Copilot drawer accessible from anywhere in the platform with persistent chat sessions, prompt suggestions, and customization settings.
- **Context-Aware Screen Intelligence (`useCurrentPageContext.ts`)**: Automatic extraction and injection of active page routes, query context, dataset details, and notebook metadata into agent prompts.
- **Agent Customizations & Skills Management (`AgentCustomizationsView.tsx`)**: Granular control over system instructions, custom prompt skills, model parameter tuning, and MCP tool permissions.

#### Enterprise Portal Customization & Landing Configuration
- **Portal Management API (`portal_routes.py`, `portal_config.py`)**: Centralized workspace portal branding, announcements, quick link curation, and customizable layout widgets.

#### Architectural Cleanup
- **Legacy Module Retirement**: Safely removed outdated Nova sidebar components (`AppNovaSidebar`, `NovaSidePanel`, `nova.css`, `useNovaAttachments`, `novaStore`) in favor of the unified Agent Copilot architecture.

---

## [0.11.2] - 2026-09-22

### 🚀 Highlights

CompassX `0.11.2` delivers **Real-Time Compute Resource Metrics & Telemetry**, **Interactive Notebook Metrics Panel in Notebook Studio**, **Prometheus & cAdvisor Telemetry Integration**, and **Enhanced AKS Node Pool Autoscaler Management**.

### ✨ Features & Enhancements

#### Real-Time Compute Resource Metrics & Telemetry
- **Telemetry Collection Service (`resource_service.py`)**: Real-time metric gathering for compute runtimes and Jupyter kernels via Prometheus and cAdvisor.
- **Dedicated Metrics API (`GET /api/v1/compute/resources/{resource_id}/metrics`)**: Returns CPU utilization %, Memory usage (MB/GB/%), Disk I/O, Network I/O, and historical sparkline series with automated fallback.
- **Configurable Metrics Backend**: Direct integration with cluster-internal Prometheus (`compassx-prometheus`) with fallback system telemetry.

#### Interactive Notebook Metrics Panel
- **Notebook Studio Metrics Drawer (`ComputeMetricsPanel.tsx`)**: Real-time telemetry monitoring drawer inside the Notebook Studio right sidebar.
- **Visual Utilization Gauges & Sparklines**: Instant visual feedback on active CPU load, memory breakdown, and resource pressure indicators during heavy computations.

#### AKS Node Pool Autoscaling & Compute Profile Refinements
- **Autoscaler Synchronization**: Refined node pool autoscaling configuration handling and status reporting in Account Settings.
- **Catalog Explorer Navigation**: Improved stability and tree node selection in Catalog Explorer.

---

## [0.11.1] - 2026-09-21

### 🚀 Highlights

CompassX `0.11.1` delivers **Dedicated AKS Compute Node Pool Provisioning & Deprovisioning Lifecycle Management**, **Graceful Workload Migration & Reschedule Switchover**, and **Interactive Compute Pool UI Controls in Account Settings**.

### ✨ Features & Enhancements

#### AKS Compute Node Pool Lifecycle Management
- **Explicit Provisioning & Deprovisioning Endpoints (`account_routes.py`)**: Added `POST /api/account/settings/compute/provision` and `POST /api/account/settings/compute/deprovision` to manage dedicated AKS compute node pools on-demand.
- **Graceful Workload Drain & Migration**: Deprovisioning automatically drains and moves running compute and notebook pods to the fallback shared user pool before initiating Azure node pool deletion.
- **Live Status & Autoscaler Tracking (`node_pool_manager.py`)**: Comprehensive state reporting including provisioned status, current/ready nodes, scale-to-zero detection, and autoscaler bounds.

#### Manual & Rolling Compute Workload Switchover
- **Workload Rescheduling (`switchover_compute_workloads`)**: Added `POST /api/account/settings/compute/switchover` to patch and roll compute runtime pods onto the target node pool seamlessly.

#### Account Settings UI Enhancements
- **Compute Pool Action Card (`AccountSettingsPage.tsx`)**: Real-time visual status badge for AKS compute node pool state (Not Provisioned / Provisioned / Provisioning).
- **Direct AKS Action Buttons**: One-click actions to Provision, Update Autoscaler, Deprovision, and Reschedule & Sync Compute Pods.

---

## [0.11.0] - 2026-09-21

### 🚀 Highlights

CompassX `0.11.0` delivers **Interactive Notebook Studio 2.0 with Integrated Web Terminal**, **Compute Resource Lifecycle Reconciliation & Auto-Recovery**, **Workspace-Level Service Principals & Member Management Overhaul**, and **Node Pool Hardware Tiering & Azure VM Catalog Expansion**.

### ✨ Features & Enhancements

#### Interactive Notebook Studio 2.0 & Web Terminal
- **Integrated Web Terminal**: Embedded `xterm.js` web terminal with dynamic pod selector and WebSocket streaming directly inside the notebook interface.
- **Sidebar Drawers & Navigation**: Quick-access collapsible drawers for compute resources, kernel runtime selection, files, and cluster status.
- **Kernel State Narrowing & Resiliency**: Hardened kernel attachment and execution lifecycle against unassigned resources and transient pod disconnections.

#### Compute Resource Lifecycle Reconciliation & Auto-Recovery
- **Automated Pod-to-DB Sync**: Background reconciliation service syncing live Kubernetes pod state with PostgreSQL resource records.
- **Auto-Recovery Loop**: Detects desynchronized or failed compute workloads and triggers automatic state correction and pod reinstatement.

#### Workspace-Level Service Principals & Member Management
- **Workspace SP Assignments (`0008_ws_service_principals.py`)**: Direct assignment of Service Principals to workspaces with granular access roles (Admin, Editor, Viewer).
- **Workspace Members Directory**: Redesigned workspace membership drawer supporting human users and machine identities in a unified view.

#### Node Pool Hardware Tiering & VM Catalog
- **Tier Matching**: Intelligent node pool selection routing interactive and heavy workloads to target hardware tiers (`userpoolv2`, `systempoolv2`).
- **VM Catalog Extension**: Expanded Azure VM series catalog with cost, CPU, memory, and acceleration specifications.

---

## [0.10.0] - 2026-09-20

### 🚀 Highlights

CompassX `0.10.0` delivers **Databricks-Inspired Enterprise Identity & Access Management (IAM)**, featuring **First-Class Service Principals with OAuth2 Client Credentials**, **Nested Group Hierarchies & Parent/Child Memberships**, **Unified Account Identity Hub**, and **Dynamic Role & Workspace Context Switching with Assumed Role Banner**.

### ✨ Features & Enhancements

#### First-Class Service Principals (Machine Identities)
- **Automated Workload Identities**: Added dedicated service principal entities for scripts, CI/CD runners, and background tasks.
- **OAuth2 Client Credentials**: Support for client ID generation, secure client secret generation, lifecycle management, and rotation.
- **Access Control**: Service principals can be assigned account and workspace roles and added to groups identically to human users.

#### Nested Groups & Parent-Child Hierarchies
- **Group Hierarchy Support**: Groups can now contain other groups as members, enabling hierarchical organizational permission modeling.
- **Recursive Membership Resolution**: Automated computation of direct and inherited group memberships across governance policies.
- **Group Details Drawer (`GroupDetailsPanel.tsx`)**: Interactive side drawer to inspect group composition, add parent groups, and manage child members.

#### Unified Account Identity Hub
- **Centralized Identity Directory (`IdentityHubTab.tsx`)**: Single-pane dashboard aggregating Users, Service Principals, and Nested Groups with real-time statistics, global search, and filtering.

#### Dynamic Role Switcher & Assumed Context Banner
- **Session Role Switcher (`RoleSwitcherDropdown.tsx`)**: Allows multi-role users to switch active persona (e.g. Account Admin, Workspace Admin, Member, Read-Only) dynamically.
- **Assumed Context Banner (`AssumedContextBanner.tsx`)**: Persistent top notification banner indicating active assumed role/workspace with instant one-click return.

#### Database Migrations & Governance Enforcement
- **Alembic Migration (`0003_sp_and_nested_groups.py`)**: Provisioned tables for `service_principals`, `service_principal_secrets`, and `group_parents`.
- **Governance Guard Updates (`dependencies.py`)**: Unified principal resolution supporting session role overrides, service principal tokens, and user JWTs.

---

## [0.9.5] - 2026-09-20

### 🚀 Highlights

CompassX `0.9.5` delivers a **React Hooks Ordering & State Derivation Fix** in App Detail Page for resilient rendering during loading and error transitions.

### ✨ Features & Enhancements

#### React Hooks Ordering & Loading State Resiliency
- **Safe Hook Call Order (`AppDetailPage.tsx`)**: Reordered loading and error early returns to execute after top-level derived states and hooks, eliminating React Hooks rule violations and ensuring seamless state transitions during app loading and teardown.

---

## [0.9.4] - 2026-09-20

### 🚀 Highlights

CompassX `0.9.4` delivers **Unified Inactivity Auto-Shutdown & Scale-to-Zero across Apps, Dev Sandboxes, and Compute Runtimes**, **Live App Startup Console with Real-Time Cluster Events and Elapsed Timers**, **Lifecycle & Activity Management REST API**, and **Shared Storage PVC Architecture**.

### ✨ Features & Enhancements

#### Unified Inactivity Auto-Shutdown & Lifecycle Management
- **Universal Scale-to-Zero**: Extended the background reaper service (`sandbox_reaper_service.py`) to monitor inactivity and automatically suspend compute across **Dev Sandboxes**, **Deployed User Apps**, and **Compute Runtimes (DuckDB / Jupyter)**.
- **REST Endpoints (`lifecycle_routes.py`)**: Added dedicated lifecycle querying, configuration, and activity touch endpoints (`/api/v1/apps/{app_id}/lifecycle`, `/api/v1/compute/resources/{resource_id}/lifecycle`).
- **Activity Touch Interceptors**: User interactions, terminal sessions, and API queries automatically refresh the idle timer to prevent active work disruption.

#### Live App Startup Progress Console & Timeline
- **Multi-Step Startup Timeline**: Interactive progress bar tracking pod provisioning phases (Init → Scheduling → Pulling Image → Container Startup → Live Health).
- **Cluster Event Streaming**: Real-time event log viewer displaying Kubernetes scheduling and container lifecycle events.
- **Elapsed Time Stopwatch**: Live duration counter tracking provisioning and startup latency.

#### Compute Runtime Inactivity Controls
- **Compute Inactivity Panel**: Added Inactivity Auto-Shutdown settings card on the Compute Resource detail page with configurable timeout thresholds (15 min – 8 hrs).

#### Shared Storage PVC & Helm Infrastructure
- **Shared Storage Architecture**: Added `shared-storage-pvc.yaml` supporting shared ReadWriteMany / ReadWriteOnce volumes across Airflow, Prometheus, and Omnigent workloads.

---

## [0.9.3] - 2026-09-18

### 🚀 Highlights

CompassX `0.9.3` delivers **Account Settings API Authentication & Authorization Fixes** and **Dual REST Route Mounting Compatibility** (`/api/account` & `/api/v1/account`).

### ✨ Features & Enhancements

#### Account Settings API Authentication & Client Fix
- **Authenticated Axios Client**: Switched `accountSettingsApi.ts` to use `authApi` with bearer token interceptor to ensure all account settings queries and mutations are properly authenticated.
- **Dual Route Mounting**: Mounted `workspace_account_routes` at both `/api/account` and `/api/v1/account` in FastAPI backend for seamless routing compatibility across all client configurations.

---

## [0.9.2] - 2026-09-18

### 🚀 Highlights

CompassX `0.9.2` delivers **Dedicated App Workload Node Pool Provisioning & Dynamic Switchover**, **Account Settings Console & Management API**, **On-Demand Airflow Webserver Lifecycle Management**, and **Cluster Resource Scheduling Isolation**.

### ✨ Features & Enhancements

#### Dedicated App Node Pool Management (`NodePoolManager`)
- **AKS Node Pool Provisioning**: Automated management of dedicated AKS node pools (`apppool`) with support for curated Azure VM size tiers (Burstable, Compute-Optimized, Memory-Optimized).
- **Dynamic Workload Switchover**: One-click rolling migration of all running app deployments and dev sandboxes between the shared pool (`userpoolv2`) and the dedicated app pool (`apppool`).
- **Cluster Discovery & Status**: Live inspection of cluster node pools, node readiness, active VM sizes, and app workload distribution.

#### Account Settings Console & API
- **New Account Settings UI**: Added Account Settings page accessible via the profile menu and Account Console tabs for Account Admins.
- **REST Endpoints**: Added `GET/PATCH /api/v1/account/settings`, `GET /api/v1/account/settings/nodepool/status`, and `POST /api/v1/account/settings/nodepool/switchover`.

#### On-Demand Airflow Webserver Lifecycle Management
- **Scale-to-Zero Webserver**: Ability to start and stop the Airflow Webserver on-demand from Account Settings to conserve cluster compute while keeping the scheduler and worker active.
- **Helm Configuration**: Updated chart defaults for on-demand webserver support.

#### Workload Placement & Node Isolation
- **Driver Node Targeting**: App runner and dev sandbox deployment builders route workloads to dedicated node pools dynamically based on active account configuration.

---

## [0.9.1] - 2026-09-16

### 🚀 Highlights

CompassX `0.9.1` delivers **Dev Sandbox Lifecycle Management UI**, **Suspend & Resume API Endpoints**, **Configurable Auto-Suspend & Stale Workspace Reaping**, and a **Persistent Deployment Status Fix**.

### ✨ Features & Enhancements

#### Dev Sandbox Lifecycle Management UI
- **Lifecycle Settings Panel**: New "Dev Sandbox Lifecycle & Auto-Suspend (Reaper)" section in App Settings with configurable Auto-Suspend idle timeout (15 min – 8 hrs) and Auto-Reap stale workspace threshold (7–90 days).
- **Active Work Protection**: UI clearly communicates that live Omnigent AI sessions, terminal connections, and recent file changes automatically prevent suspension.
- **Config Persistence**: Sandbox lifecycle settings are stored in `app.config.dev_sandbox` and synced on every App Settings save.

#### Suspend & Resume API Endpoints
- **`POST /api/v1/apps/{app_id}/dev/suspend`**: Immediately scales the dev sandbox to 0 replicas (scale-to-zero).
- **`POST /api/v1/apps/{app_id}/dev/resume`**: Restores the sandbox from scale-to-zero back to active (1 replica), enabling rapid 1-2s resume.

#### Sandbox Reaper Service Enhancements
- **Per-App Policy Override**: Reaper now respects per-app `dev_sandbox.auto_suspend_enabled`, `idle_timeout_minutes`, `auto_reap_enabled`, and `stale_reap_days` config overrides, falling back to global defaults.

#### Persistent Deployment Status Fix
- **`flag_modified` on Config**: Fixed SQLAlchemy not detecting JSON mutations in deployment status, ensuring `in_progress` deployments correctly resolve to `success` or `failed`.

---

## [0.9.0] - 2026-09-15

### 🚀 Highlights

CompassX `0.9.0` delivers **Omnigent-Inspired Managed Dev Sandboxes** with **Decoupled Persistent Volume Storage**, **Activity-Driven Scale-to-Zero Idle Suspension**, **Reactive 1-2s Resume**, and an automated **Background Sandbox Reaper Service**.

### ✨ Features & Enhancements

#### Managed Dev Sandbox Lifecycle & Storage Decoupling
- **State Preservation on Suspend**: Dev sandboxes mount the shared Kubernetes Persistent Volume (`compassx-dev-workspaces`) at `/workspaces`. When an app dev session is suspended or idle, compute scales to `replicas: 0` freeing CPU and memory while keeping all workspace files, git changes, and npm/pip modules intact.
- **Fast Reactive Resume**: Resuming suspended workspaces (`suspend_dev` → `resume_dev`) restores compute to `replicas: 1` in ~1-2 seconds with the persistent storage automatically re-attached.
- **Status Reporting**: `get_dev_status` now distinguishes `"suspended"` from `"running"` and `"stopped"`, enabling clear UI indicators for scale-to-zero sandboxes.

#### Activity-Driven Tracking & Background Sandbox Reaper
- **Workspace Activity Tracking**: Added `touch_workspace_activity` integrated into file operations, git synchronization, and live terminal PTY streams.
- **Automated Sandbox Reaper**: Background reaper service runs continuous sweeps:
  - Scales active sandboxes idle for > 30 minutes to zero compute replicas to optimize cluster resources.
  - Sweeps inactive workspaces older than 30 days for disk reclamation while keeping audit trails and metadata intact.

---

## [0.8.6] - 2026-09-15

### 🚀 Highlights

CompassX `0.8.6` delivers **Real-Time Deployment Log Streaming**, **Configurable App Resource Limits & Replicas**, **Auto-Save Env Vars on Deploy**, and **Smarter Deployment Status Polling**.

### ✨ Features & Enhancements

#### Real-Time Deployment Log Streaming
- **Progressive Log Updates**: The `capture_build_logs` pipeline now streams live log lines from Kubernetes pods back to the database in real-time via `on_progress` callbacks, so the UI shows continuous build progress instead of waiting for the final result.
- **Pod Phase Notifications**: Phase transitions (Pending → Running → Succeeded) are injected as timestamped log events enabling visibility into scheduling delays.
- **Error Detection**: Build failures (npm errors, fatal Git errors, build pipeline errors) are now detected across multiple patterns and immediately mark the deployment as `failed`.

#### Configurable App Resource Limits & Replicas
- **Per-App Resources**: Deployment specs now honor `resources.cpu`, `resources.memory`, and `resources.replicas` from the app config, replacing hard-coded limits, enabling proper resource control per app.

#### Auto-Save Env Vars on Deploy
- **Atomic Config Flush**: When deploying a dirty config (unsaved env vars, CPU/memory/replicas changes), the UI now automatically persists those settings via PATCH before triggering a build.
- **SQLAlchemy flag_modified**: Added `flag_modified(app, "config")` to `app_routes.py` to ensure JSON config mutations are reliably committed.

#### Smarter Deployment Status Polling
- **Faster Polling on Active Builds**: Frontend refetch interval reduced to 1000ms for `in_progress`, `building`, `starting`, and `queued` statuses.
- **Auto-Scroll with Log Filter**: Deployment terminal auto-scroll now triggered on both deployment data and filtered log changes.
- **Env Var Object Format Support**: `env_vars` in `object` format from the backend are automatically parsed and normalized into the UI list format.

---

## [0.8.5] - 2026-09-15

### 🚀 Highlights

CompassX `0.8.5` delivers **Live Git Branch Detection & Synchronization**, **Dev Sandbox Auto-Recovery for Git Push Operations**, **Optimized Hot-Reload & File Watcher Performance**, and **Refined Omnigent Dev Studio Routing**.

### ✨ Features & Enhancements

#### Live Git Branch Synchronization & Dynamic Resolution
- **In-Pod Branch Inspection**: Implemented `get_live_branch` across `KubernetesDevDriver` and `DockerDevDriver` to query active branches inside workspace containers via Git exec.
- **Dynamic Branch Sync**: Workspaces reflect user branch changes made in the terminal during development and commit to the active branch automatically.

#### Dev Sandbox Auto-Recovery for Push
- **Auto-Start on Push**: Committing or pushing changes to a stopped or idle dev sandbox automatically spins up the sandbox pod and executes the Git pipeline smoothly.

#### File Watcher & Resource Optimization
- **Throttled Polling & Exclusions**: Configured debounced file watching (`interval: 2000ms`) with explicit exclusions for `node_modules`, `.git`, `dist`, and `.cache` across Vite, Uvicorn, Chokidar, and Watchpack in dev containers, significantly reducing CPU and memory overhead.

#### Omnigent Dev Studio Ingress Fix
- **Direct Dev Studio Navigation**: Sanitized Omnigent public URL resolution to eliminate invalid session sub-paths when opening Dev Studio.

---

## [0.8.4] - 2026-09-15

### 🚀 Highlights

CompassX `0.8.4` delivers **Dev Sandbox Pod Affinity & Colocation**, **Enhanced In-Container Git Push with Multi-Platform Auth**, and dedicated **App Repository Credential Management UI**.

### ✨ Features & Enhancements

#### Dev Sandbox Pod Affinity & Low-Latency Colocation
- **Pod Affinity Scheduling**: Added Kubernetes pod affinity in `kubernetes_driver.py` ensuring dev sandbox pods are colocated with the Omnigent server instance for minimal network latency during interactive terminal sessions and file synchronization.

#### In-Container Git Push & Multi-Platform Authentication
- **Resilient Push Pipeline**: Enhanced `KubernetesDevDriver.exec_git_in_workspace` with headless prompt suppression (`GIT_TERMINAL_PROMPT=0`), deterministic success markers, and detailed stderr diagnostic reporting.
- **Multi-Provider Auth Injection**: Dynamic credential resolution supporting GitHub (`x-access-token`), GitLab, and Azure DevOps (`oauth2`) PAT injection in `omnigent_dev_service.py`.
- **Automatic Dev Branch Association**: Automatically associates custom dev workspaces with isolated `dev/<workspace-name>` branches.

#### App Settings & Repository Credentials UI
- **Git Credential Management**: Added interactive credential selection (None/Public, Personal Access Token, Linked Platform Account) with nickname management and show/hide token toggles in `AppDetailPage.tsx` and `AppDevelopmentTab.tsx`.

---

## [0.8.3] - 2026-09-14

### 🚀 Highlights

CompassX `0.8.3` introduces the **Interactive Dev Sandbox Terminal** with live WebSocket PTY streaming and command execution, **Decoupled Per-Workspace Git Push** targeting dedicated development branches, and expanded container driver runtime capabilities.

### ✨ Features & Enhancements

#### Interactive Dev Sandbox Terminal
- **Full-Featured Dev Terminal**: Embedded terminal emulator (`DevTerminal.tsx`) with ANSI styling, execution history buffer, auto-scroll, and interactive shell execution directly in the App Development tab.
- **WebSocket Terminal Streaming**: Real-time terminal bridge (`DevTerminalService` & `/api/v1/apps/{app_id}/dev/terminal/ws`) streaming standard input/output directly to active Kubernetes pods and Docker containers.
- **Remote Command Execution**: Added `/api/v1/apps/{app_id}/dev/terminal/exec` for dispatching shell commands within sandboxed workspaces.

#### Per-Workspace Git Publishing & Branching
- **Dedicated Dev Branches**: Workspaces automatically commit and push to dedicated development branches (`dev/<workspace-name>`) without polluting the main branch.
- **Decoupled Workflow**: Committing changes preserves the active sandbox session without triggering premature production deployments.
- **Authenticated Driver Git Push**: Secure Git credential injection and in-container remote push execution in both Kubernetes and Docker drivers.

#### Driver & Runtime Enhancements
- **Driver PTY & Exec Protocol**: Added `open_terminal_ws_client` and `exec_git_in_workspace` across `KubernetesDriver` and `DockerDriver`.
- **WebSocket Ingress Routing**: Ensured proper upgrade headers and timeouts for dev sandbox terminal connections.

---

## [0.8.2] - 2026-09-13

### 🚀 Highlights

CompassX `0.8.2` delivers the dedicated **Interactive App Development Studio Tab**, **Named Multi-Workspace Management**, customizable workspace creation with Git branch linking, real-time live dev logs terminal, and resilient Kubernetes dev sandbox routing.

### ✨ Features & Enhancements

#### Interactive App Development Studio
- **Dedicated Development Tab**: Modular `AppDevelopmentTab` component integrating live sandbox controls, step-by-step launch progress, interactive preview frame, and embedded terminal logs.
- **Custom Named Workspaces**: Support for creating and managing explicitly named dev workspaces (`POST /api/v1/apps/{app_id}/dev/workspaces`) with branch association and directory isolation.
- **Direct Workspace Launch & Switcher**: Seamlessly launch or switch active dev sessions across different workspace folders directly from the workspace cards.
- **Dev Git Commit & Push**: Built-in modal for reviewing and committing workspace changes directly to the remote repository.

#### Dev Sandbox & Driver Enhancements
- **Dynamic Session Resumption**: Extended `start_dev_session` to automatically resolve or initialize named workspaces with RFC-compliant folder paths and database records.
- **Real-Time Dev Logs Console**: Streaming log viewer with auto-scroll, log search filter, and instant refresh for dev sandbox processes.
- **Kubernetes Ingress & Routing**: Dual-mode Ingress path and subdomain handling for dev container hosts with WebSocket and hot-module replacement (HMR) support.

---

## [0.8.1] - 2026-09-11

### 🚀 Highlights

CompassX `0.8.1` introduces **App Background Tasks & Long-Running Job Execution**, a dedicated **Workspace Settings UI & Management Suite**, enhanced **Real-Time Resource Monitoring & Metrics Collection**, and expanded **Kubernetes Driver & Sandbox Lifecycle Handling**.

### ✨ Features & Enhancements

#### App Background Tasks & Job Lifecycle
- **App Tasks Architecture**: Added database persistence and lifecycle tracking for asynchronous background tasks and job executions per application (`AppTask` model and Alembic migration `0007_app_tasks.py`).
- **Task Management API**: REST endpoints for initiating, monitoring, and canceling long-running application background tasks (`/api/v1/apps/{app_id}/tasks`).
- **Frontend App Task Studio**: Built-in task monitoring console in `AppDetailPage` with task execution states, duration timers, status badges, and logs inspection.

#### Workspace Settings & Administration
- **Workspace Settings Page**: Dedicated configuration view (`WorkspaceSettingsPage`) for managing workspace details, general preferences, quotas, and metadata.
- **Backend Workspace Management**: Added workspace configuration and update endpoints in `workspace_routes.py`.

#### Real-Time Platform Monitoring & Collectors
- **Enhanced Resource Metrics**: Platform collectors (`collectors.py`) and manager (`manager.py`) updates for tracking live CPU, memory, and container workload utilization.
- **Monitoring Console Updates**: Dynamic metric charts and status cards in `MonitoringPage.tsx`.

#### Kubernetes Driver & Local-Dev Enhancements
- **Dynamic Status & Lifecycle**: Enhanced container status resolution and sandboxed runner management in `kubernetes_driver.py` and `app_runner.py`.
- **Local Development Profile**: Extended `docker-compose.local-dev.yml` override mappings and profile registry support for streamlined local development.

---

## [0.8.0] - 2026-09-10

### 🚀 Highlights

CompassX `0.8.0` delivers major platform expansions including **End-to-End Dev Workspace Management in Omnigent**, native **MLflow Tool Integration & Platform Connections**, baked MLflow notebook kernel runtimes, and critical Gemini LLM function-calling compatibility.

### ✨ Features & Enhancements

#### Omnigent Dev Workspace Management
- **Multi-Workspace Lifecycle**: Full support for creating, listing, and deleting isolated development workspaces per application with dedicated database persistence (`DevWorkspace` model and Alembic migration `0006_dev_workspaces.py`).
- **Kubernetes & Docker Dev Drivers**: Enhanced dev sandbox container management with unique workspace IDs, dynamic session handling, and robust resource allocation.
- **Frontend App Dev Studio**: Integrated workspace lifecycle controls directly into `AppDetailPage` with intuitive workspace cards, loading indicators, and delete confirmation dialogs.

#### MLflow Integration & MLOps Tooling
- **Platform Tool & Connection Provider**: Added `MlflowTool` for experiment tracking, run logging, metric/parameter queries, and model registry management via direct asynchronous REST API dispatch.
- **Catalog Connections**: Added MLflow tracking connection provider in the Catalog Connections registry.
- **Frontend Agent Tool Catalog**: Registered `mlflow` in the agent tool registry for agent capability assignment.
- **Notebook Runtime Support**: Baked `mlflow` into the DuckDB kernel image (`Dockerfile.compute-duckdb`) for zero-setup experiment tracking directly in interactive notebooks.
- **Docker Compose Stack**: Integrated MLflow tracking server container backed by PostgreSQL and MinIO object storage.

### 🧹 Bug Fixes & Improvements

#### LLM Client
- **Gemini Tool Call Formatting**: Corrected tool result message role from `tool` to `user`, resolving 400 INVALID_ARGUMENT errors in Gemini agent function execution loops.

#### Multi-Architecture Local Development
- **ARM64 / Apple Silicon Support**: Configured local build fallbacks for auxiliary services (`enterprise-gateway`, `airflow-notebook-runner`) in `local-dev` profile to eliminate platform architecture incompatibilities.

---

## [0.7.2] - 2026-09-08

### 🚀 Highlights

CompassX `0.7.2` introduces the full-stack **App Deployments & Live Build Logs Terminal**, dynamic **Kubernetes Dev Sandbox & Omnigent Integration** with hot-reloading and workspace sync, plus automated TLS and WebSocket-enabled Ingress routing for deployed user applications.

### ✨ Features & Enhancements

#### Apps Runtime & Omnigent Dev Sandbox
- **Kubernetes Dev Sandbox**: Added dynamic dev sandbox pod provisioning integrating Omnigent Server with hot-reloading, Git workspace synchronization, and internal cluster IP routing.
- **Dynamic Ingress & WebSocket Support**: Automated host routing, TLS certificate assignment, and WebSocket annotations for responsive real-time dev server sessions.
- **Deployments & Build Logs Console**: Full-stack build history sidebar and real-time streaming terminal with log level filtering, auto-scroll, copy, and log export utilities.

---

## [0.7.1] - 2026-09-07

### 🚀 Highlights

CompassX `0.7.1` delivers critical runtime engine improvements for Kubernetes application provisioning, automatic RFC 1123 resource label sanitization, dynamic Streamlit/Node execution containers, and enhanced Helm RBAC roles.

### 🧹 Bug Fixes & Platform Enhancements

#### Kubernetes App Runtime Driver
- **RFC 1123 Label & Name Sanitization**: Automatically sanitize all application IDs and selector labels to strictly comply with Kubernetes DNS subdomain formatting.
- **Dynamic Container Execution Pipeline**: Implemented resilient entrypoint preparation and runtime fallback handling for Streamlit and Node container workloads.
- **Subresource & Ingress RBAC**: Expanded Helm Role permissions to support `networking.k8s.io` Ingresses and status subresources (`deployments/status`, `services/status`, `ingresses/status`).
- **Container Tooling**: Bundled `git`, `curl`, and `ca-certificates` into backend production images.
- **K8s Client Networking Access**: Added missing `.networking()` accessor method to platform Kubernetes API client wrapper.

---

## [0.7.0] - 2026-09-07

### 🚀 Highlights

CompassX `0.7.0` introduces the full-stack **Interactive Knowledge Graph & Ontology Visualization Engine**, the next-generation **Apps Development Platform** with Omnigent Dev Studio integration and multi-mode application deployment, plus catalog tool query fallbacks and architectural cleanups.

### ✨ Features & Enhancements

#### Knowledge Graph & Ontology Studio
- **Interactive Graph Visualization**: Implemented dynamic 2D/3D dome graph rendering for complex knowledge graphs, entities, and relationships.
- **Ontology Configuration Panel**: Added dynamic kinds and relationship management, node creation modals, side drawer inspection, and responsive canvas toolbars.
- **Theme Support**: Integrated instant light/dark mode theme switching across the ontology studio canvas.

#### Apps Development Platform
- **Multi-Mode Application Deployment**: Added native support for deploying Vite Single Page Applications, Next.js, Streamlit, and custom Docker container apps.
- **Omnigent Dev Studio Integration**: Seamless development environment embedding for rapid application authoring and live hot-reloading.
- **Apps Home & Lifecycle Dashboard**: Created `AppsHomePage` component for searching, deploying, monitoring, and managing application instances.

#### Data Catalog & Compute
- **Catalog Tool Enhancements**: Added `list_tables` operation and automatic empty query fallback handling in `CatalogTool`.
- **Runtime Images**: Bumped compute runtime images (`compute-duckdb`, `airflow-notebook-runner`) to `v0.7.0`.

### 🧹 Cleanup & Bug Fixes
- Removed stale asset manager modules and dead entity interfaces across backend, frontend, and deployment manifests.
- Bumped platform and component versions to `0.7.0`.

---

## [0.6.1] - 2026-09-04

### 🚀 Highlights
- Apps ecosystem management and initial multi-mode application runner preview.

---

## [0.6.0] - 2026-09-03

### 🚀 Highlights
- Major module cleanup and unified workspace navigation.

---

## [0.5.2] - 2026-09-02

### 🐛 Bug Fixes
- **Frontend JupyterLab Services Request Parsing**: Fixed `input.toString()` evaluating to `[object Request]` when `@jupyterlab/services` passed `Request` objects to custom `fetch` wrapper by extracting `input.url` and cloning headers properly.

---

## [0.5.1] - 2026-09-02

### 🐛 Bug Fixes
- **Notebook Kernel & Jupyter Proxy Governance**: Resolved `Not authenticated for a workspace` 401 error by introducing automatic fallback workspace resolution in `WorkspaceMiddleware` and `get_principal` for authenticated requests lacking explicit workspace slugs.
- **Frontend JupyterLab Services**: Enhanced `ServerConnection.makeSettings` custom fetch and headers to attach `X-Workspace-Slug`, `Authorization`, and `?workspace=` across all Jupyter REST and WebSocket channels.
- **Monitoring Collector Mocking**: Fixed Docker client mock initialization in unit test suite.

---

## [0.5.0] - 2026-09-02

### 🚀 Highlights

CompassX `0.5.0` introduces a unified Platform Monitoring & Observability subsystem with Prometheus metric exports, real-time node and pod telemetry dashboards, compute scaling and Kubernetes RBAC automation, an automated pre-install Helm database migration job template, and hardened AI chat session error handling and message persistence.

### ✨ Features & Enhancements

#### Platform Monitoring & Observability
- **Prometheus Metrics Exporter**: Implemented `/monitoring/metrics` with standard Prometheus metrics formatting for Kubernetes, Docker, and host processes.
- **Monitoring Manager & Collectors**: Added `MonitoringManager`, `KubernetesCollector`, `DockerCollector`, and `LocalProcessCollector` with automated fallback telemetry pipelines.
- **Interactive Monitoring Dashboard**: Added full-stack `MonitoringPage` displaying real-time cluster health, node utilization, API request latency breakdowns, and active pod statuses.
- **Collector Verification**: Added comprehensive unit test coverage for monitoring manager metrics aggregation and collectors.

#### Compute & Kubernetes Driver
- **Dynamic Compute Scaling**: Enhanced Kubernetes driver with dynamic replica scaling, zero-downtime rolling restart orchestration, and pod status reconciliation.
- **Runtime Spec Builders**: Standardized container image referencing across DuckDB, Spark, Ray, and Flink compute profiles.

#### Helm & Deployments
- **Automated Database Migration Hook**: Added Kubernetes Helm `pre-install`/`pre-upgrade` migration job (`migration-job.yaml`) with Alembic system and account database auto-upgrades.
- **Role & RBAC Hardening**: Granted `deployments/scale` and `pods/exec` RBAC permissions to backend and operator service accounts.
- **Single-Instance PVC Recreate Strategy**: Updated Airflow and persistent stateful services to use `Recreate` deployment strategy.

#### AI Agents & Interactive Chat
- **Error Handling & Retry Mechanics**: Hardened stream routes with structured error payloads and token validation recovery.
- **Message & Turn Persistence**: Enhanced chat session state synchronization and turn execution recovery.

### 🐛 Bug Fixes
- Fixed Airflow container environment variable ordering in Helm deployment templates.
- Fixed DuckDB compute runtime container image constant resolution in test suites and spec builders.
- Bumped platform and component versions to `0.5.0`.

---

## [0.4.0] - 2026-08-30

### 🚀 Highlights

CompassX `0.4.0` introduces end-to-end Governance and Access Control components, interactive notebook code diff reviews, enhanced dashboard filters and customized table configuration engines, persistent agent session plans with turn inspection, and a comprehensive platform documentation suite.

### ✨ Features & Enhancements

#### Governance & Access Control
- **Unified Securable Permissions**: Added full-stack securable permission management for databases, schemas, tables, storage volumes, and compute resources.
- **Ownership Management**: Introduced `OwnerName` and `OwnerBadge` components for securable ownership inspection.
- **Principal Picker & Grant Dialogs**: Implemented `PrincipalPicker` and `PermissionsPanel` for granular privilege grants, revocations, and effective access resolution.
- **Governance Client & Hooks**: Added frontend governance API client and React Query hooks (`useGovernance`).

#### AI Agents & Interactive Chat
- **Session Plans Persistence**: Integrated `useSessionPlans` to fetch, persist, and render execution plans for agent chat sessions.
- **Turn & Diff Review Docks**: Enhanced `AgentChatPage` with unified turn edit badges, file modification markers, and change rejection/reversion handling.
- **Context Watermark Badges**: Added `ContextUsageBadge` to display token utilization, high-watermark context window limits, and turn compaction metrics.
- **Tool Catalog Refactoring**: Cleaned up deprecated tools and tightened model dispatch pathways.

#### Notebooks & Code Actions
- **Inline Cell Diffs**: Added granular per-cell accept/reject diff buttons in `CodeCell` and editor line diff indicators in CodeMirror.
- **Bulk Diff Review**: Introduced bulk acceptance and rejection actions in `NotebookToolbar` and Zustand `notebookStore`.
- **Side Effect Safeguards**: Added database side effect confirmation dialogs for mutating SQL/Python operations.

#### Dashboards & Visualizations
- **Filter Configuration Engine**: Introduced `FilterConfigSection` supporting single-value, multi-value, and date-range filter widgets with placement controls.
- **Dynamic Dataset Filtering**: Added utility functions (`filterUtils`) to dynamically filter chart dataset rows based on active dashboard filter states.
- **Table Visualizer Enhancements**: Created `TableConfigSection` with column selection, sorting, custom title row styling (`TableTitleRowColorPicker`), and header style popovers.
- **Metric Counter Transformations**: Added `aggregateValues` data transform support for numeric calculations and delta comparisons.

#### Infrastructure & Platform Engine
- **Database Connection Pooling**: Increased SQLAlchemy engine pool sizing and timeout parameters for high concurrency.
- **Schema Migrations**: Cleaned up Alembic migrations and dropped deprecated LLM memory-provider flags.
- **Documentation Suite**: Added complete MkDocs documentation covering Platform Architecture, Compute Clusters, Data Catalogs, Governance, Jobs, and Notebooks.

### 🐛 Bug Fixes
- Fixed React ref typing and Lucide icon title attributes across agent chat components.
- Fixed change capture revert record status propagation on change rejection.
- Fixed workspace context isolation in agent tool execution and resource creation endpoints.
- Fixed FastAPI app version metadata to accurately report `0.4.0`.

---

## [0.3.0] - 2026-08-25

### Features & Fixes
- Updated Airflow notebook runner container configurations and volume mounts.
- Improved database connection pool defaults for PostgreSQL backend.
- Synchronized Helm chart templates and Kubernetes deployment manifests.

---

## [0.2.0] - 2026-08-18

### Features & Fixes
- Added multi-cloud deployment values for AWS, Azure, and GCP.
- Implemented Docker Compose multi-container stack with pgvector and MinIO.
- Added session streaming endpoints and agent artifact handling.

---

## [0.1.0] - 2026-08-10

### Initial Release
- Core FastAPI backend with unified data catalog, SQL warehouse, and Jupyter execution gateway.
- React + Vite frontend workspace shell with Notebooks, Dashboards, and Agent Chat interfaces.
