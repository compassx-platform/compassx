"""Read-only platform inspection for the Infra agent."""
import asyncio
from types import SimpleNamespace

from compassx.registry.profile import load_profile

from app.infra.reader import (
    EMPTY_SENTENCE,
    REFUSAL,
    Target,
    choose_target,
    platform_diagnose,
    platform_logs,
    platform_status,
    redact,
)
from app.agent_runtime.sandbox_tools import run_infra_tool
from sandbox_nova.config import NovaSettings
from sandbox_nova.tools.registry import build_default_registry


class GuardClient:
    @property
    def containers(self):
        raise AssertionError("docker was called")


class ListClient:
    def __init__(self, items, boom=None):
        self.items = items
        self.boom = boom

    @property
    def containers(self):
        return self

    def list(self, all=True, filters=None):
        if self.boom:
            raise self.boom
        return self.items


def _container(service, status="running", labels=None, health="", error="", exit_code=0, logs=b"ready\n", restarts=0):
    merged = {"com.docker.compose.service": service, "com.docker.compose.project": "compassx"}
    merged.update(labels or {})

    class Container:
        name = f"compassx-{service}-1"
        attrs = {
            "RestartCount": restarts,
            "State": {
                "Status": status,
                "Running": status == "running",
                "ExitCode": exit_code,
                "Error": error,
                "StartedAt": "2026-12-16T00:00:00Z",
                "Health": {"Status": health} if health else {},
            },
        }

        def logs(self, tail=200, timestamps=False):
            return logs

    Container.labels = merged
    return Container()


def _pod(name, component, phase="Running", ready=True, reason="", message="", labels=None, restart_count=0):
    extra = labels or {}
    waiting = SimpleNamespace(reason=reason, message=message) if reason else None
    state = SimpleNamespace(waiting=waiting, terminated=None)
    return SimpleNamespace(
        metadata=SimpleNamespace(
            name=name,
            labels={
                "app": "compassx",
                "app.kubernetes.io/component": component,
                **extra,
            },
        ),
        status=SimpleNamespace(
            phase=phase,
            start_time=None,
            container_statuses=[SimpleNamespace(ready=ready, restart_count=restart_count, state=state)],
            conditions=[],
        ),
    )


class Core:
    def __init__(self, pods, events=None, log="", boom=None):
        self.pods = pods
        self.events = events or []
        self.log = log
        self.boom = boom
        self.selector = ""
        self.namespace = ""

    def list_namespaced_pod(self, namespace, label_selector):
        self.namespace = namespace
        self.selector = label_selector
        if self.boom:
            raise self.boom
        return SimpleNamespace(items=self.pods)

    def list_namespaced_event(self, namespace, field_selector):
        return SimpleNamespace(items=[SimpleNamespace(message=item) for item in self.events])

    def read_namespaced_pod_log(self, name, namespace, tail_lines, previous, timestamps):
        return self.log


def test_app_mode_does_not_touch_docker_or_kubernetes():
    report = platform_status("app", load_profile("local-dev"), client=GuardClient())
    assert report["reason"] == EMPTY_SENTENCE
    assert report["count"] == 0


def test_local_dev_reports_host_processes_and_compose_containers():
    profile = load_profile("local-dev")
    target = choose_target("full", profile)
    assert isinstance(target, Target)
    assert "backend" in target.host_services
    assert "frontend" in target.host_services
    assert "postgres" in target.compose_services
    report = platform_status("full", profile, client=ListClient([
        _container("postgres"),
        _container("sandbox", labels={"compassx.sandbox": "true"}),
    ]))
    names = [row["name"] for row in report["services"]]
    assert "postgres" in names
    assert "backend" in names
    assert "sandbox" not in names
    assert "run on the host" in report["reason"]
    assert report["project"] == "compassx"


def test_seaweedfs_container_is_the_object_store_service():
    profile = load_profile("docker")
    report = platform_status("full", profile, client=ListClient([
        _container("seaweedfs"),
        _container("seaweedfs-init", status="exited"),
    ]))
    rows = {row["name"]: row for row in report["services"]}
    assert rows["minio"]["unit"] == "compassx-seaweedfs-1"
    assert "seaweedfs-init" not in rows
    logs = platform_logs("minio", mode_name="full", profile=profile, client=ListClient([_container("seaweedfs", logs=b"volume started\n")]))
    assert "volume started" in logs["text"]


def test_kubernetes_keeps_platform_pods_and_explains_image_pull():
    profile = load_profile("kubernetes-local")
    target = choose_target("full", profile)
    assert target.namespace == "compassx"
    core = Core([
        _pod("compassx-postgres-0", "postgresql"),
        _pod(
            "compassx-backend-a",
            "backend",
            phase="Pending",
            ready=False,
            reason="ImagePullBackOff",
            message="manifest unknown",
        ),
        _pod("sandbox-1", "backend", labels={"compassx.sandbox": "true"}),
        _pod("app-1", "frontend", labels={"compassx/app-id": "app-1"}),
    ], events=["Failed to pull image password=secret"])
    report = platform_status("full", profile, core=core)
    assert core.selector == "app=compassx"
    assert core.namespace == "compassx"
    names = [row["unit"] for row in report["services"]]
    assert "compassx-postgres-0" in names
    assert "sandbox-1" not in names
    assert "app-1" not in names
    diagnosis = platform_diagnose("backend", "full", profile, core=core)
    assert "waiting to pull its image" in diagnosis["reason"]
    assert "manifest unknown" in diagnosis["reason"]
    assert any("[redacted]" in event for event in diagnosis["events"])


def test_unknown_service_and_log_redaction():
    profile = load_profile("docker")
    client = ListClient([_container("backend", logs=b"password=hunter2\nlistening\n")])
    missed = platform_diagnose("warehouse", "full", profile, client=client)
    assert missed["reason"] == "warehouse is not part of this deployment."
    logs = platform_logs("backend", tail=10, mode_name="full", profile=profile, client=client)
    assert "password=[redacted]" in logs["text"]
    assert "hunter2" not in logs["text"]
    assert logs["reason"] == "Log for backend."
    assert "hunter2" not in redact("Authorization: Bearer hunter2")
    assert "[redacted]" in redact("token: abc")


def test_service_account_denial_is_a_fixed_sentence():
    class Denied(Exception):
        status = 403

    profile = load_profile("kubernetes-cloud")
    try:
        platform_status("full", profile, core=Core([], boom=Denied("no")))
    except Exception as exc:
        from app.infra.reader import InfraAccessError

        assert isinstance(exc, InfraAccessError)
        assert exc.sentence == "The backend service account cannot list pods in namespace compassx."
    else:
        raise AssertionError("expected an access error")


def test_non_admin_is_refused_before_inspection():
    session = SimpleNamespace(messages=[], workspace_id="ws", agent_type="infra", id="ars")
    result = asyncio.run(run_infra_tool(session, "infra_status", {}))
    assert result["reason"] == REFUSAL
    assert result["allowed"] is False


def test_infra_agent_only_receives_infra_tools():
    settings = NovaSettings(
        session_id="ars_test",
        workspace_root="/workspace",
        state_dir="/tmp",
        model="gpt-test",
        gateway_url="http://gateway",
        gateway_key="secret",
        platform_url="http://platform",
        workspace_id="ws",
        agent="infra",
    )
    names = [item["function"]["name"] for item in build_default_registry(settings).openai_tools()]
    assert names == ["infra_status", "infra_diagnose", "infra_logs"]
    nova = NovaSettings(
        session_id="ars_test",
        workspace_root="/workspace",
        state_dir="/tmp",
        model="gpt-test",
        gateway_url="http://gateway",
        gateway_key="secret",
        platform_url="http://platform",
        workspace_id="ws",
    )
    nova_names = [item["function"]["name"] for item in build_default_registry(nova).openai_tools()]
    assert "infra_status" not in nova_names
    assert "write_file" in nova_names
