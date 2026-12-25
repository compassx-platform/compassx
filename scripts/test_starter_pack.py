"""Validate starter pack generation without publishing a release."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {
    "docker-compose.yml",
    "postgres/init.sql",
    "prometheus/prometheus.yml",
    "airflow/dags/compassx_factory_shard_1.py",
    "airflow/dags/compassx_operator.py",
    "install.ps1",
    "install.sh",
    "QUICKSTART.txt",
}


def platform_tag() -> str:
    for raw in (ROOT / "deployments" / "image-versions.yaml").read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line.startswith("platform:"):
            return line.split(":", 1)[1].strip()
    raise SystemExit("image-versions.yaml is missing platform")


def main() -> None:
    tag = platform_tag()
    with tempfile.TemporaryDirectory() as tmp:
        output_dir = Path(tmp)
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_starter_pack.py"), "--tag", tag, "--output-dir", str(output_dir)],
            check=True,
        )
        zip_path = output_dir / f"compassx-{tag}-quickstart.zip"
        if not zip_path.is_file():
            raise SystemExit(f"missing {zip_path.name}")
        with zipfile.ZipFile(zip_path) as archive:
            names = set(archive.namelist())
            missing = sorted(REQUIRED - names)
            if missing:
                raise SystemExit("starter pack zip missing: " + ", ".join(missing))
            compose = archive.read("docker-compose.yml").decode("utf-8")
            prometheus = archive.read("prometheus/prometheus.yml").decode("utf-8")
            quickstart = archive.read("QUICKSTART.txt").decode("utf-8")
        if "build:" in compose:
            raise SystemExit("starter pack Compose contains build:")
        if "../../backend" in compose or "../../data" in compose:
            raise SystemExit("starter pack Compose still mounts repository paths")
        if "host.docker.internal" in prometheus:
            raise SystemExit("starter pack Prometheus config still contains host.docker.internal")
        if tag not in quickstart:
            raise SystemExit("QUICKSTART.txt is not stamped with the release tag")
        if "rustfs/rustfs:" not in compose:
            raise SystemExit("starter pack Compose is missing RustFS")
        if "seaweedfs" in compose.lower() or "minio" in compose.lower():
            raise SystemExit("starter pack Compose still references a legacy object store")
        if "./postgres/init.sql" not in compose or "./airflow/dags" not in compose:
            raise SystemExit("starter pack Compose is missing pack-relative mounts")
        install_ps1 = (output_dir / "install.ps1").read_text(encoding="utf-8")
        install_sh = (output_dir / "install.sh").read_text(encoding="utf-8")
        if tag not in install_ps1 or tag not in install_sh:
            raise SystemExit("installer scripts are not stamped with the release tag")
        if not (output_dir / "install.ps1").is_file() or not (output_dir / "install.sh").is_file():
            raise SystemExit("installer scripts were not written beside the zip")
        print(f"starter pack {zip_path.name} contains {len(names)} files")
        for name in sorted(names):
            print(f"  {name}")


if __name__ == "__main__":
    sys.exit(main())
