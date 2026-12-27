from compassx.lookup import (
    platform_backend_env,
    reset_registry,
    try_resolve_url_container,
)
from compassx.runtime.spec_builders import default_spec_builders
from services.fsspec_cx.cx_protocol import _rewrite_localhost_url


PROFILES = {
    "local-dev": {
        "backend": "http://host.docker.internal:8000",
        "catalog": "http://host.docker.internal:8000/api/v1/catalog",
        "rustfs": "http://rustfs:9000",
        "host_mount": True,
    },
    "docker": {
        "backend": "http://backend:8000",
        "catalog": "http://backend:8000/api/v1/catalog",
        "rustfs": "http://rustfs:9000",
        "host_mount": False,
    },
    "kubernetes-local": {
        "backend": "http://compassx-backend.compassx.svc.cluster.local:8000",
        "catalog": "http://compassx-backend.compassx.svc.cluster.local:8000/api/v1/catalog",
        "rustfs": "http://rustfs.compassx.svc.cluster.local:9000",
        "host_mount": False,
    },
    "kubernetes-cloud": {
        "backend": "http://compassx-backend.compassx.svc.cluster.local:8000",
        "catalog": "http://compassx-backend.compassx.svc.cluster.local:8000/api/v1/catalog",
        "rustfs": "http://rustfs.compassx.svc.cluster.local:9000",
        "host_mount": False,
    },
}


def test_container_job_urls_follow_each_profile(monkeypatch):
    for profile, expected in PROFILES.items():
        reset_registry()
        monkeypatch.setenv("COMPASSX_PLATFORM_PROFILE", profile)
        monkeypatch.delenv("COMPASSX_BACKEND_URL", raising=False)
        monkeypatch.delenv("STORAGE_ENDPOINT", raising=False)
        monkeypatch.delenv("RUSTFS_INTERNAL_ENDPOINT", raising=False)
        monkeypatch.delenv("RUSTFS_ENDPOINT", raising=False)
        assert platform_backend_env(container=True)["COMPASSX_BACKEND_URL"] == expected["backend"]
        assert try_resolve_url_container("backend", "") + "/api/v1/catalog" == expected["catalog"]
        assert try_resolve_url_container("rustfs", "") == expected["rustfs"]


def test_host_service_mount_only_when_backend_runs_on_host(monkeypatch):
    builder = default_spec_builders().get("notebook-job")
    for profile, expected in PROFILES.items():
        monkeypatch.setenv("COMPASSX_PLATFORM_PROFILE", profile)
        spec = builder.build("job-exec-1", user_id="user-1", env="local")
        mounted = any(volume.host_path for volume in spec.volumes)
        assert mounted is expected["host_mount"], profile


def test_container_lookup_prefers_helm_storage_endpoint(monkeypatch):
    reset_registry()
    monkeypatch.setenv("COMPASSX_PLATFORM_PROFILE", "kubernetes-cloud")
    monkeypatch.setenv("STORAGE_ENDPOINT", "http://compassx-rustfs:9000")
    assert try_resolve_url_container("rustfs", "") == "http://compassx-rustfs:9000"


def test_cx_localhost_rewrite_uses_injected_container_endpoints(monkeypatch):
    monkeypatch.setenv("COMPASSX_PLATFORM_PROFILE", "docker")
    assert (
        _rewrite_localhost_url("http://localhost:9000", "http://rustfs:9000")
        == "http://rustfs:9000"
    )
    monkeypatch.setenv("COMPASSX_PLATFORM_PROFILE", "kubernetes-cloud")
    rewritten = _rewrite_localhost_url(
        "http://localhost:8000",
        "http://compassx-backend.compassx.svc.cluster.local:8000",
    )
    assert rewritten == "http://compassx-backend.compassx.svc.cluster.local:8000"
