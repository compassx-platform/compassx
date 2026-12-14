"""Point a Pi sandbox at the workspace AI Gateway before Pi starts."""

from __future__ import annotations

import base64
import json
import logging
import shlex

logger = logging.getLogger(__name__)

_WRITER = """
import base64, json, os, pathlib
spec = json.loads(base64.b64decode(%r).decode())
path = pathlib.Path("/root/.pi/agent/models.json")
path.parent.mkdir(parents=True, exist_ok=True)
doc = {}
if path.is_file():
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        doc = {}
if not isinstance(doc, dict):
    doc = {}
doc.setdefault("providers", {})
doc["providers"]["compassx"] = spec["provider"]
path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
os.chmod(path, 0o600)
launch = pathlib.Path("/run/compassx/pi-launch.sh")
launch.parent.mkdir(parents=True, exist_ok=True)
launch.write_text(spec["launch"], encoding="utf-8")
os.chmod(launch, 0o700)
"""


def pi_provider(base_url: str, api_key: str, model_names: list[str]) -> dict:
    models = [
        {"id": name, "name": name, "contextWindow": 128000, "maxTokens": 8192}
        for name in model_names
        if name
    ]
    return {
        "baseUrl": base_url,
        "apiKey": api_key,
        "api": "openai-completions",
        "models": models,
    }


def pi_launch_script(model_name: str) -> str:
    return "#!/bin/sh\nexec pi --approve --provider compassx --model " + shlex.quote(model_name) + "\n"


def workspace_chat_models(workspace_id: str) -> list[str]:
    from app.ai_gateway.models.provider import AIModelEndpoint
    from app.database import AccountSessionLocal

    if AccountSessionLocal is None or not workspace_id:
        return []
    with AccountSessionLocal() as db:
        rows = (
            db.query(AIModelEndpoint)
            .filter(
                AIModelEndpoint.is_active.is_(True),
                AIModelEndpoint.use_for_embedding.is_(False),
            )
            .all()
        )
    defaults: list[str] = []
    others: list[str] = []
    for row in rows:
        owner = str(row.workspace_id) if row.workspace_id else ""
        if owner and owner != str(workspace_id):
            continue
        name = (row.name or "").strip()
        if not name:
            continue
        if row.is_default:
            defaults.append(name)
        else:
            others.append(name)
    ordered: list[str] = []
    for name in defaults + others:
        if name not in ordered:
            ordered.append(name)
    return ordered


def seed_pi_gateway(exec_fn, sandbox_id: str, workspace_id: str | None) -> None:
    """Write Pi's CompassX provider. A missing model list does not stop the session."""
    try:
        _seed(exec_fn, sandbox_id, workspace_id)
    except Exception:
        logger.warning("Pi gateway model setup failed", exc_info=True)


def _seed(exec_fn, sandbox_id: str, workspace_id: str | None) -> None:
    from app.services.sandbox_credentials import gateway_base_url, get_or_create_workspace_gateway_token

    names = workspace_chat_models(str(workspace_id or ""))
    if not names or not workspace_id:
        return
    token = get_or_create_workspace_gateway_token(str(workspace_id))
    if not token:
        return
    payload = {
        "provider": pi_provider(gateway_base_url(), token, names),
        "launch": pi_launch_script(names[0]),
    }
    blob = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    script = _WRITER % blob
    encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
    command = f"python3 -c \"import base64; exec(base64.b64decode('{encoded}').decode())\""
    result = exec_fn(sandbox_id, command, timeout=20)
    if not getattr(result, "success", False):
        detail = (getattr(result, "stderr", "") or getattr(result, "stdout", "") or "pi model setup failed").strip()
        logger.warning("Pi gateway model command failed: %s", detail[:300])
