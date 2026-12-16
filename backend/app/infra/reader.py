"""Facts about the platform's own Compose project or Kubernetes namespace.

The reader lists, describes, and tails logs. It has no create, delete, patch, scale, or exec method.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from compassx.models import ServiceMode
from compassx.registry.deployment_mode import load_deployment_mode
from compassx.registry.profile import DeploymentProfile, load_profile

EMPTY_SENTENCE = "This deployment has no Docker Compose project or Kubernetes namespace to inspect."
REFUSAL = "Only a workspace admin can inspect this deployment."

_KUBERNETES_PROFILES = frozenset({"kubernetes-local", "kubernetes-cloud"})
_COMPONENT_SERVICE = {
    "postgresql": "postgres",
    "airflow-scheduler": "airflow",
    "airflow-webserver": "airflow",
    "seaweedfs": "minio",
}
_COMPOSE_SERVICE = {
    "seaweedfs": "minio",
}


def _platform_compose_service(labels: dict[str, Any]) -> str:
    raw = str((labels or {}).get("com.docker.compose.service") or "")
    return _COMPOSE_SERVICE.get(raw, raw)
_SECRET_VALUE = re.compile(
    r"(?i)(password|secret|token|api[_-]key|authorization)(\s*[:=]\s*)([^\n]+)"
)


class InfraAccessError(Exception):
    """The backend could not read the deployment. The sentence is safe to show."""

    def __init__(self, sentence: str) -> None:
        super().__init__(sentence)
        self.sentence = sentence


@dataclass
class Target:
    kind: str
    project: str = ""
    namespace: str = ""
    compose_services: frozenset[str] = field(default_factory=frozenset)
    host_services: frozenset[str] = field(default_factory=frozenset)
    pod_services: frozenset[str] = field(default_factory=frozenset)

    def allows(self, service: str) -> bool:
        if self.kind == "none":
            return False
        if self.kind == "kubernetes":
            return service in self.pod_services
        return service in self.compose_services or service in self.host_services


@dataclass
class PlatformUnit:
    service: str
    name: str
    placement: str
    state: str
    ready: bool
    restarts: int = 0
    age: str = ""
    reason: str = ""
    message: str = ""
    exit_code: int | None = None
    health: str = ""
    events: tuple[str, ...] = ()
    logs: str = ""
    previous_logs: str = ""
    workload: bool = False


def inspection_allowed(role: str | None, account_admin: bool) -> bool:
    return bool(account_admin) or role == "workspace_admin"


def redact(text: str) -> str:
    return _SECRET_VALUE.sub(lambda match: f"{match.group(1)}{match.group(2)}[redacted]", text or "")


def clamp_tail(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 200
    return min(400, max(50, number))


def choose_target(mode_name: str, profile: DeploymentProfile) -> Target:
    if (mode_name or "").strip() == "app":
        return Target(kind="none")
    names = set(profile.services)
    if profile.name in _KUBERNETES_PROFILES:
        return Target(
            kind="kubernetes",
            namespace=profile.k8s_namespace or "compassx",
            pod_services=frozenset(names),
        )
    host = frozenset(
        name for name, entry in profile.services.items() if entry.mode == ServiceMode.LOCAL
    )
    return Target(
        kind="compose",
        project=profile.compose_project or "compassx",
        compose_services=frozenset(names - set(host)),
        host_services=host,
    )


def status_report(target: Target, units: list[PlatformUnit]) -> dict[str, Any]:
    if target.kind == "none":
        return {"driver": "none", "count": 0, "running": 0, "services": [], "reason": EMPTY_SENTENCE}
    rows = _service_rows(target, units)
    running = sum(1 for row in rows if row["ready"] and row["placement"] != "host")
    counted = [row for row in rows if row["placement"] != "host"]
    return {
        "driver": "kubernetes" if target.kind == "kubernetes" else "docker",
        "project": target.project,
        "namespace": target.namespace,
        "count": len(counted),
        "running": running,
        "services": rows,
        "reason": _status_reason(target, rows),
    }


def diagnose_report(target: Target, units: list[PlatformUnit], service: str | None = None) -> dict[str, Any]:
    if target.kind == "none":
        return {"reason": EMPTY_SENTENCE, "services": [], "events": []}
    name = (service or "").strip()
    if name and not target.allows(name):
        return {"reason": f"{name} is not part of this deployment.", "services": [], "events": []}
    rows = _service_rows(target, units)
    if name:
        rows = [row for row in rows if row["name"] == name]
    problems = [row for row in rows if not row["ready"]]
    focus = problems or rows
    events: list[str] = []
    for row in focus:
        events.extend(row.get("events") or [])
    if name and name in target.host_services and not any(row["placement"] != "host" for row in rows):
        reason = f"{name} runs on the host."
    elif not problems and rows:
        reason = "Every platform service is running."
    else:
        reason = " ".join(row["detail"] for row in focus if row.get("detail"))
    return {"reason": reason, "services": focus, "events": events[:20]}


def logs_report(
    target: Target,
    service: str,
    text: str,
    *,
    tail: Any = 200,
    previous: bool = False,
    found: bool = True,
    host: bool = False,
    previous_missing: bool = False,
) -> dict[str, Any]:
    if target.kind == "none":
        return {"reason": EMPTY_SENTENCE, "service": service, "text": ""}
    if not target.allows(service):
        return {"reason": f"{service} is not part of this deployment.", "service": service, "text": ""}
    if host:
        return {
            "reason": f"{service} runs on the host, so there is no container log to read.",
            "service": service,
            "text": "",
        }
    if not found:
        where = (
            f"namespace {target.namespace}"
            if target.kind == "kubernetes"
            else f"Compose project {target.project}"
        )
        noun = "pod" if target.kind == "kubernetes" else "container"
        return {"reason": f"{service} has no {noun} in {where}.", "service": service, "text": ""}
    if previous and previous_missing:
        return {"reason": f"There is no previous log for {service}.", "service": service, "text": ""}
    lines = redact(text or "").splitlines()
    kept = "\n".join(lines[-clamp_tail(tail):])
    return {"reason": f"Log for {service}.", "service": service, "text": kept}


def platform_status(mode_name: str | None = None, profile: DeploymentProfile | None = None, client: Any = None, core: Any = None) -> dict[str, Any]:
    target, profile = _resolve(mode_name, profile)
    return status_report(target, _collect(target, client=client, core=core))


def platform_diagnose(
    service: str | None = None,
    mode_name: str | None = None,
    profile: DeploymentProfile | None = None,
    client: Any = None,
    core: Any = None,
) -> dict[str, Any]:
    target, profile = _resolve(mode_name, profile)
    units = _collect(target, client=client, core=core, with_events=True)
    return diagnose_report(target, units, service)


def platform_logs(
    service: str,
    *,
    tail: Any = 200,
    previous: bool = False,
    mode_name: str | None = None,
    profile: DeploymentProfile | None = None,
    client: Any = None,
    core: Any = None,
) -> dict[str, Any]:
    target, _profile = _resolve(mode_name, profile)
    name = (service or "").strip()
    if target.kind == "none" or not target.allows(name):
        return logs_report(target, name, "", found=False)
    if name in target.host_services:
        return logs_report(target, name, "", host=True)
    limit = clamp_tail(tail)
    if target.kind == "kubernetes":
        units = units_from_pods(target, _list_pods(target, core))
        match = next((unit for unit in units if unit.service == name and not unit.workload), None)
        if match is None:
            return logs_report(target, name, "", found=False)
        try:
            text = _pod_log(_core(core), target.namespace, match.name, limit, previous)
        except InfraAccessError:
            raise
        return logs_report(
            target,
            name,
            text,
            tail=limit,
            previous=previous,
            previous_missing=previous and not text,
        )
    containers = [
        item
        for item in _list_containers(target, client)
        if _platform_compose_service(getattr(item, "labels", None) or {}) == name
        and not _docker_workload(getattr(item, "labels", None) or {})
    ]
    if not containers:
        return logs_report(target, name, "", found=False)
    container = containers[0]
    state = ((getattr(container, "attrs", None) or {}).get("State") or {})
    restarts = int((getattr(container, "attrs", None) or {}).get("RestartCount") or 0)
    running = bool(state.get("Running"))
    if previous and running and restarts == 0:
        return logs_report(target, name, "", previous=True, previous_missing=True)
    text = _container_log(container, limit)
    return logs_report(target, name, text, tail=limit, previous=previous)


def units_from_containers(target: Target, containers: list[Any]) -> list[PlatformUnit]:
    units: list[PlatformUnit] = []
    for container in containers:
        labels = getattr(container, "labels", None) or {}
        service = _platform_compose_service(labels)
        if not service:
            continue
        attrs = getattr(container, "attrs", None) or {}
        state = attrs.get("State") or {}
        health = ((state.get("Health") or {}).get("Status") or "")
        status = str(state.get("Status") or ("running" if state.get("Running") else "exited"))
        ready = status == "running" and health != "unhealthy"
        message = str(state.get("Error") or "")
        if health == "unhealthy" and not message:
            message = "health check failed"
        units.append(PlatformUnit(
            service=service,
            name=str(getattr(container, "name", "") or service),
            placement="container",
            state=status,
            ready=ready,
            restarts=int(attrs.get("RestartCount") or 0),
            age=_age(state.get("StartedAt")),
            reason=health,
            message=message,
            exit_code=state.get("ExitCode") if state.get("ExitCode") is not None else None,
            health=health,
            workload=_docker_workload(labels) or service not in target.compose_services,
        ))
    return units


def units_from_pods(target: Target, pods: list[Any]) -> list[PlatformUnit]:
    units: list[PlatformUnit] = []
    for pod in pods:
        meta = getattr(pod, "metadata", None)
        status = getattr(pod, "status", None)
        labels = dict(getattr(meta, "labels", None) or {})
        component = str(labels.get("app.kubernetes.io/component") or "")
        service = _COMPONENT_SERVICE.get(component, component)
        phase = str(getattr(status, "phase", "") or "")
        statuses = list(getattr(status, "container_statuses", None) or [])
        reason, message = _waiting(status, statuses)
        ready = bool(statuses) and all(bool(getattr(item, "ready", False)) for item in statuses) and phase == "Running"
        restarts = sum(int(getattr(item, "restart_count", 0) or 0) for item in statuses)
        units.append(PlatformUnit(
            service=service,
            name=str(getattr(meta, "name", "") or service),
            placement="pod",
            state=phase.lower() if phase else "unknown",
            ready=ready,
            restarts=restarts,
            age=_age(getattr(status, "start_time", None)),
            reason=reason,
            message=message,
            workload=_pod_workload(labels) or service not in target.pod_services,
        ))
    return units


def _resolve(mode_name: str | None, profile: DeploymentProfile | None) -> tuple[Target, DeploymentProfile]:
    resolved = profile or load_profile()
    name = mode_name if mode_name is not None else load_deployment_mode().name
    return choose_target(name, resolved), resolved


def _collect(target: Target, client: Any = None, core: Any = None, with_events: bool = False) -> list[PlatformUnit]:
    if target.kind == "none":
        return []
    if target.kind == "kubernetes":
        units = units_from_pods(target, _list_pods(target, core))
        if with_events:
            _attach_events(_core(core), target.namespace, units)
        return units
    return units_from_containers(target, _list_containers(target, client))


def _list_containers(target: Target, client: Any = None) -> list[Any]:
    docker_client = client or _docker_client()
    try:
        return list(docker_client.containers.list(
            all=True,
            filters={"label": f"com.docker.compose.project={target.project}"},
        ))
    except InfraAccessError:
        raise
    except Exception as exc:
        raise InfraAccessError("The backend cannot reach the Docker daemon.") from exc


def _docker_client() -> Any:
    try:
        import docker
    except Exception as exc:
        raise InfraAccessError("The backend cannot reach the Docker daemon.") from exc
    try:
        return docker.from_env()
    except Exception as exc:
        raise InfraAccessError("The backend cannot reach the Docker daemon.") from exc


def _list_pods(target: Target, core: Any = None) -> list[Any]:
    api = _core(core)
    try:
        listed = api.list_namespaced_pod(namespace=target.namespace, label_selector="app=compassx")
    except Exception as exc:
        raise _k8s_error(exc, f"list pods in namespace {target.namespace}") from exc
    return list(getattr(listed, "items", None) or [])


def _core(core: Any = None) -> Any:
    if core is not None:
        return core
    try:
        from app.compute.services.k8s_client import get_k8s_client

        return get_k8s_client().core()
    except Exception as exc:
        raise InfraAccessError("The backend cannot reach Kubernetes.") from exc


def _attach_events(core: Any, namespace: str, units: list[PlatformUnit]) -> None:
    for index, unit in enumerate(units):
        if unit.workload or unit.ready:
            continue
        try:
            listed = core.list_namespaced_event(
                namespace=namespace,
                field_selector=f"involvedObject.name={unit.name}",
            )
        except Exception as exc:
            raise _k8s_error(exc, f"list events in namespace {namespace}") from exc
        messages = []
        for event in list(getattr(listed, "items", None) or [])[-20:]:
            text = str(getattr(event, "message", "") or "").strip()
            if text:
                messages.append(redact(text))
        units[index] = PlatformUnit(**{**unit.__dict__, "events": tuple(messages)})


def _pod_log(core: Any, namespace: str, pod_name: str, tail: int, previous: bool) -> str:
    try:
        text = core.read_namespaced_pod_log(
            name=pod_name,
            namespace=namespace,
            tail_lines=tail,
            previous=previous,
            timestamps=True,
        )
    except Exception as exc:
        if previous and "previous terminated container" in str(exc).lower():
            return ""
        raise _k8s_error(exc, f"read pod logs in namespace {namespace}") from exc
    return str(text or "")


def _container_log(container: Any, tail: int) -> str:
    try:
        data = container.logs(tail=tail, timestamps=True)
    except Exception as exc:
        raise InfraAccessError("The backend cannot reach the Docker daemon.") from exc
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return str(data or "")


def _k8s_error(exc: Exception, action: str) -> InfraAccessError:
    if _forbidden(exc):
        return InfraAccessError(f"The backend service account cannot {action}.")
    return InfraAccessError(f"The backend could not {action}.")


def _forbidden(exc: Exception) -> bool:
    status = getattr(exc, "status", None)
    if status in (401, 403):
        return True
    text = str(exc).lower()
    return "forbidden" in text or "unauthorized" in text


def _docker_workload(labels: dict[str, Any]) -> bool:
    return str(labels.get("compassx.sandbox") or "").lower() == "true"


def _pod_workload(labels: dict[str, Any]) -> bool:
    if str(labels.get("compassx.sandbox") or labels.get("compassx/sandbox") or "").lower() == "true":
        return True
    return bool(labels.get("compassx/app-id") or labels.get("compassx.app-id"))


def _waiting(status: Any, statuses: list[Any]) -> tuple[str, str]:
    for item in statuses:
        state = getattr(item, "state", None)
        waiting = getattr(state, "waiting", None) if state is not None else None
        if waiting is not None and getattr(waiting, "reason", None):
            return str(waiting.reason), str(getattr(waiting, "message", "") or "")
        terminated = getattr(state, "terminated", None) if state is not None else None
        if terminated is not None and getattr(terminated, "reason", None):
            return str(terminated.reason), str(getattr(terminated, "message", "") or "")
    for condition in list(getattr(status, "conditions", None) or []):
        if getattr(condition, "type", "") == "PodScheduled" and str(getattr(condition, "status", "")) != "True":
            return str(getattr(condition, "reason", "") or "Unschedulable"), str(getattr(condition, "message", "") or "")
    return "", ""


def _service_rows(target: Target, units: list[PlatformUnit]) -> list[dict[str, Any]]:
    visible = [unit for unit in units if not unit.workload and target.allows(unit.service)]
    rows = [_row(target, unit) for unit in visible]
    seen = {row["name"] for row in rows}
    if target.kind == "kubernetes":
        expected = target.pod_services
        placement = "pod"
    else:
        expected = target.compose_services
        placement = "container"
    for service in sorted(expected - seen):
        absent = PlatformUnit(service=service, name=service, placement=placement, state="absent", ready=False)
        rows.append(_row(target, absent))
    for service in sorted(target.host_services):
        if service in seen:
            continue
        host = PlatformUnit(service=service, name=service, placement="host", state="host", ready=True)
        rows.append(_row(target, host))
    rows.sort(key=lambda row: (row["name"], row["unit"]))
    return rows


def _row(target: Target, unit: PlatformUnit) -> dict[str, Any]:
    detail = explain(unit, target)
    return {
        "name": unit.service,
        "unit": unit.name,
        "placement": unit.placement,
        "state": unit.state,
        "ready": unit.ready,
        "restarts": unit.restarts,
        "age": unit.age,
        "reason": unit.reason,
        "message": unit.message,
        "exit_code": unit.exit_code,
        "health": unit.health,
        "events": list(unit.events),
        "detail": detail,
    }


def explain(unit: PlatformUnit, target: Target) -> str:
    if unit.placement == "host":
        return f"{unit.service} runs on the host."
    if unit.state == "absent":
        if target.kind == "kubernetes":
            return f"{unit.service} has no pod in namespace {target.namespace}."
        return f"{unit.service} has no container in Compose project {target.project}."
    reason = unit.reason or ""
    message = unit.message or ""
    combined = f"{reason} {message}".lower()
    if "imagepull" in combined or "errimagepull" in combined:
        return f"{unit.service} is waiting to pull its image. {message}".strip()
    if reason == "CrashLoopBackOff":
        return f"{unit.service} is crash looping. {message}".strip()
    if unit.state == "pending" or "unschedul" in combined:
        if "unschedul" in combined:
            return f"{unit.service} is pending because it cannot be scheduled. {message}".strip()
        return f"{unit.service} is pending. {reason} {message}".strip()
    if unit.health == "unhealthy":
        return f"{unit.service} is unhealthy. {message}".strip()
    if unit.state in {"exited", "dead"}:
        code = unit.exit_code if unit.exit_code is not None else "unknown"
        return f"{unit.service} exited with code {code}. {message}".strip()
    if unit.ready:
        return f"{unit.service} is running."
    return f"{unit.service} is not ready. {reason} {message}".strip()


def _status_reason(target: Target, rows: list[dict[str, Any]]) -> str:
    counted = [row for row in rows if row["placement"] != "host"]
    running = sum(1 for row in counted if row["ready"])
    if target.kind == "kubernetes":
        sentence = f"{running} of {len(counted)} platform pods are running in namespace {target.namespace}."
    else:
        sentence = f"{running} of {len(counted)} platform containers are running in Compose project {target.project}."
    hosts = [row["name"] for row in rows if row["placement"] == "host"]
    if hosts:
        sentence += " " + ", ".join(hosts) + " run on the host."
    return sentence


def _age(value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        moment = value
    else:
        text = str(value).strip()
        if not text or text.startswith("0001"):
            return ""
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    seconds = max(0, int((datetime.now(timezone.utc) - moment).total_seconds()))
    if seconds < 90:
        return f"{seconds}s"
    minutes = seconds // 60
    if minutes < 90:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 48:
        return f"{hours}h"
    return f"{hours // 24}d"
