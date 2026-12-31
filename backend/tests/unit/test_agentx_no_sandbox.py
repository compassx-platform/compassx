from pathlib import Path


def test_agentx_package_does_not_import_sandbox():
    root = Path(__file__).resolve().parents[2] / "app" / "agentx"
    text = "\n".join(path.read_text(encoding="utf-8") for path in root.rglob("*.py"))
    assert "sandbox_service" not in text
    assert "DockerSandboxDriver" not in text
    assert "KubernetesSandboxDriver" not in text
