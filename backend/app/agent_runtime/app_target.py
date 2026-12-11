"""Bind an Agent Runtime session to a configured app.

An app plus a sandbox clones that app and is a build.
The app's running container is a troubleshoot. The agent still sits in its
own sandbox, and CompassX is the only thing that enters the live container.
"""
from __future__ import annotations

import base64
import logging
import re
import shlex
import subprocess
from typing import Any
from urllib.parse import urlsplit, urlunsplit

logger = logging.getLogger(__name__)

_SECRET_KEY = re.compile(r"(secret|token|password|passwd|pat|credential|api[_-]?key|private)", re.I)


def same_repository(left: str, right: str) -> bool:
    """True when two git URLs name the same repository, ignoring credentials and .git."""
    return _normal_repo(left) == _normal_repo(right) and bool(_normal_repo(left))


def _normal_repo(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    if "://" in raw:
        parts = urlsplit(raw)
        netloc = parts.netloc
        if "@" in netloc:
            netloc = netloc.split("@", 1)[1]
        raw = urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    raw = raw.rstrip("/")
    if raw.endswith(".git"):
        raw = raw[:-4]
    return raw.lower()


def load_workspace_app(app_id: str, workspace_id: str | None):
    from app.database import SystemSessionLocal
    from app.models.app import App

    if SystemSessionLocal is None:
        raise ValueError("The system database is unavailable.")
    with SystemSessionLocal() as db:
        app = db.query(App).filter(App.id == app_id).first()
        if not app:
            raise ValueError(f"App '{app_id}' was not found.")
        if workspace_id and app.workspace_id != workspace_id:
            raise ValueError("That app belongs to another workspace.")
        db.expunge(app)
        return app


def list_app_targets(workspace_id: str) -> list[dict[str, Any]]:
    from app.database import SystemSessionLocal
    from app.models.app import App
    from app.services.app_runner import app_runner_service

    if not workspace_id or SystemSessionLocal is None:
        return []
    with SystemSessionLocal() as db:
        apps = db.query(App).filter(App.workspace_id == workspace_id).order_by(App.name.asc()).all()
        rows = []
        for app in apps:
            try:
                status = app_runner_service.get_runtime_status(app, db=db)
            except Exception as exc:
                logger.debug("Runtime status for %s failed: %s", app.id, exc)
                status = {"status": "unknown"}
            rows.append({
                "id": app.id,
                "name": app.name,
                "git_ref": app.git_ref or app.git_branch or "main",
                "status": status.get("status") or "unknown",
                "running": status.get("status") == "active",
            })
        return rows


def require_running(app) -> dict[str, Any]:
    from app.services.app_runner import app_runner_service

    status = app_runner_service.get_runtime_status(app)
    if status.get("status") != "active":
        raise ValueError(f"{app.name} is not running. Pick a sandbox to work on the repository.")
    return status


def preview_url_for(instance) -> str | None:
    """Browser URL for the app on port 8080.

    Docker publishes that port on localhost. Kubernetes keeps a cluster address
    for in-cluster calls and serves the browser from the sandbox's own host.
    """
    runtime = str(getattr(instance, "runtime_mode", "") or "")
    endpoints = getattr(instance, "endpoints", None) or {}
    ports = getattr(instance, "ports", None) or []
    has_preview = (
        (isinstance(endpoints, dict) and ("8080" in endpoints or 8080 in endpoints))
        or 8080 in ports
    )
    if runtime == "kubernetes" and has_preview and getattr(instance, "id", None):
        from app.services.ingress_service import ingress_service
        return ingress_service.sandbox_preview_url(instance.id)
    if not isinstance(endpoints, dict):
        return None
    preferred = endpoints.get("8080") or endpoints.get(8080)
    if isinstance(preferred, str) and preferred.startswith("http"):
        return preferred
    for value in endpoints.values():
        if isinstance(value, str) and value.startswith("http"):
            return value
    return None


def preview_hmr_hint(preview: str) -> str:
    """Tell the coding agent how to make a file save reach the browser preview."""
    try:
        from urllib.parse import urlparse
        parsed = urlparse(str(preview or ""))
    except Exception:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    protocol = "wss" if parsed.scheme == "https" else "ws"
    if parsed.scheme == "https":
        return (
            f" If it uses Vite, start it with VITE_HMR_CLIENT_PORT={port}"
            f" and VITE_HMR_PROTOCOL={protocol}, and allow the preview host"
            " so a saved file updates that preview immediately."
        )
    # Port 80 is omitted from the page URL, so the dev server must be told explicitly.
    if port == 8080:
        return ""
    return (
        f" If it uses Vite, start it with VITE_HMR_CLIENT_PORT={port}"
        " so a saved file updates that preview immediately."
    )


def prepare_build_workspace(service, sandbox_id: str, app) -> str:
    """Clone the app into the sandbox, or keep a matching checkout. Returns a short note."""
    token = _git_token(app)
    ref = (app.git_ref or app.git_branch or "main").strip() or "main"
    url = (app.git_repo_url or "").strip()
    if not url:
        raise ValueError(f"{app.name} has no git repository.")
    result = service._exec(
        sandbox_id,
        _python_command(_CLONE_SCRIPT),
        timeout=180,
        env={
            "CX_GIT_URL": url,
            "CX_GIT_REF": ref,
            "CX_GIT_TOKEN": token or "",
            "GIT_TERMINAL_PROMPT": "0",
        },
    )
    stdout = (result.stdout or "").strip()
    line = stdout.splitlines()[-1] if stdout else ""
    try:
        import json
        payload = json.loads(line) if line.startswith("{") else {}
    except Exception:
        payload = {}
    if not result.success or payload.get("action") == "conflict":
        detail = payload.get("message") or _redact(result.stderr or result.stdout or "The repository could not be prepared.", token)
        raise ValueError(detail)
    action = payload.get("action") or "cloned"
    if action == "kept":
        return f"Kept the existing changes for {app.name} in this sandbox."
    if action == "updated":
        return f"Updated {app.name} to {ref} in this sandbox."
    return f"Cloned {app.name} ({ref}) into this sandbox. Run it on port 8080 to see it in the browser."


def session_app_view(session) -> dict[str, Any]:
    app = load_workspace_app(session.app_id, session.workspace_id)
    from app.services.app_runner import app_runner_service

    status = {}
    logs: list[str] = []
    try:
        status = app_runner_service.get_runtime_status(app)
    except Exception as exc:
        status = {"status": "unknown", "message": str(exc)}
    if session.intent == "operate":
        try:
            logs = app_runner_service.get_live_logs(app, tail=80) or []
        except Exception as exc:
            logs = [f"Logs are unavailable: {exc}"]
    return {
        "app_id": app.id,
        "name": app.name,
        "intent": session.intent,
        "git_ref": app.git_ref or app.git_branch or "main",
        "git_repo_url": app.git_repo_url,
        "preview_url": session.preview_url,
        "status": status.get("status") or "unknown",
        "phase": status.get("phase") or "",
        "message": status.get("message") or "",
        "url": status.get("url") or "",
        "logs": logs[-80:],
        "env": _env_view(app) if session.intent == "operate" else [],
    }


def exec_in_app(session, command: str) -> dict[str, Any]:
    _require_operate(session)
    app = load_workspace_app(session.app_id, session.workspace_id)
    text = (command or "").strip()
    if not text:
        raise ValueError("Enter a command.")
    if len(text) > 2000:
        raise ValueError("Command is too long.")
    status = require_running(app)
    mode = status.get("mode")
    if mode == "docker":
        name = status.get("container_name") or f"compassx-app-{app.id}"
        try:
            res = subprocess.run(
                ["docker", "exec", name, "sh", "-c", text],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"exit_code": 124, "output": "The command timed out after 30 seconds."}
        output = ((res.stdout or "") + (res.stderr or ""))[-8000:]
        return {"exit_code": res.returncode, "output": output}
    if mode == "kubernetes":
        return _exec_kubernetes(app, status, text)
    raise ValueError("This app is not running in a container this session can enter.")


def restart_app(session) -> dict[str, Any]:
    _require_operate(session)
    app = load_workspace_app(session.app_id, session.workspace_id)
    from app.services.app_runner import app_runner_service

    app_runner_service.stop_app(app)
    started = app_runner_service.start_app(app)
    return {
        "app_id": app.id,
        "status": (started or {}).get("status") or "starting",
        "message": f"Restart requested for {app.name}.",
    }


def first_prompt_context(session) -> str:
    try:
        view = session_app_view(session)
    except Exception:
        return ""
    name = view.get("name") or "the app"
    if session.intent == "build":
        preview = view.get("preview_url") or "the sandbox port 8080"
        published = preview_hmr_hint(str(view.get("preview_url") or ""))
        return (
            f"This session builds {name}. The repository is already in /workspace"
            f" on ref {view.get('git_ref') or 'main'}. Install what it needs and run it"
            f" so it listens on 0.0.0.0 port 8080. The preview at {preview} reaches the sandbox"
            " through the cluster, so a server bound only to localhost stays invisible."
            f"{published}"
            " Commit and push when asked. Leave the deployed container alone."
        )
    logs = "\n".join(view.get("logs") or [])[-1500:]
    return (
        f"This session troubleshoots the running container of {name}."
        " This sandbox is only your seat. The live container is separate."
        f" Status: {view.get('status') or 'unknown'}."
        + (f"\nRecent logs:\n{logs}" if logs else "")
        + "\nA code change belongs in a new sandbox for this app, not inside the running container."
    )


def _require_operate(session) -> None:
    if getattr(session, "intent", None) != "operate" or not getattr(session, "app_id", None):
        raise ValueError("This session is not attached to a running app container.")


def git_push_env(app) -> dict[str, str]:
    """Environment the sandbox git credential helper reads.

    The helper is installed in the sandbox image and uses ``GIT_TOKEN``.
    The remote URL stays free of the token, so ``git remote -v`` cannot print it.
    """
    try:
        token = (_git_token(app) or "").strip()
    except ValueError:
        return {}
    if not token:
        return {}
    url = str(getattr(app, "git_repo_url", None) or "")
    username = "x-access-token" if "github.com" in url else "oauth2"
    return {"GIT_TOKEN": token, "GIT_USERNAME": username}


def _git_token(app) -> str:
    from app.catalog.secrets.errors import AppSecretUnavailable, SecretExpired
    from app.catalog.secrets.git_token import git_token_for_app

    try:
        return git_token_for_app(app) or ""
    except (AppSecretUnavailable, SecretExpired) as exc:
        raise ValueError(str(exc)) from None


def _redact(text: str, token: str) -> str:
    cleaned = text or ""
    if token:
        cleaned = cleaned.replace(token, "***")
    return cleaned[-2000:]


def _env_view(app) -> list[dict[str, str]]:
    config = app.config or {}
    raw = config.get("env_vars") or config.get("env") or {}
    if not isinstance(raw, dict):
        return []
    rows = []
    for key, value in raw.items():
        name = str(key)
        shown = "set" if _SECRET_KEY.search(name) else str(value)
        rows.append({"name": name, "value": shown})
    return rows


def _exec_kubernetes(app, status: dict[str, Any], command: str) -> dict[str, Any]:
    from kubernetes import stream

    from app.services.drivers.factory import driver_factory

    pod_name = status.get("pod_name")
    if not pod_name:
        raise ValueError(f"No running pod was found for {app.name}.")
    driver = driver_factory.get_app_driver("kubernetes")
    k8s = driver._get_k8s_client()
    if not k8s:
        raise ValueError("Kubernetes is not available from this CompassX process.")
    from app.config import settings

    marker = "__CX_APP_EXIT__"
    wrapped = f"{command}\nprintf '{marker}%s\\n' $?"
    try:
        resp = stream.stream(
            k8s.core().connect_get_namespaced_pod_exec,
            pod_name,
            settings.K8S_NAMESPACE,
            container="app",
            command=["/bin/sh", "-c", wrapped],
            stderr=True,
            stdin=False,
            stdout=True,
            tty=False,
        )
    except Exception as exc:
        raise ValueError(f"Could not run the command in {app.name}: {exc}") from exc
    text = resp or ""
    exit_code = 0
    if marker in text:
        body, _, tail = text.rpartition(marker)
        text = body
        try:
            exit_code = int(tail.strip().splitlines()[0])
        except Exception:
            exit_code = 1
    return {"exit_code": exit_code, "output": text[-8000:]}


def _python_command(script: str) -> str:
    encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
    runner = "import base64,sys; exec(base64.b64decode(sys.argv[1]).decode())"
    return f"python3 -c {shlex.quote(runner)} {shlex.quote(encoded)}"


_CLONE_SCRIPT = r"""
import json, os, shutil, subprocess, base64

root = os.environ.get("CX_GIT_ROOT") or "/workspace"
url = os.environ.get("CX_GIT_URL") or ""
ref = os.environ.get("CX_GIT_REF") or "main"
token = os.environ.get("CX_GIT_TOKEN") or ""

def emit(payload, code=0):
    print(json.dumps(payload))
    raise SystemExit(code)

def norm(value):
    value = (value or "").strip().rstrip("/")
    if "://" in value:
        scheme, rest = value.split("://", 1)
        if "@" in rest:
            rest = rest.split("@", 1)[1]
        value = scheme + "://" + rest.split("?", 1)[0]
    if value.endswith(".git"):
        value = value[:-4]
    return value.lower()

def run(args, cwd=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)

os.makedirs(root, exist_ok=True)
git_dir = os.path.join(root, ".git")
origin = ""
if os.path.isdir(git_dir):
    found = run(["git", "remote", "get-url", "origin"], cwd=root)
    origin = (found.stdout or "").strip()
    dirty = bool((run(["git", "status", "--porcelain"], cwd=root).stdout or "").strip())
    has_commits = run(["git", "rev-parse", "--verify", "HEAD"], cwd=root).returncode == 0
    same = bool(norm(origin)) and norm(origin) == norm(url)
    if same and dirty:
        emit({"action": "kept"})
    if same:
        header = []
        if token:
            user = "x-access-token" if "github.com" in url else "oauth2"
            basic = base64.b64encode(f"{user}:{token}".encode()).decode()
            header = ["-c", f"http.extraHeader=AUTHORIZATION: Basic {basic}"]
        fetched = run(["git", *header, "fetch", "origin", ref], cwd=root)
        if fetched.returncode != 0:
            detail = (fetched.stderr or fetched.stdout or "The repository could not be updated.").strip()
            emit({"action": "conflict", "message": detail.splitlines()[-1][:400]}, 1)
        checked = run(["git", "checkout", ref], cwd=root)
        if checked.returncode != 0:
            detail = (checked.stderr or checked.stdout or "The branch could not be checked out.").strip()
            emit({"action": "conflict", "message": detail.splitlines()[-1][:400]}, 1)
        run(["git", "remote", "set-url", "origin", url], cwd=root)
        emit({"action": "updated"})
    # The branch menu creates an empty repository before a build starts.
    # That is not a checkout, so replace it. A real different repository stays.
    if dirty or has_commits:
        emit({
            "action": "conflict",
            "message": "This sandbox has uncommitted changes for a different repository. Pick a new sandbox."
            if dirty else "This sandbox already has a different repository. Pick a new sandbox.",
        }, 2)
    shutil.rmtree(git_dir, ignore_errors=True)

names = [name for name in os.listdir(root) if name not in (".", "..")]
if names:
    emit({"action": "conflict", "message": "This sandbox workspace is not empty. Pick a new sandbox."}, 2)

auth = url
if token and "://" in url and "@" not in url.split("://", 1)[1]:
    scheme, rest = url.split("://", 1)
    user = "x-access-token" if "github.com" in url else "oauth2"
    auth = f"{scheme}://{user}:{token}@{rest}"
cloned = run(["git", "-c", "credential.helper=", "clone", "--branch", ref, "--single-branch", auth, root])
if cloned.returncode != 0:
    shutil.rmtree(os.path.join(root, ".git"), ignore_errors=True)
    cloned = run(["git", "-c", "credential.helper=", "clone", auth, root])
    if cloned.returncode != 0:
        emit({"action": "conflict", "message": "The repository could not be cloned."}, 1)
    run(["git", "checkout", ref], cwd=root)
run(["git", "remote", "set-url", "origin", url], cwd=root)
emit({"action": "cloned"})
"""
