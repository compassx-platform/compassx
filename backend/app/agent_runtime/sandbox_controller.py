"""Host-side controller for the in-sandbox Nova CLI.

This class only prepares, delivers, and syncs the sandbox Nova process.
The LLM loop and local tools stay in the sandbox image.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import tarfile
from pathlib import Path
from typing import Callable, Protocol

from app.sandbox.agent_cli import detached_start_command
from app.sandbox.models import ExecResult

logger = logging.getLogger(__name__)

ExecFn = Callable[..., ExecResult]
PACKAGE_ROOT = Path(__file__).resolve().parents[2] / "sandbox_nova"


class RuntimeSession(Protocol):
    id: str
    sandbox_id: str
    workspace_id: str | None
    llm_model: str | None


class NovaSandboxController:
    """Start Nova in the bound sandbox and exchange turns via inbox + transcript."""

    def prepare(self, session: RuntimeSession, exec_fn: ExecFn, llm_model: str | None = None) -> None:
        refreshed = self._ensure_package(session.sandbox_id, exec_fn)
        env = self._runtime_env(session, llm_model)
        self._write_env_file(session.sandbox_id, exec_fn, env)
        if refreshed or self._nova_missing_git_token(session, exec_fn, bool(env.get("GIT_TOKEN"))):
            name = f"cx_{session.id.replace('-', '_')}"
            exec_fn(session.sandbox_id, f"tmux kill-session -t {name} 2>/dev/null || true", timeout=10)
        exec_fn(session.sandbox_id, f"rm -f /var/lib/compassx/nova/{session.id}/stop", timeout=10)
        self._ensure_nova_process(session, exec_fn)
        exec_fn(session.sandbox_id, f"mkdir -p /var/lib/compassx/nova/{session.id}/inbox", timeout=10)

    def _ensure_nova_process(self, session: RuntimeSession, exec_fn: ExecFn) -> None:
        # The tmux launcher command mentions "nova serve" even when it fell through to a shell.
        # Match the server process itself, not that launcher text.
        probe = exec_fn(
            session.sandbox_id,
            "ps -eo args 2>/dev/null | grep -F "
            + session.id
            + " | grep -E '(^|/)(nova|python3?) .*serve' | grep -v 'tmux ' | grep -v grep || true",
            timeout=10,
        )
        if session.id in (probe.stdout or "") and "serve" in (probe.stdout or ""):
            return
        name = f"cx_{session.id.replace('-', '_')}"
        exec_fn(session.sandbox_id, f"tmux kill-session -t {name} 2>/dev/null || true", timeout=10)
        agent = (getattr(session, "agent_type", None) or "nova").lower().strip()
        if agent not in ("nova", "infra"):
            agent = "nova"
        result = exec_fn(session.sandbox_id, detached_start_command(agent, session.id, "/workspace"), timeout=30)
        if not result.success:
            detail = (result.stderr or result.stdout or "Failed to start Nova in the sandbox.").strip()
            raise RuntimeError(detail[:500])

    def deliver(self, session: RuntimeSession, prompt: str, exec_fn: ExecFn, llm_model: str | None = None, mode: str | None = None) -> None:
        self.prepare(session, exec_fn, llm_model)
        payload = json.dumps({
            "prompt": prompt,
            "model": (llm_model or session.llm_model or "").strip(),
            "mode": (mode or "agent").strip().lower() or "agent",
        })
        encoded = base64.b64encode(payload.encode("utf-8")).decode("ascii")
        command = (
            f"mkdir -p /var/lib/compassx/nova/{session.id}/inbox && "
            f"python3 -c \"import base64,time,pathlib; "
            f"d=pathlib.Path('/var/lib/compassx/nova/{session.id}/inbox'); d.mkdir(parents=True, exist_ok=True); "
            f"(d / (str(int(time.time()*1000)) + '.json')).write_bytes(base64.b64decode('{encoded}'))\""
        )
        result = exec_fn(session.sandbox_id, command, timeout=20)
        if not result.success:
            detail = (result.stderr or result.stdout or "Failed to deliver the Nova prompt.").strip()
            raise RuntimeError(detail[:500])

    def stop(self, session: RuntimeSession, exec_fn: ExecFn) -> None:
        """End the current Nova turn. The next message starts the agent again."""
        from app.sandbox.agent_cli import tmux_session_name

        state = f"/var/lib/compassx/nova/{session.id}"
        script = (
            "import os, pathlib\n"
            "state = pathlib.Path(os.environ['NOVA_STATE'])\n"
            "state.mkdir(parents=True, exist_ok=True)\n"
            "(state / 'stop').write_text('1', encoding='utf-8')\n"
            "inbox = state / 'inbox'\n"
            "if inbox.is_dir():\n"
            "    for path in list(inbox.iterdir()):\n"
            "        name = path.name\n"
            "        if name.endswith('.json.working'):\n"
            "            dest = path.with_name(name[:-len('.json.working')] + '.done.json')\n"
            "        elif name.endswith('.json') and not name.endswith('.done.json') and not name.endswith('.bad.json'):\n"
            "            dest = path.with_name(name[:-len('.json')] + '.done.json')\n"
            "        else:\n"
            "            continue\n"
            "        if dest.exists():\n"
            "            path.unlink()\n"
            "        else:\n"
            "            path.replace(dest)\n"
        )
        encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
        exec_fn(
            session.sandbox_id,
            f"NOVA_STATE={state} python3 -c \"import base64; exec(base64.b64decode('{encoded}').decode())\"",
            timeout=15,
        )
        name = tmux_session_name(session.id)
        exec_fn(
            session.sandbox_id,
            f"tmux kill-session -t {name} 2>/dev/null || true; "
            f"pkill -f \"[s]erve --session {session.id}\" 2>/dev/null || true",
            timeout=10,
        )

    def inbox_names(self, session: RuntimeSession, exec_fn: ExecFn) -> list[str]:
        result = exec_fn(
            session.sandbox_id,
            f"ls /var/lib/compassx/nova/{session.id}/inbox 2>/dev/null || true",
            timeout=10,
        )
        return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]

    def read_activities(self, session: RuntimeSession, exec_fn: ExecFn) -> list[dict]:
        command = (
            f"PYTHONPATH=/opt/compassx:${{PYTHONPATH:-}} nova transcript --session {session.id} 2>/dev/null || "
            f"PYTHONPATH=/opt/compassx python3 -m sandbox_nova transcript --session {session.id}"
        )
        result = exec_fn(session.sandbox_id, command, timeout=20)
        if not (result.stdout or "").strip():
            return []
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            return []
        if isinstance(payload, dict):
            return [item for item in (payload.get("activities") or []) if isinstance(item, dict)]
        return payload if isinstance(payload, list) else []

    def _runtime_env(self, session: RuntimeSession, llm_model: str | None) -> dict[str, str]:
        from app.services.sandbox_credentials import gateway_base_url, get_or_create_workspace_gateway_token

        gateway = gateway_base_url()
        platform = gateway.split("/ai-gateway")[0] if "/ai-gateway" in gateway else gateway.rsplit("/", 1)[0]
        token = ""
        workspace_id = (session.workspace_id or "").strip()
        if workspace_id:
            try:
                token = get_or_create_workspace_gateway_token(workspace_id)
            except Exception:
                logger.warning("Workspace gateway token unavailable for Nova sandbox", exc_info=True)
        agent = (getattr(session, "agent_type", None) or "nova").lower().strip()
        env = {
            "NOVA_SESSION_ID": session.id,
            "NOVA_AGENT": "infra" if agent == "infra" else "nova",
            "NOVA_MODEL": (llm_model or session.llm_model or "").strip(),
            "NOVA_WORKSPACE": "/workspace",
            "OPENAI_BASE_URL": gateway,
            "OPENAI_API_KEY": token,
            "COMPASSX_API_URL": platform,
            "COMPASSX_WORKSPACE_ID": workspace_id,
        }
        env.update(self._git_push_env(session))
        return env

    def _git_push_env(self, session: RuntimeSession) -> dict[str, str]:
        app_id = str(getattr(session, "app_id", None) or "").strip()
        if not app_id:
            return {}
        try:
            from app.agent_runtime.app_target import git_push_env, load_workspace_app

            app = load_workspace_app(app_id, getattr(session, "workspace_id", None))
            return git_push_env(app)
        except Exception:
            logger.warning("Git credentials were not added for session %s", session.id)
            return {}

    def _nova_missing_git_token(self, session: RuntimeSession, exec_fn: ExecFn, required: bool) -> bool:
        """True when this sandbox should restart Nova so git push can see GIT_TOKEN."""
        if not required:
            return False
        script = (
            "import pathlib\n"
            "ok = False\n"
            "proc = pathlib.Path('/proc')\n"
            "if proc.is_dir():\n"
            "    for entry in proc.iterdir():\n"
            "        if not entry.name.isdigit():\n"
            "            continue\n"
            "        try:\n"
            "            cmd = (entry / 'cmdline').read_bytes().replace(b'\\0', b' ').decode('utf-8', 'replace')\n"
            "            env = (entry / 'environ').read_bytes().split(b'\\0')\n"
            "        except OSError:\n"
            "            continue\n"
            "        if 'tmux' in cmd:\n"
            "            continue\n"
            "        serving = 'sandbox_nova serve' in cmd or 'nova serve' in cmd\n"
            "        if serving and any(item.startswith(b'GIT_TOKEN=') and len(item) > len(b'GIT_TOKEN=') for item in env):\n"
            "            ok = True\n"
            "            break\n"
            "print('present' if ok else 'absent')\n"
        )
        encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
        result = exec_fn(
            session.sandbox_id,
            f"python3 -c \"import base64; exec(base64.b64decode('{encoded}').decode())\"",
            timeout=10,
        )
        return "present" not in (result.stdout or "")

    def _write_env_file(self, sandbox_id: str, exec_fn: ExecFn, env: dict[str, str]) -> None:
        command = (
            "python3 -c \"import os, pathlib, shlex; "
            "pathlib.Path('/run/compassx').mkdir(parents=True, exist_ok=True); "
            "keys=['NOVA_SESSION_ID','NOVA_AGENT','NOVA_MODEL','NOVA_WORKSPACE','OPENAI_BASE_URL','OPENAI_API_KEY','COMPASSX_API_URL','COMPASSX_WORKSPACE_ID','GIT_TOKEN','GIT_USERNAME']; "
            "lines=[k+'='+shlex.quote(os.environ[k]) for k in keys if os.environ.get(k)]; "
            "pathlib.Path('/run/compassx/nova.env').write_text(chr(10).join(lines)+chr(10)); "
            "os.chmod('/run/compassx/nova.env', 0o600)\""
        )
        result = exec_fn(sandbox_id, command, timeout=15, env=env)
        if not result.success:
            logger.warning("Failed to write Nova env file: %s", (result.stderr or result.stdout or "")[:200])

    def _package_version(self) -> str:
        path = PACKAGE_ROOT / "VERSION"
        version = path.read_text(encoding="utf-8").strip() if path.is_file() else ""
        if not version:
            raise RuntimeError(f"Nova package version is missing ({path}).")
        return version

    def _ensure_package(self, sandbox_id: str, exec_fn: ExecFn) -> bool:
        """Install the host Nova package when the sandbox copy is missing or older."""
        version = self._package_version()
        probe = exec_fn(
            sandbox_id,
            "cat /opt/compassx/sandbox_nova/VERSION 2>/dev/null || true",
            timeout=10,
        )
        if (probe.stdout or "").strip() == version:
            return False
        self._install_package(sandbox_id, exec_fn)
        return True

    def _install_package(self, sandbox_id: str, exec_fn: ExecFn) -> None:
        if not PACKAGE_ROOT.is_dir():
            raise RuntimeError(f"Nova package is missing on the host ({PACKAGE_ROOT}).")
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            archive.add(PACKAGE_ROOT, arcname="sandbox_nova")
        blob = base64.b64encode(buffer.getvalue()).decode("ascii")
        command = (
            "python3 -c '"
            "import base64,io,os,tarfile,pathlib;"
            "pathlib.Path(\"/opt/compassx\").mkdir(parents=True, exist_ok=True);"
            "tarfile.open(fileobj=io.BytesIO(base64.b64decode(os.environ[\"NOVA_PKG\"])), mode=\"r:gz\").extractall(\"/opt/compassx\");"
            "p=pathlib.Path(\"/usr/local/bin/nova\");"
            "p.write_text(\"#!/bin/sh\\nexport PYTHONPATH=/opt/compassx:${PYTHONPATH:-}\\nexec python3 -m sandbox_nova \\\"$@\\\"\\n\");"
            "os.chmod(p, 0o755); print(\"ok\")"
            "'"
        )
        result = exec_fn(sandbox_id, command, timeout=30, env={"NOVA_PKG": blob})
        if not result.success or "ok" not in (result.stdout or ""):
            detail = (result.stderr or result.stdout or "Failed to install Nova CLI into the sandbox.").strip()
            raise RuntimeError(detail[:500])


nova_sandbox_controller = NovaSandboxController()
