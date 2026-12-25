"""Build the CompassX first-start starter pack from canonical repo sources."""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSIONS_FILE = ROOT / "deployments" / "image-versions.yaml"
TAG_PLACEHOLDER = "__COMPASSX_TAG__"

PACK_SOURCES = {
    "docker-compose.yml": ROOT / "deployments" / "quickstart" / "docker-compose.yml",
    "postgres/init.sql": ROOT / "deployments" / "docker-compose" / "postgres" / "init.sql",
    "prometheus/prometheus.yml": ROOT / "deployments" / "docker-compose" / "prometheus" / "prometheus.yml",
    "airflow/dags/compassx_factory_shard_1.py": ROOT / "backend" / "shared" / "airflow" / "dags" / "compassx_factory_shard_1.py",
    "airflow/dags/compassx_operator.py": ROOT / "backend" / "shared" / "airflow" / "dags" / "compassx_operator.py",
    "install.ps1": ROOT / "deployments" / "quickstart" / "install.ps1",
    "install.sh": ROOT / "deployments" / "quickstart" / "install.sh",
    "QUICKSTART.txt": ROOT / "deployments" / "quickstart" / "QUICKSTART.txt",
}

COMPASSX_IMAGES = (
    "backend",
    "frontend",
    "enterprise-gateway",
    "airflow-notebook-runner",
    "compute-duckdb",
    "jupyter-server",
    "compassx-sandbox-host",
)

FORBIDDEN_COMPOSE_PATTERNS = (
    (re.compile(r"(?m)^\s*build\s*:"), "build:"),
    (re.compile(r"\.\./\.\./backend"), "repository backend source mount"),
    (re.compile(r"\.\./\.\./data"), "repository data mount"),
    (re.compile(r"\.\./\.\./frontend"), "repository frontend source"),
    (re.compile(r"seaweedfs|minio", re.IGNORECASE), "legacy object store"),
)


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
    missing = [name for name in ("platform", *COMPASSX_IMAGES) if not versions.get(name)]
    if missing:
        raise SystemExit(f"image-versions.yaml missing: {', '.join(missing)}")
    return versions


def require_sources() -> None:
    missing = [str(path.relative_to(ROOT)) for path in PACK_SOURCES.values() if not path.is_file()]
    if missing:
        raise SystemExit("missing starter pack sources: " + ", ".join(missing))


def pack_prometheus(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if "host.docker.internal" in line:
            line = line.replace(', "host.docker.internal:8000"', "").replace('"host.docker.internal:8000", ', "")
            if "host.docker.internal" in line:
                continue
        lines.append(line)
    packed = "\n".join(lines).rstrip() + "\n"
    if "host.docker.internal" in packed:
        raise SystemExit("pack Prometheus config still contains host.docker.internal")
    if "backend:8000" not in packed:
        raise SystemExit("pack Prometheus config is missing the backend:8000 target")
    return packed


def pin_images(compose_text: str, versions: dict[str, str]) -> str:
    for image in COMPASSX_IMAGES:
        compose_text = re.sub(
            rf"(ghcr\.io/compassx-platform/{re.escape(image)}):[A-Za-z0-9._-]+",
            rf"\1:{versions[image]}",
            compose_text,
        )
    return compose_text


def stamp_tag(text: str, tag: str) -> str:
    if TAG_PLACEHOLDER not in text:
        raise SystemExit("installer or quickstart file is missing the release tag placeholder")
    return text.replace(TAG_PLACEHOLDER, tag)


def validate_compose(compose_text: str, versions: dict[str, str]) -> None:
    for pattern, label in FORBIDDEN_COMPOSE_PATTERNS:
        if pattern.search(compose_text):
            raise SystemExit(f"pack Compose still contains {label}")
    if "rustfs/rustfs:" not in compose_text:
        raise SystemExit("pack Compose is missing the RustFS image")
    if "./postgres/init.sql" not in compose_text:
        raise SystemExit("pack Compose is missing the pack-relative init.sql mount")
    if "./airflow/dags" not in compose_text:
        raise SystemExit("pack Compose is missing the pack-relative Airflow DAG mount")
    for image in COMPASSX_IMAGES:
        expected = f"ghcr.io/compassx-platform/{image}:{versions[image]}"
        if expected not in compose_text:
            raise SystemExit(f"pack Compose is missing pinned image {expected}")
    for env_name, image in (
        ("COMPASSX_DUCKDB_IMAGE", "compute-duckdb"),
        ("COMPASSX_NOTEBOOK_JOB_IMAGE", "airflow-notebook-runner"),
        ("COMPASSX_SANDBOX_IMAGE", "compassx-sandbox-host"),
    ):
        expected = f"{env_name}: ghcr.io/compassx-platform/{image}:{versions[image]}"
        if expected not in compose_text:
            raise SystemExit(f"pack Compose is missing runtime pin {expected}")


def write_zip(staging: Path, zip_path: Path) -> None:
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(staging.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(staging).as_posix())


def build_pack(tag: str, output_dir: Path) -> Path:
    require_sources()
    versions = load_versions()
    if versions["platform"] != tag:
        raise SystemExit(
            f"image-versions.yaml platform is {versions['platform']}, expected {tag}"
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    staging = output_dir / f"compassx-{tag}-quickstart"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    for pack_path, source in PACK_SOURCES.items():
        destination = staging / pack_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        if pack_path == "docker-compose.yml":
            destination.write_text(pin_images(source.read_text(encoding="utf-8"), versions), encoding="utf-8")
        elif pack_path == "prometheus/prometheus.yml":
            destination.write_text(pack_prometheus(source.read_text(encoding="utf-8")), encoding="utf-8")
        elif pack_path in {"install.ps1", "install.sh", "QUICKSTART.txt"}:
            destination.write_text(stamp_tag(source.read_text(encoding="utf-8"), tag), encoding="utf-8")
        else:
            shutil.copy2(source, destination)

    compose_text = (staging / "docker-compose.yml").read_text(encoding="utf-8")
    validate_compose(compose_text, versions)

    zip_path = output_dir / f"compassx-{tag}-quickstart.zip"
    write_zip(staging, zip_path)
    shutil.copy2(staging / "install.ps1", output_dir / "install.ps1")
    shutil.copy2(staging / "install.sh", output_dir / "install.sh")
    print(f"wrote {zip_path}")
    return zip_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True, help="Release tag, for example v0.18.4")
    parser.add_argument("--output-dir", default="dist", help="Directory for the zip and installer scripts")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    tag = args.tag if args.tag.startswith("v") else f"v{args.tag}"
    build_pack(tag, Path(args.output_dir))


if __name__ == "__main__":
    sys.exit(main())
