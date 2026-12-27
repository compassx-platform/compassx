"""Convenience endpoint lookup for legacy config classes.

Config classes (airflow/EG/rustfs/storage) call resolve_url()/resolve()
instead of hardcoding if-local-else-k8s-DNS logic. Explicit env-var
overrides in those classes still win — this is only the default path.

Uses a module-level lazily-built registry (one per process, derived from
COMPASSX_PLATFORM_PROFILE). Rebuild with reset_registry() in tests.
"""

from __future__ import annotations

import os

from compassx.models import ServiceEndpoint, ServiceNotFoundError

_registry = None


def get_registry():
    global _registry
    if _registry is None:
        from compassx.registry import YamlServiceRegistry, load_profile

        _registry = YamlServiceRegistry.from_files(load_profile())
    return _registry


def reset_registry() -> None:
    global _registry
    _registry = None


def resolve(name: str) -> ServiceEndpoint:
    return get_registry().get_service(name)


def resolve_url(name: str, *, protocol: str | None = None) -> str:
    endpoint = resolve(name)
    if protocol:
        return f"{protocol}://{endpoint.address}"
    return endpoint.base_url


def try_resolve_url(name: str, fallback: str, *, protocol: str | None = None) -> str:
    """Resolve or return fallback (keeps legacy behavior if registry
    misconfigured — never crash config import)."""
    try:
        return resolve_url(name, protocol=protocol)
    except (ServiceNotFoundError, Exception):  # noqa: BLE001 - config must not crash
        return fallback


_CONTAINER_FALLBACKS = {
    "local-dev": {
        "backend": "http://host.docker.internal:8000",
        "rustfs": "http://rustfs:9000",
    },
    "docker": {
        "backend": "http://backend:8000",
        "rustfs": "http://rustfs:9000",
    },
    "kubernetes-local": {
        "backend": "http://compassx-backend.compassx.svc.cluster.local:8000",
        "rustfs": "http://rustfs.compassx.svc.cluster.local:9000",
    },
    "kubernetes-cloud": {
        "backend": "http://compassx-backend.compassx.svc.cluster.local:8000",
        "rustfs": "http://rustfs.compassx.svc.cluster.local:9000",
    },
}


def container_fallback_url(name: str, fallback: str | None = None) -> str:
    """Return a container-reachable URL when the registry cannot resolve *name*."""
    profile = os.environ.get("COMPASSX_PLATFORM_PROFILE", "local-dev")
    mapped = _CONTAINER_FALLBACKS.get(profile, {}).get(name)
    if mapped:
        return mapped
    if fallback:
        return fallback
    if name == "backend":
        return "http://host.docker.internal:8000"
    return fallback or ""


def _container_reachable_env_url(name: str) -> str | None:
    """Prefer deployment env URLs that containers can already reach."""
    raw = ""
    if name == "backend":
        raw = os.environ.get("COMPASSX_BACKEND_URL", "")
    elif name == "rustfs":
        raw = (
            os.environ.get("STORAGE_ENDPOINT")
            or os.environ.get("RUSTFS_INTERNAL_ENDPOINT")
            or os.environ.get("RUSTFS_ENDPOINT")
            or ""
        )
    raw = raw.strip()
    if not raw:
        return None
    url = raw if raw.startswith(("http://", "https://")) else f"http://{raw}"
    host = url.split("://", 1)[1].split("/", 1)[0].split(":")[0]
    if host in {"localhost", "127.0.0.1"}:
        return None
    return url.rstrip("/")


def try_resolve_url_container(name: str, fallback: str) -> str:
    """Resolve from container perspective — for URLs injected into pods/kernels.

    In kubernetes mode this returns the cluster-internal DNS URL.
    In docker mode this returns the docker-network hostname.
    Falls back to a profile-aware container URL if the registry is not configured.
    """
    env_url = _container_reachable_env_url(name)
    if env_url:
        return env_url
    resolved_fallback = container_fallback_url(name, fallback)
    try:
        from compassx.registry import YamlServiceRegistry, load_profile

        profile = load_profile()
        registry = YamlServiceRegistry.from_files(profile, perspective="container")
        endpoint = registry.get_service(name)
        # A container cannot reach a host-local service through localhost.
        # In local-dev the backend runs on the host while notebook kernels run
        # inside Docker, so rewrite localhost/127.0.0.1 to the host gateway.
        if endpoint.host in {"localhost", "127.0.0.1"}:
            host_gateway = os.environ.get("COMPASSX_HOST_GATEWAY", "host.docker.internal")
            return endpoint.base_url.replace(endpoint.host, host_gateway, 1)
        return endpoint.base_url
    except (ServiceNotFoundError, Exception):  # noqa: BLE001
        return resolved_fallback


def platform_backend_env(*, container: bool) -> dict[str, str]:
    """CompassX API address for a launched application.

    Container callers get the profile's container address: the host gateway
    when the backend runs on the host, or cluster DNS on Kubernetes. Host
    callers get the address a process on this machine can use.
    """
    if container:
        url = try_resolve_url_container("backend", container_fallback_url("backend"))
    else:
        url = try_resolve_url("backend", "http://localhost:8000")
    return {"COMPASSX_BACKEND_URL": url}
