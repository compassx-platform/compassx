"""Ingress and URL resolution service for multi-mode environments (local-dev, docker, kubernetes)."""
import os
import re
import subprocess
import logging
from typing import Optional, Dict, Any

from app.config import settings

logger = logging.getLogger(__name__)


def preview_url_from_endpoints(endpoints: Optional[Dict[str, Any]], fallback: str) -> str:
    """Pick the published gateway URL. Port 8080 is the in-sandbox preview proxy."""
    endpoints = endpoints or {}
    for key in ("8080", "9201"):
        url = endpoints.get(key)
        if isinstance(url, str) and url.startswith("http"):
            return url.rstrip("/") + "/"
    for url in endpoints.values():
        if isinstance(url, str) and url.startswith("http"):
            return url.rstrip("/") + "/"
    return fallback if fallback.endswith("/") else fallback + "/"


class IngressService:
    """Centralized URL, domain, and ingress resolution for applications and Omnigent Dev Studio."""

    def __init__(self):
        self._mode_override: Optional[str] = None
        self._cached_mode: Optional[str] = None

    def set_mode_override(self, mode: Optional[str]) -> None:
        """Testing hook to explicitly override mode."""
        self._mode_override = mode
        self._cached_mode = None

    def get_active_mode(self) -> str:
        """Determine active deployment/runtime mode: 'kubernetes' | 'docker' | 'local'."""
        if self._mode_override:
            return self._mode_override.lower()
        if self._cached_mode:
            return self._cached_mode

        mode = self._resolve_active_mode()
        self._cached_mode = mode
        return mode

    def _resolve_active_mode(self) -> str:
        explicit = (settings.APP_RUNNER_MODE or os.getenv("APP_RUNNER_MODE", "")).strip().lower()
        if explicit in ("kubernetes", "k8s"):
            return "kubernetes"
        if explicit == "docker":
            return "docker"
        if explicit in ("local", "local-dev"):
            return "local"

        # Compose sets this even when the backend image has no docker CLI.
        # The Python Docker SDK talks to the socket; mode must not depend on the CLI.
        profile = os.getenv("COMPASSX_PLATFORM_PROFILE", "").strip().lower()
        if profile in ("docker", "compose", "docker-compose"):
            return "docker"
        if profile in ("kubernetes", "k8s", "kubernetes-local", "kubernetes-cloud"):
            return "kubernetes"

        # Check CompassX compute environment
        try:
            from app.compute.services.config import compute_settings
            if compute_settings.is_k8s() or os.getenv("KUBERNETES_SERVICE_HOST"):
                return "kubernetes"
        except Exception:
            if os.getenv("KUBERNETES_SERVICE_HOST"):
                return "kubernetes"

        if os.path.exists("/var/run/docker.sock") or os.getenv("DOCKER_HOST"):
            return "docker"

        # Check Docker availability
        try:
            res = subprocess.run(["docker", "version"], capture_output=True, text=True, timeout=5, check=False)
            if res.returncode == 0:
                return "docker"
        except Exception:
            pass

        return "local"

    def is_kubernetes(self) -> bool:
        return self.get_active_mode() == "kubernetes"

    def is_docker(self) -> bool:
        return self.get_active_mode() == "docker"

    def is_local(self) -> bool:
        return self.get_active_mode() == "local"

    # ── Live Application URL Resolution ─────────────────────────────────────

    def get_app_domain(self, app) -> str:
        """Get the subdomain / FQDN for a production app in Kubernetes."""
        slug = getattr(app, "slug", str(app))
        base_domain = settings.APP_BASE_DOMAIN.strip().lstrip(".")
        template = settings.APP_DOMAIN_TEMPLATE
        if "{slug}" in template and "{base_domain}" in template:
            return template.format(slug=slug, base_domain=base_domain)
        elif "{slug}" in template:
            return template.format(slug=slug)
        return f"{slug}.{base_domain}"

    def get_app_url(self, app, host_port: Optional[int] = None) -> str:
        """Resolve public live URL for an application."""
        mode = self.get_active_mode()
        slug = getattr(app, "slug", str(app))
        if mode == "kubernetes":
            domain = self.get_app_domain(app)
            # 1. Custom Public Domain (e.g. app1.domain.com)
            if domain and not any(domain.endswith(ext) for ext in (".internal", ".local", ".lan")):
                scheme = "https" if getattr(settings, "K8S_USE_HTTPS", True) else "http"
                return f"{scheme}://{domain}"

            # 2. Path-based ingress routing on specific ingress host / IP
            ingress_host = getattr(settings, "K8S_INGRESS_HOST", "") or os.getenv("K8S_INGRESS_HOST", "")
            if ingress_host:
                scheme = "https" if getattr(settings, "K8S_USE_HTTPS", True) else "http"
                return f"{scheme}://{ingress_host}/apps/{slug}/"

            # 3. Universal path-based relative URL
            return f"/apps/{slug}/"

        port = host_port or 8080
        return f"http://localhost:{port}"

    # ── Dev Sandbox URL Resolution ──────────────────────────────────────────

    def get_app_dev_domain(self, app) -> str:
        """Get the subdomain for a dev sandbox container/pod in Kubernetes."""
        slug = getattr(app, "slug", str(app))
        base_domain = settings.APP_BASE_DOMAIN.strip().lstrip(".")
        return f"{slug}-dev.{base_domain}"

    def get_app_dev_url(self, app, dev_port: Optional[int] = None) -> str:
        """Resolve public preview URL for a development sandbox."""
        mode = self.get_active_mode()
        slug = getattr(app, "slug", str(app))
        if mode == "kubernetes":
            domain = self.get_app_dev_domain(app)
            # 1. Custom Public Domain
            if domain and not any(domain.endswith(ext) for ext in (".internal", ".local", ".lan")):
                scheme = "https" if getattr(settings, "K8S_USE_HTTPS", True) else "http"
                return f"{scheme}://{domain}"

            # 2. Path-based ingress routing on specific ingress host / IP
            ingress_host = getattr(settings, "K8S_INGRESS_HOST", "") or os.getenv("K8S_INGRESS_HOST", "")
            if ingress_host:
                scheme = "https" if getattr(settings, "K8S_USE_HTTPS", True) else "http"
                return f"{scheme}://{ingress_host}/apps/{slug}-dev/"

            # 3. Universal path-based relative URL
            return f"/apps/{slug}-dev/"

        port = dev_port or 9201
        return f"http://localhost:{port}"

    def preview_url_for_app(self, app) -> str:
        """Browser URL for the sandbox gateway.

        Docker publishes container port 8080 on a host port. That mapping is
        the preview. A fixed ``localhost:9201`` is only the fallback when no
        sandbox endpoint has been published yet.
        """
        endpoints: Dict[str, Any] = {}
        try:
            from app.sandbox.service import sandbox_service

            inst = sandbox_service.find_active_sandbox(
                sandbox_id=f"dev-app-{getattr(app, 'id', '')}",
                consumer_key=f"app_{getattr(app, 'id', '')}",
                consumer_module="app",
            )
            if inst is not None and inst.endpoints:
                endpoints = dict(inst.endpoints)
        except Exception:
            logger.debug("Could not read sandbox endpoints for preview", exc_info=True)
        return preview_url_from_endpoints(endpoints, self.get_app_dev_url(app, 9201))

    # ── Omnigent Server URL Resolution ──────────────────────────────────────

    def get_omnigent_domain(self) -> str:
        """Get the FQDN for the shared Omnigent Server in Kubernetes (e.g. devstudio.domain.com)."""
        base_domain = settings.APP_BASE_DOMAIN.strip().lstrip(".")
        template = settings.OMNIGENT_DOMAIN_TEMPLATE
        if "{base_domain}" in template:
            return template.format(base_domain=base_domain)
        return f"devstudio.{base_domain}"

    def get_omnigent_public_url(self) -> str:
        """Resolve the browser-facing Omnigent Server URL (Dev Studio)."""
        if settings.OMNIGENT_PUBLIC_URL:
            return settings.OMNIGENT_PUBLIC_URL.rstrip("/")

        mode = self.get_active_mode()
        if mode == "kubernetes":
            domain = self.get_omnigent_domain()
            if domain and not any(domain.endswith(ext) for ext in (".internal", ".local", ".lan")):
                scheme = "https" if getattr(settings, "K8S_USE_HTTPS", True) else "http"
                return f"{scheme}://{domain}"

            ingress_host = getattr(settings, "K8S_INGRESS_HOST", "") or os.getenv("K8S_INGRESS_HOST", "")
            if ingress_host:
                scheme = "https" if getattr(settings, "K8S_USE_HTTPS", True) else "http"
                return f"{scheme}://{ingress_host}/devstudio"

            return "/devstudio"

        return (getattr(settings, "OMNIGENT_SERVER_URL", "") or "http://localhost:6767").rstrip("/")

    def get_omnigent_internal_url(self) -> str:
        """Resolve cluster/container internal URL for daemon agents to connect."""
        if settings.OMNIGENT_INTERNAL_URL:
            return settings.OMNIGENT_INTERNAL_URL.rstrip("/")

        mode = self.get_active_mode()
        if mode == "kubernetes":
            ns = settings.K8S_NAMESPACE
            return f"http://compassx-omnigent-server.{ns}.svc.cluster.local:6767"
        elif mode == "docker":
            return "http://compassx-omnigent-server:6767"
        else:
            return "http://localhost:6767"

    def get_omnigent_session_url(self, session_id: str) -> str:
        """Construct full URL to an Omnigent session."""
        base = self.get_omnigent_public_url()
        return base

    # ── Agent sandbox preview ───────────────────────────────────────────────

    def sandbox_preview_host(self, sandbox_id: str) -> str:
        """Public host for one sandbox, for example ``sb-24a043e1df.example.nip.io``."""
        from app.sandbox.drivers.k8s_driver import _sanitize_k8s_name

        label = _sanitize_k8s_name(sandbox_id)
        base = settings.APP_BASE_DOMAIN.strip().lstrip(".")
        return f"{label}.{base}"

    def sandbox_preview_url(self, sandbox_id: str) -> str:
        """Browser URL for a sandbox preview. The host is the sandbox, and the app stays at /."""
        scheme = "https" if getattr(settings, "K8S_USE_HTTPS", True) else "http"
        return f"{scheme}://{self.sandbox_preview_host(sandbox_id)}"

    def sandbox_service_name(self, sandbox_id: str) -> str:
        from app.sandbox.drivers.k8s_driver import _sanitize_k8s_name

        return f"compassx-sb-{_sanitize_k8s_name(sandbox_id)}"

    def ensure_sandbox_ingress(
        self,
        sandbox_id: str,
        service_name: Optional[str] = None,
        service_port: int = 8080,
        namespace: Optional[str] = None,
    ) -> bool:
        """Publish one sandbox on its own host so a browser can open the app running on port 8080.

        The path is not rewritten. Vite keeps serving ``/`` and its live-reload socket.
        """
        try:
            from app.compute.services.k8s_client import get_k8s_client
            from kubernetes import client
            from kubernetes.client.exceptions import ApiException

            k8s = get_k8s_client()
            if not k8s:
                return False

            host = self.sandbox_preview_host(sandbox_id)
            label = host.split(".", 1)[0]
            ns = namespace or settings.K8S_NAMESPACE or "compassx"
            target_svc = service_name or self.sandbox_service_name(sandbox_id)
            ingress_name = f"cx-pv-{label}"[:63]
            tls_secret = settings.K8S_INGRESS_TLS_SECRET or (f"{label}-tls" if settings.K8S_ENABLE_AUTO_TLS else "")
            tls_list = [client.V1IngressTLS(hosts=[host], secret_name=tls_secret)] if tls_secret else None

            annotations = {
                "nginx.ingress.kubernetes.io/ssl-redirect": "false",
                "nginx.ingress.kubernetes.io/force-ssl-redirect": "false",
                "nginx.ingress.kubernetes.io/proxy-http-version": "1.1",
                "nginx.ingress.kubernetes.io/proxy-read-timeout": "3600",
                "nginx.ingress.kubernetes.io/proxy-send-timeout": "3600",
            }
            if getattr(settings, "K8S_INGRESS_CLUSTER_ISSUER", None) and settings.K8S_ENABLE_AUTO_TLS and not settings.K8S_INGRESS_TLS_SECRET:
                annotations["cert-manager.io/cluster-issuer"] = settings.K8S_INGRESS_CLUSTER_ISSUER

            ingress_body = client.V1Ingress(
                api_version="networking.k8s.io/v1",
                kind="Ingress",
                metadata=client.V1ObjectMeta(
                    name=ingress_name,
                    namespace=ns,
                    labels={
                        "compassx/managed": "true",
                        "compassx/role": "sandbox-preview",
                        "compassx/sandbox-id": label,
                    },
                    annotations=annotations,
                ),
                spec=client.V1IngressSpec(
                    ingress_class_name=settings.K8S_INGRESS_CLASS,
                    tls=tls_list,
                    rules=[
                        client.V1IngressRule(
                            host=host,
                            http=client.V1HTTPIngressRuleValue(
                                paths=[
                                    client.V1HTTPIngressPath(
                                        path="/",
                                        path_type="Prefix",
                                        backend=client.V1IngressBackend(
                                            service=client.V1IngressServiceBackend(
                                                name=target_svc,
                                                port=client.V1ServiceBackendPort(number=service_port),
                                            )
                                        ),
                                    ),
                                ]
                            ),
                        ),
                    ],
                ),
            )

            try:
                k8s.networking().replace_namespaced_ingress(name=ingress_name, namespace=ns, body=ingress_body)
                logger.info("Updated sandbox preview ingress %s for %s", ingress_name, host)
            except ApiException as exc:
                if exc.status == 404:
                    k8s.networking().create_namespaced_ingress(namespace=ns, body=ingress_body)
                    logger.info("Created sandbox preview ingress %s for %s", ingress_name, host)
                else:
                    raise
            return True
        except Exception as exc:
            logger.warning("Could not publish sandbox preview for %s: %s", sandbox_id, exc)
            return False

    def delete_sandbox_ingress(self, sandbox_id: str, namespace: Optional[str] = None) -> bool:
        """Remove the preview host when the sandbox goes away."""
        try:
            from app.compute.services.k8s_client import get_k8s_client

            k8s = get_k8s_client()
            if not k8s:
                return False
            host = self.sandbox_preview_host(sandbox_id)
            label = host.split(".", 1)[0]
            ns = namespace or settings.K8S_NAMESPACE or "compassx"
            k8s.networking().delete_namespaced_ingress(name=f"cx-pv-{label}"[:63], namespace=ns)
            return True
        except Exception as exc:
            if getattr(exc, "status", None) == 404:
                return True
            logger.debug("Could not delete sandbox preview ingress for %s: %s", sandbox_id, exc)
            return False

    def ensure_app_ingress(
        self,
        app,
        service_name: Optional[str] = None,
        service_port: int = 8080,
        is_dev: bool = True,
    ) -> bool:
        """Ensure Kubernetes Ingress resource with Let's Encrypt TLS exists for an app.

        Dev ingresses strictly own ``{slug}-dev.{base_domain}`` and prod ingresses
        strictly own ``{slug}.{base_domain}`` so a stopped dev sandbox never shadows
        the production domain in ingress-nginx.
        """
        if not self.is_kubernetes():
            return False

        try:
            from app.compute.services.k8s_client import get_k8s_client
            from kubernetes import client
            from kubernetes.client.exceptions import ApiException

            k8s = get_k8s_client()
            if not k8s:
                return False

            ns = settings.K8S_NAMESPACE
            app_id = getattr(app, "id", str(app))
            clean_id = re.sub(r"[^a-z0-9-]", "-", str(app_id).lower()).strip("-")
            slug = getattr(app, "slug", clean_id)
            if not slug:
                slug = clean_id

            domain = self.get_app_dev_domain(app) if is_dev else self.get_app_domain(app)
            path_slug = f"{slug}-dev" if is_dev else slug
            target_svc = service_name or (f"compassx-sb-dev-app-{clean_id}" if is_dev else f"compassx-app-{clean_id}")
            ingress_name = f"compassx-app-dev-{clean_id}-ingress" if is_dev else f"compassx-app-{clean_id}-ingress"

            tls_secret = settings.K8S_INGRESS_TLS_SECRET or (f"{path_slug}-tls" if settings.K8S_ENABLE_AUTO_TLS else "")
            tls_list = [client.V1IngressTLS(hosts=[domain], secret_name=tls_secret)] if tls_secret else None

            rules = [
                client.V1IngressRule(
                    host=domain,
                    http=client.V1HTTPIngressRuleValue(
                        paths=[
                            client.V1HTTPIngressPath(
                                path="/()(.*)",
                                path_type="ImplementationSpecific",
                                backend=client.V1IngressBackend(
                                    service=client.V1IngressServiceBackend(
                                        name=target_svc,
                                        port=client.V1ServiceBackendPort(number=service_port),
                                    )
                                ),
                            ),
                        ]
                    ),
                ),
                client.V1IngressRule(
                    http=client.V1HTTPIngressRuleValue(
                        paths=[
                            client.V1HTTPIngressPath(
                                path=f"/apps/{path_slug}(/|$)(.*)",
                                path_type="ImplementationSpecific",
                                backend=client.V1IngressBackend(
                                    service=client.V1IngressServiceBackend(
                                        name=target_svc,
                                        port=client.V1ServiceBackendPort(number=service_port),
                                    )
                                ),
                            ),
                        ]
                    ),
                ),
            ]

            annotations = {
                "nginx.ingress.kubernetes.io/ssl-redirect": "false",
                "nginx.ingress.kubernetes.io/force-ssl-redirect": "false",
                "nginx.ingress.kubernetes.io/proxy-read-timeout": "3600",
                "nginx.ingress.kubernetes.io/proxy-send-timeout": "3600",
                "nginx.ingress.kubernetes.io/rewrite-target": "/$2",
                "nginx.ingress.kubernetes.io/use-regex": "true",
            }
            if getattr(settings, "K8S_INGRESS_CLUSTER_ISSUER", None):
                annotations["cert-manager.io/cluster-issuer"] = settings.K8S_INGRESS_CLUSTER_ISSUER

            ingress_body = client.V1Ingress(
                api_version="networking.k8s.io/v1",
                kind="Ingress",
                metadata=client.V1ObjectMeta(
                    name=ingress_name,
                    namespace=ns,
                    labels={
                        "app.kubernetes.io/instance": slug,
                        "compassx/app-id": clean_id,
                        "compassx/managed": "true",
                        "compassx/role": "dev" if is_dev else "prod",
                    },
                    annotations=annotations,
                ),
                spec=client.V1IngressSpec(
                    ingress_class_name=settings.K8S_INGRESS_CLASS,
                    tls=tls_list,
                    rules=rules,
                ),
            )

            try:
                k8s.networking().replace_namespaced_ingress(name=ingress_name, namespace=ns, body=ingress_body)
                logger.info("Updated Ingress %s with TLS for app %s (%s)", ingress_name, slug, domain)
            except ApiException as exc:
                if exc.status == 404:
                    k8s.networking().create_namespaced_ingress(namespace=ns, body=ingress_body)
                    logger.info("Created Ingress %s with TLS for app %s (%s)", ingress_name, slug, domain)
                else:
                    raise
            return True
        except Exception as e:
            logger.warning("Could not ensure app ingress for %s: %s", getattr(app, "slug", getattr(app, "id", "")), e)
            return False


ingress_service = IngressService()
