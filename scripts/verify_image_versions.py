"""Fail if any pinned CompassX image tag is missing from the registry."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSIONS_FILE = ROOT / "deployments" / "image-versions.yaml"


def load_images() -> list[tuple[str, str]]:
    images: list[tuple[str, str]] = []
    in_images = False
    for raw in VERSIONS_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if line.startswith("images:"):
            in_images = True
            continue
        if in_images and ":" in line:
            name, tag = line.split(":", 1)
            images.append((name.strip(), tag.strip()))
    if not images:
        raise SystemExit("no images found in image-versions.yaml")
    return images


def main() -> None:
    missing: list[str] = []
    for name, tag in load_images():
        image = f"ghcr.io/compassx-platform/{name}:{tag}"
        print(f"checking {image}")
        result = subprocess.run(
            ["docker", "manifest", "inspect", image],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            missing.append(image)
            print(result.stderr.strip() or result.stdout.strip())
    if missing:
        raise SystemExit("unpublished image tags: " + ", ".join(missing))
    print("all pinned CompassX image tags are published")


if __name__ == "__main__":
    sys.exit(main())
