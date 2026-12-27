from pathlib import Path

from compassx.launchers.docker_compose import DockerComposeLauncher
from compassx.lookup import platform_backend_env, reset_registry
from compassx.registry.profile import load_profile
from services.airflow.config import AirflowSettings


def test_compose_env_uses_lookup_for_container_backend(monkeypatch):
    reset_registry()
    monkeypatch.setenv("COMPASSX_PLATFORM_PROFILE", "local-dev")
    monkeypatch.delenv("COMPASSX_BACKEND_URL", raising=False)
    launcher = DockerComposeLauncher(load_profile("local-dev"), Path("."))
    env = launcher._compose_env()
    assert env["COMPASSX_BACKEND_URL"] == platform_backend_env(container=True)["COMPASSX_BACKEND_URL"]
    assert env["COMPASSX_BACKEND_URL"] == "http://host.docker.internal:8000"


def test_airflow_backend_api_url_uses_container_lookup(monkeypatch):
    reset_registry()
    monkeypatch.setenv("COMPASSX_PLATFORM_PROFILE", "local-dev")
    monkeypatch.delenv("AIRFLOW_BACKEND_API_URL", raising=False)
    settings = AirflowSettings(AIRFLOW_BACKEND_API_URL="")
    assert settings.backend_api_url() == "http://host.docker.internal:8000"
