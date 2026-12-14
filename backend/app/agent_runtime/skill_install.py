"""Copy skill packages into an agent runtime sandbox before the agent starts."""

from __future__ import annotations

import base64
import json
import logging

logger = logging.getLogger(__name__)

_WRITER = """
import base64, json, pathlib, shutil
spec = json.loads(base64.b64decode(%r).decode())
roots = [item for item in (spec.get("roots") or [spec.get("root") or ""]) if item]
for root_name in roots:
    root = pathlib.Path(root_name)
    root.mkdir(parents=True, exist_ok=True)
    keep = set()
    for package in spec["packages"]:
        name = package["name"]
        if not name or "/" in name or name in {".", ".."}:
            continue
        keep.add(name)
        dest = root / name
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for item in package["files"]:
            rel = pathlib.PurePosixPath(str(item.get("path") or ""))
            if rel.is_absolute() or ".." in rel.parts or not rel.parts:
                continue
            path = dest.joinpath(*rel.parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(item.get("content") or "", encoding="utf-8")
        (dest / ".compassx-skill").write_text("1", encoding="utf-8")
    for child in list(root.iterdir()):
        marker = child / ".compassx-skill"
        if child.is_dir() and marker.is_file() and child.name not in keep:
            shutil.rmtree(child)
"""


def assign_folder_names(skills) -> dict[int, str]:
    from app.agents.skills.package import folder_name

    used: set[str] = set()
    names: dict[int, str] = {}
    for skill in skills:
        base = folder_name(skill)
        name = base
        if name in used:
            suffix = f"-{skill.id}"
            trimmed = base[: max(1, 64 - len(suffix))].rstrip("-")
            name = f"{trimmed}{suffix}"
        if name in used or "/" in name or name in {".", ".."}:
            name = f"skill-{skill.id}"
        used.add(name)
        names[skill.id] = name
    return names


def install_runtime_skills(exec_fn, sandbox_id: str, db, workspace_id, agent_type: str | None) -> None:
    """Write every skill bound to this runtime agent. Failures are logged and do not stop the agent."""
    try:
        _install(exec_fn, sandbox_id, db, workspace_id, agent_type)
    except Exception:
        logger.warning("Skill package install failed for %s", agent_type, exc_info=True)


def install_session_skills(exec_fn, session) -> None:
    from app.database import SystemSessionLocal

    if SystemSessionLocal is None:
        return
    db = SystemSessionLocal()
    try:
        install_runtime_skills(
            exec_fn,
            session.sandbox_id,
            db,
            getattr(session, "workspace_id", None),
            getattr(session, "agent_type", None),
        )
    finally:
        db.close()


def skill_roots(agent) -> list[str]:
    """Every directory this agent scans for skill packages."""
    if agent is None:
        return []
    roots: list[str] = []
    extras = getattr(agent, "skills_dirs", ()) or ()
    for item in [getattr(agent, "skills_dir", ""), *extras]:
        path = str(item or "").strip()
        if path and path not in roots:
            roots.append(path)
    return roots


def _install(exec_fn, sandbox_id: str, db, workspace_id, agent_type: str | None) -> None:
    from app.agents.skills.package import package_files
    from app.models.agents import Skill, SkillRuntimeBinding
    from app.sandbox.agents import agent_registry

    agent = agent_registry.get((agent_type or "").lower().strip())
    roots = skill_roots(agent)
    if not roots or not workspace_id:
        return
    skills = (
        db.query(Skill)
        .join(SkillRuntimeBinding, SkillRuntimeBinding.skill_id == Skill.id)
        .filter(
            SkillRuntimeBinding.agent_type == (agent_type or "").lower().strip(),
            Skill.workspace_id == workspace_id,
            Skill.is_active.is_(True),
        )
        .order_by(Skill.id)
        .all()
    )
    names = assign_folder_names(skills)
    packages = [
        {
            "name": names[skill.id],
            "files": [{"path": path, "content": content} for path, content in package_files(db, skill)],
        }
        for skill in skills
    ]
    blob = base64.b64encode(json.dumps({"roots": roots, "packages": packages}).encode("utf-8")).decode("ascii")
    script = _WRITER % blob
    encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
    command = f"python3 -c \"import base64; exec(base64.b64decode('{encoded}').decode())\""
    result = exec_fn(sandbox_id, command, timeout=60)
    if not getattr(result, "success", False):
        detail = (getattr(result, "stderr", "") or getattr(result, "stdout", "") or "skill install failed").strip()
        logger.warning("Skill package install command failed: %s", detail[:300])
