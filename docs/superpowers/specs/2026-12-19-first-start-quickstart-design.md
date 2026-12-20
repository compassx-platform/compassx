# First-start quickstart design

Date: 2026-12-19

## Goal

A person who finds CompassX on GitHub can run the entire platform on a laptop with one command, no git clone, and a clear ready or failure result.

Success for this design is: the full platform is up, including notebooks, jobs, object storage, and MLflow, and the installer prints that CompassX is ready at `http://localhost:5173`.

First login, sample data, and Nova onboarding are out of scope for this spec. They will be designed later.

## Decisions

| Topic | Decision |
| --- | --- |
| Audience | First-time GitHub visitor evaluating CompassX on a laptop |
| Platform scope | Full platform, not the slim `app` mode |
| Start shape | One-line installer from the README |
| Source clone | Not required |
| Download payload | Versioned release starter pack |
| Compose contract | Published images plus pack config files; no host source mounts |
| Version | Pin the installer and pack to a release tag |
| Pack Compose | Dedicated first-start Compose file in the repo |
| Pack file sources | One canonical copy of each config/DAG file; release copies them into the zip |
| Pack creation | Automatic GitHub Actions release step, after images are published |
| Login | Deferred |

## Current gap

The public README asks the visitor to clone the repo and run Compose. That path is not a usable first start today:

- Compose builds the frontend from source and mounts backend source, Airflow DAGs, Postgres init SQL, and Prometheus config from the repo.
- Several `v0.18.2` runtime images are unpublished, so a clean pull fails with `manifest unknown`.
- The README login and sample-data steps do not match the product.

This spec replaces that first-start path. Contributor setup stays a separate document.

## User flow

1. The visitor opens the GitHub README.
2. The README says to install Docker Desktop, then paste one command.
3. Windows uses a PowerShell command. macOS and Linux use a `curl` command.
4. The installer checks that Docker is installed and running, and that Compose v2 is available.
5. The installer downloads the starter pack for one release, for example `compassx-v0.18.2-quickstart.zip`.
6. The installer unpacks the pack into a local `compassx` folder in the user's home directory.
7. The installer pulls the pinned images for that same release.
8. The installer starts Compose and waits until the required services are healthy.
9. On success, the installer prints: `CompassX is ready at http://localhost:5173`.
10. On failure, the installer names the failing check or service and the next action.

The installer does not open a browser. The installer does not create or print login credentials.

## README contract

The GitHub README first-start section contains only:

- What CompassX is, in one short paragraph
- The Docker prerequisite
- The Windows command
- The macOS/Linux command
- The ready URL
- How to stop the platform
- A link to troubleshooting

The README first-start section does not mention `git clone`, `admin` / `admin`, `samples/sample_data.csv`, or contributor setup. Those belong in later sections or later specs.

Stop command, printed by the installer and repeated in the README:

```bash
docker compose -f <install-dir>/docker-compose.yml down
```

`<install-dir>` is the unpacked starter-pack folder.

## Installer

Two scripts ship with each release:

- `install.ps1` for Windows PowerShell
- `install.sh` for macOS and Linux

README commands download the script for the matching release tag and run it. Example shape:

```powershell
irm https://github.com/compassx-platform/compassx/releases/download/v0.18.2/install.ps1 | iex
```

```bash
curl -fsSL https://github.com/compassx-platform/compassx/releases/download/v0.18.2/install.sh | bash
```

The README on a release tag uses that tag. The README on `main` may point at `latest` only after `latest` is a tested release asset.

Installer steps, in order:

1. Detect OS.
2. Fail if `docker` is missing.
3. Fail if the Docker daemon is not running.
4. Fail if `docker compose` is missing.
5. Download the matching `compassx-<tag>-quickstart.zip`.
6. Unpack or replace the install folder.
7. Run `docker compose pull`.
8. Run `docker compose up -d --wait`.
9. Check `http://localhost:8000/healthcheck` and `http://localhost:5173`.
10. Print the ready line, the install folder, and the stop command.

If the install folder already exists, the installer reuses it and starts the same release again. It does not delete Docker volumes unless the user runs a documented reset command.

Reset is a later README line, not part of the one-liner:

```bash
docker compose -f <install-dir>/docker-compose.yml down -v
```

## Starter pack

Each GitHub release publishes `compassx-<tag>-quickstart.zip`.

The pack contains:

- `docker-compose.yml`
- `postgres/init.sql`
- `prometheus/prometheus.yml`
- `airflow/dags/compassx_factory_shard_1.py`
- `airflow/dags/compassx_operator.py`
- `install.ps1` and `install.sh` copies, for offline re-run
- a short `QUICKSTART.txt` with the ready URL, stop command, and reset command

The pack Compose file is self-contained relative to the unpacked folder. Paths such as `./postgres/init.sql` resolve inside the pack, not inside a git clone.

The pack does not contain:

- `backend/` source
- `frontend/` source
- Python or Node tooling
- sample datasets
- a separate object-store identity file; RustFS credentials and volumes come from Compose

Compose in the pack uses only:

- published image names pinned to the release tag
- named Docker volumes
- config files that ship inside the pack
- published host ports

Compose in the pack does not use:

- `build:` for frontend or backend
- bind mounts of repository source
- a requirement that the user cloned the repo

Airflow logs and object-storage data use named volumes, not host folders from a clone.

Pack Compose mounts `./airflow/dags` to `/opt/airflow/dags`. The DAG README is not required in the pack.

## Pack creation

The starter pack is created by the release workflow. It is not assembled by hand, and it is not generated by rewriting the developer Compose file.

### Repo sources

The repo keeps one canonical copy of each shared file:

| Pack path | Canonical source |
| --- | --- |
| `docker-compose.yml` | `deployments/quickstart/docker-compose.yml` |
| `postgres/init.sql` | `deployments/docker-compose/postgres/init.sql` |
| `prometheus/prometheus.yml` | `deployments/docker-compose/prometheus/prometheus.yml` |
| `airflow/dags/compassx_factory_shard_1.py` | `backend/shared/airflow/dags/compassx_factory_shard_1.py` |
| `airflow/dags/compassx_operator.py` | `backend/shared/airflow/dags/compassx_operator.py` |
| `install.ps1` | `deployments/quickstart/install.ps1` |
| `install.sh` | `deployments/quickstart/install.sh` |
| `QUICKSTART.txt` | `deployments/quickstart/QUICKSTART.txt` |

`deployments/docker-compose/docker-compose.yml` remains the developer and current full-stack Compose file. The pack does not ship that file.

The pack Prometheus config uses Docker-network targets only: `localhost:9090` and `backend:8000`. If the canonical Prometheus file still contains the local-dev `host.docker.internal` target, the pack copy drops that target.

### Release steps

On a version tag, after the required images are public:

1. Create a staging folder for the pack.
2. Copy the dedicated first-start Compose file into the staging folder as `docker-compose.yml`.
3. Copy `init.sql`, Prometheus config, and the two Airflow DAG files from their canonical sources into the pack layout.
4. Copy `install.ps1`, `install.sh`, and `QUICKSTART.txt`.
5. Pin every CompassX image in the pack Compose file to a tag that exists for this release. If an auxiliary image was not rebuilt, keep the latest published tag for that image. Fail the release if any pinned CompassX image cannot be pulled.
6. Write `compassx-<tag>-quickstart.zip` from the staging folder.
7. Attach the zip, `install.ps1`, and `install.sh` to the GitHub release.

The current release workflow already publishes images and attaches the developer Compose file. Pack creation replaces that Compose attachment with the starter-pack zip and installer scripts.

The release fails if a required pack source file is missing, if pack Compose still contains `build:` or a repository source mount, or if a pinned CompassX image tag is unpublished.

## Images

A release is installable only when every image the pack needs is public and pullable for that tag.

Required CompassX images:

- `ghcr.io/compassx-platform/frontend:<tag>`
- `ghcr.io/compassx-platform/backend:<tag>`
- `ghcr.io/compassx-platform/enterprise-gateway:<tag>`
- `ghcr.io/compassx-platform/airflow-notebook-runner:<tag>`
- `ghcr.io/compassx-platform/compute-duckdb:<tag>`

If notebooks or jobs also need `jupyter-server` or `compassx-sandbox-host`, those images are part of the same release gate.

Public third-party images stay pinned in the pack Compose file, including Postgres, Redis, object storage, Airflow, Prometheus, and MLflow.

The release workflow publishes the starter pack only after those images exist. If an auxiliary image was not rebuilt, the pack still pins a tag that exists. Compose must never point at a tag that was not published.

First-start images are `linux/amd64` for this spec. Multi-arch publishing is follow-up work.

## Ready and failure

Ready means all of the following are true:

- Compose reports the pack services started
- `http://localhost:8000/healthcheck` succeeds
- `http://localhost:5173` succeeds
- the installer printed the ready line

The installer waits up to 10 minutes on first start, because image pulls dominate the time. After that it fails with the services that are still unhealthy.

Failure messages are specific:

| Condition | Message intent |
| --- | --- |
| Docker missing | Install Docker Desktop, then rerun the same command |
| Docker not running | Start Docker Desktop, wait until it is ready, then rerun |
| Image pull failed | Name the image tag that could not be pulled |
| Port in use | Name the port and say another process is using it |
| Health timeout | Name the unhealthy service and the install folder logs command |

The installer exits non-zero on any failure.

## Out of scope

- Setup wizard and login copy
- Sample dataset and first-query tutorial
- Nova provider setup
- Contributor / local-dev startup
- Kubernetes install
- Automatic browser launch
- Multi-arch images

## Testing

A release candidate passes first-start only when all of these succeed on a clean machine with Docker installed and no CompassX containers:

1. The README one-liner completes without a git clone.
2. The installer prints the ready line.
3. `http://localhost:5173` loads.
4. `http://localhost:8000/healthcheck` succeeds.
5. Jobs, notebooks, storage, and MLflow containers from the pack are running.
6. A missing image tag fails with the image name, not a generic Compose error.
7. A stopped Docker daemon fails with the Docker-not-running message.
8. The release zip contains the dedicated Compose file, `init.sql`, Prometheus config, both Airflow DAG files, installer scripts, and `QUICKSTART.txt`.
9. Pack Compose has no `build:` step and no repository source mounts.

Windows PowerShell and one Unix shell are both required for the release gate.

## Implementation notes

This spec changes four surfaces together:

1. Dedicated first-start files under `deployments/quickstart/`: Compose, installer scripts, and `QUICKSTART.txt`.
2. Release workflow: publish all required images, copy canonical pack files, pin existing image tags, zip the pack, and attach the zip plus installer scripts.
3. First-start Compose: pull-only, pack-relative config, no source mounts.
4. Installer scripts: prerequisite checks, download, wait, ready line, failure messages.
5. GitHub README: replace the clone-and-compose quick start with the one-liner.

Until those four land together, the README must not advertise the one-liner.
