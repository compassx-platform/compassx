"""Preview URL and Docker runtime selection."""
from types import SimpleNamespace

from app.config import settings
from app.services.ingress_service import IngressService, preview_url_from_endpoints


def test_preview_uses_the_published_gateway_port():
    url = preview_url_from_endpoints(
        {"8080": "http://localhost:56574", "9201": "http://localhost:56575"},
        "http://localhost:9201/",
    )
    assert url == "http://localhost:56574/"


def test_preview_falls_back_when_no_endpoint_is_published():
    assert preview_url_from_endpoints({}, "http://localhost:9201") == "http://localhost:9201/"


def test_docker_profile_does_not_need_the_docker_cli(monkeypatch):
    monkeypatch.setattr(settings, "APP_RUNNER_MODE", "")
    monkeypatch.delenv("APP_RUNNER_MODE", raising=False)
    monkeypatch.setenv("COMPASSX_PLATFORM_PROFILE", "docker")

    def _no_cli(*_args, **_kwargs):
        raise FileNotFoundError("docker")

    monkeypatch.setattr("app.services.ingress_service.subprocess.run", _no_cli)
    assert IngressService().get_active_mode() == "docker"


def test_explicit_local_mode_wins_over_the_docker_profile(monkeypatch):
    monkeypatch.setattr(settings, "APP_RUNNER_MODE", "local")
    monkeypatch.setenv("COMPASSX_PLATFORM_PROFILE", "docker")
    assert IngressService().get_active_mode() == "local"


def test_preview_for_app_reads_sandbox_endpoints(monkeypatch):
    app = SimpleNamespace(id="app_123", slug="demo")
    sandbox = SimpleNamespace(endpoints={"8080": "http://localhost:44000", "9201": "http://localhost:44001"})

    class _Service:
        def find_active_sandbox(self, **_kwargs):
            return sandbox

    monkeypatch.setattr("app.sandbox.service.sandbox_service", _Service())
    monkeypatch.setattr(settings, "APP_RUNNER_MODE", "docker")
    url = IngressService().preview_url_for_app(app)
    assert url == "http://localhost:44000/"


def test_ensure_app_ingress_isolates_dev_and_prod_hosts(monkeypatch):
    from unittest.mock import MagicMock

    svc = IngressService()
    svc.set_mode_override("kubernetes")
    monkeypatch.setattr(settings, "APP_BASE_DOMAIN", "135.13.180.167.nip.io")
    monkeypatch.setattr(settings, "APP_DOMAIN_TEMPLATE", "{slug}.{base_domain}")
    monkeypatch.setattr(settings, "K8S_INGRESS_TLS_SECRET", "")
    monkeypatch.setattr(settings, "K8S_ENABLE_AUTO_TLS", True)

    captured = []
    mock_net = MagicMock()
    mock_net.replace_namespaced_ingress.side_effect = lambda name, namespace, body: captured.append((name, body))

    mock_k8s = MagicMock()
    mock_k8s.networking.return_value = mock_net
    monkeypatch.setattr("app.compute.services.k8s_client.get_k8s_client", lambda: mock_k8s)

    app = SimpleNamespace(id="app_aff69f10b78b40c2", slug="eam-test")

    assert svc.ensure_app_ingress(app, service_port=8080, is_dev=True) is True
    assert svc.ensure_app_ingress(app, service_port=80, is_dev=False) is True

    assert len(captured) == 2
    dev_name, dev_body = captured[0]
    prod_name, prod_body = captured[1]

    assert dev_name == "compassx-app-dev-app-aff69f10b78b40c2-ingress"
    dev_hosts = [r.host for r in dev_body.spec.rules if r.host]
    assert dev_hosts == ["eam-test-dev.135.13.180.167.nip.io"]
    assert dev_body.spec.tls[0].hosts == ["eam-test-dev.135.13.180.167.nip.io"]

    assert prod_name == "compassx-app-app-aff69f10b78b40c2-ingress"
    prod_hosts = [r.host for r in prod_body.spec.rules if r.host]
    assert prod_hosts == ["eam-test.135.13.180.167.nip.io"]
    assert prod_body.spec.tls[0].hosts == ["eam-test.135.13.180.167.nip.io"]


def test_sandbox_preview_uses_its_own_host(monkeypatch):
    monkeypatch.setattr(settings, "APP_BASE_DOMAIN", "135.13.180.167.nip.io")
    monkeypatch.setattr(settings, "K8S_USE_HTTPS", True)
    url = IngressService().sandbox_preview_url("sb-24a043e1df")
    assert url == "https://sb-24a043e1df.135.13.180.167.nip.io"


def test_sandbox_ingress_keeps_the_app_at_the_root(monkeypatch):
    from unittest.mock import MagicMock

    svc = IngressService()
    monkeypatch.setattr(settings, "APP_BASE_DOMAIN", "135.13.180.167.nip.io")
    monkeypatch.setattr(settings, "K8S_INGRESS_TLS_SECRET", "")
    monkeypatch.setattr(settings, "K8S_ENABLE_AUTO_TLS", True)
    monkeypatch.setattr(settings, "K8S_NAMESPACE", "compassx")

    captured = []
    mock_net = MagicMock()
    mock_net.replace_namespaced_ingress.side_effect = lambda name, namespace, body: captured.append((name, namespace, body))
    mock_k8s = MagicMock()
    mock_k8s.networking.return_value = mock_net
    monkeypatch.setattr("app.compute.services.k8s_client.get_k8s_client", lambda: mock_k8s)

    assert svc.ensure_sandbox_ingress("sb-24a043e1df", service_name="compassx-sb-sb-24a043e1df", service_port=8080) is True
    name, namespace, body = captured[0]
    assert name == "cx-pv-sb-24a043e1df"
    assert namespace == "compassx"
    rule = body.spec.rules[0]
    assert rule.host == "sb-24a043e1df.135.13.180.167.nip.io"
    path = rule.http.paths[0]
    assert path.path == "/"
    assert path.path_type == "Prefix"
    assert path.backend.service.name == "compassx-sb-sb-24a043e1df"
    assert path.backend.service.port.number == 8080
    assert "nginx.ingress.kubernetes.io/rewrite-target" not in body.metadata.annotations
    assert body.spec.tls[0].hosts == ["sb-24a043e1df.135.13.180.167.nip.io"]
