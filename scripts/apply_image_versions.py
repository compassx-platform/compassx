"""Apply deployments/image-versions.yaml to Compose, Helm, and runtime defaults."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSIONS_FILE = ROOT / "deployments" / "image-versions.yaml"


def load_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    in_images = False
    for raw in VERSIONS_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if line.startswith("platform:"):
            versions["platform"] = line.split(":", 1)[1].strip()
            continue
        if line.startswith("images:"):
            in_images = True
            continue
        if in_images and ":" in line:
            name, tag = line.split(":", 1)
            versions[name.strip()] = tag.strip()
    required = [
        "platform",
        "backend",
        "frontend",
        "enterprise-gateway",
        "airflow-notebook-runner",
        "compute-duckdb",
        "jupyter-server",
        "compassx-sandbox-host",
    ]
    missing = [name for name in required if not versions.get(name)]
    if missing:
        raise SystemExit(f"image-versions.yaml missing: {', '.join(missing)}")
    return versions


def replace_image(text: str, image: str, tag: str) -> str:
    return re.sub(
        rf"(ghcr\.io/compassx-platform/{re.escape(image)}):[A-Za-z0-9._-]+",
        rf"\1:{tag}",
        text,
    )


def replace_helm_tag(text: str, repository: str, tag: str) -> str:
    pattern = (
        rf"(repository:\s*ghcr\.io/compassx-platform/{re.escape(repository)}\s*\n"
        rf"\s*pullPolicy:[^\n]+\n"
        rf"\s*tag:\s*)\"[^\"]+\""
    )
    updated, count = re.subn(pattern, rf'\1"{tag}"', text)
    if count != 1:
        raise SystemExit(f"expected one Helm tag for {repository}, found {count}")
    return updated


def write_if_changed(path: Path, text: str) -> None:
    current = path.read_text(encoding="utf-8")
    if current != text:
        path.write_text(text, encoding="utf-8")
        print(f"updated {path.relative_to(ROOT)}")
    else:
        print(f"unchanged {path.relative_to(ROOT)}")


def main() -> None:
    versions = load_versions()
    compose_files = [
        ROOT / "deployments" / "docker-compose" / "docker-compose.yml",
        ROOT / "deployments" / "quickstart" / "docker-compose.yml",
    ]
    compose_images = (
        "backend",
        "frontend",
        "enterprise-gateway",
        "airflow-notebook-runner",
        "compute-duckdb",
        "jupyter-server",
        "compassx-sandbox-host",
    )
    for compose in compose_files:
        if not compose.exists():
            raise SystemExit(f"missing Compose file: {compose.relative_to(ROOT)}")
        compose_text = compose.read_text(encoding="utf-8")
        for image in compose_images:
            compose_text = replace_image(compose_text, image, versions[image])
        write_if_changed(compose, compose_text)

    values = ROOT / "deployments" / "helm" / "compassx" / "values.yaml"
    values_text = values.read_text(encoding="utf-8")
    for image in ("backend", "frontend", "enterprise-gateway"):
        values_text = replace_helm_tag(values_text, image, versions[image])
    values_text = replace_image(values_text, "airflow-notebook-runner", versions["airflow-notebook-runner"])
    write_if_changed(values, values_text)

    replacements = {
        ROOT / "backend" / "compassx" / "runtime" / "spec_builders.py": (
            ("compute-duckdb", versions["compute-duckdb"]),
            ("airflow-notebook-runner", versions["airflow-notebook-runner"]),
        ),
        ROOT / "backend" / "app" / "compute" / "services" / "runtimes.py": (
            ("compute-duckdb", versions["compute-duckdb"]),
        ),
        ROOT / "backend" / "app" / "sql_warehouse" / "warehouse" / "pod_orchestrator.py": (
            ("compute-duckdb", versions["compute-duckdb"]),
        ),
    }
    for path, image_tags in replacements.items():
        text = path.read_text(encoding="utf-8")
        for image, tag in image_tags:
            text = replace_image(text, image, tag)
        write_if_changed(path, text)

    sandbox_files = [
        ROOT / "backend" / "app" / "sandbox" / "drivers" / "k8s_driver.py",
        ROOT / "backend" / "app" / "services" / "drivers" / "kubernetes_driver.py",
        ROOT / "backend" / "app" / "apps" / "dev" / "prelude.py",
        ROOT / "backend" / "app" / "agent_runtime" / "lifecycle" / "application" / "create_session.py",
    ]
    sandbox_image = f"ghcr.io/compassx-platform/compassx-sandbox-host:{versions['compassx-sandbox-host']}"
    for path in sandbox_files:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        updated = re.sub(
            r"ghcr\.io/compassx-platform/compassx-sandbox-host:[A-Za-z0-9._-]+",
            sandbox_image,
            text,
        )
        write_if_changed(path, updated)

    print(f"applied image versions for platform {versions['platform']}")


if __name__ == "__main__":
    sys.exit(main())
