"""Validate a skill folder and read one file from it."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.models.agents import Agent, AgentSkillAttachment, Skill, SkillFile, SkillRuntimeBinding

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RUNTIME_AGENT_TYPES = frozenset({
    "nova",
    "infra",
    "claude",
    "codex",
    "antigravity",
    "opencode",
    "pi",
    "cursor",
})
MAX_FILE_CHARS = 200_000
MAX_FILES = 80
MAX_PACKAGE_CHARS = 2_000_000


class SkillPackageError(ValueError):
    """The skill folder is not a valid Agent Skills package."""


def normalize_path(path: str) -> str:
    raw = (path or "").replace("\\", "/").strip()
    if not raw or raw.startswith("/") or ":" in raw:
        raise SkillPackageError(f"Invalid skill path: {path}")
    parts: list[str] = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == ".." or part.startswith(".") or "\x00" in part:
            raise SkillPackageError(f"Invalid skill path: {path}")
        parts.append(part)
    if not parts:
        raise SkillPackageError(f"Invalid skill path: {path}")
    normalized = "/".join(parts)
    if len(normalized) > 512:
        raise SkillPackageError("Skill path is too long.")
    return normalized


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def parse_frontmatter(text: str) -> tuple[str, str]:
    """Read name and description from SKILL.md frontmatter."""
    body = text or ""
    if not body.startswith("---"):
        raise SkillPackageError("SKILL.md must start with YAML frontmatter.")
    end = body.find("\n---", 3)
    if end < 0:
        raise SkillPackageError("SKILL.md frontmatter is not closed.")
    fields: dict[str, str] = {}
    lines = body[3:end].splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#") or line[:1].isspace():
            index += 1
            continue
        if ":" not in line:
            index += 1
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value in {">", "|", ">-", "|-", ">|"}:
            chunks: list[str] = []
            index += 1
            while index < len(lines) and (not lines[index].strip() or lines[index][:1].isspace()):
                if lines[index].strip():
                    chunks.append(lines[index].strip())
                index += 1
            fields[key] = " ".join(chunks)
            continue
        fields[key] = _unquote(value)
        index += 1
    name = fields.get("name", "")
    description = fields.get("description", "").strip()
    if not NAME_RE.match(name) or len(name) > 64:
        raise SkillPackageError("Skill name must be a lowercase slug of letters, numbers, and hyphens.")
    if not description or len(description) > 1024:
        raise SkillPackageError("Skill description is required and must be at most 1024 characters.")
    return name, description


def validate_files(files: list[dict[str, Any]] | None) -> list[tuple[str, str]]:
    """Return normalized (path, content) pairs. SKILL.md is required."""
    if not files:
        raise SkillPackageError("A skill package needs a SKILL.md file.")
    stored: list[tuple[str, str]] = []
    seen: set[str] = set()
    total = 0
    for item in files:
        path = normalize_path(str((item or {}).get("path") or ""))
        content = (item or {}).get("content")
        if not isinstance(content, str):
            raise SkillPackageError(f"{path} must be text.")
        if "\x00" in content:
            raise SkillPackageError(f"{path} must be a text file.")
        if len(content) > MAX_FILE_CHARS:
            raise SkillPackageError(f"{path} is larger than {MAX_FILE_CHARS} characters.")
        if path in seen:
            raise SkillPackageError(f"Duplicate skill path: {path}")
        seen.add(path)
        total += len(content)
        stored.append((path, content))
    if len(stored) > MAX_FILES:
        raise SkillPackageError(f"A skill can contain at most {MAX_FILES} files.")
    if total > MAX_PACKAGE_CHARS:
        raise SkillPackageError("This skill package is too large.")
    if "SKILL.md" not in seen:
        raise SkillPackageError("SKILL.md is required.")
    return stored


def folder_name(skill: Skill) -> str:
    """Directory name used when the package is copied into an agent."""
    if NAME_RE.match(skill.name or "") and len(skill.name) <= 64:
        return skill.name
    slug = re.sub(r"[^a-z0-9]+", "-", (skill.name or "").lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)[:64].strip("-")
    return slug or f"skill-{skill.id}"


def package_files(db: Session, skill: Skill) -> list[tuple[str, str]]:
    rows = (
        db.query(SkillFile)
        .filter(SkillFile.skill_id == skill.id)
        .order_by(SkillFile.path)
        .all()
    )
    if rows:
        return [(row.path, row.content) for row in rows]
    return [("SKILL.md", skill.body or "")]


def read_package_file(db: Session, skill: Skill, relative: str | None) -> tuple[str, str]:
    path = "SKILL.md" if not (relative or "").strip() else normalize_path(relative or "")
    row = (
        db.query(SkillFile)
        .filter(SkillFile.skill_id == skill.id, SkillFile.path == path)
        .first()
    )
    if row is not None:
        return path, row.content
    if path == "SKILL.md":
        return path, skill.body or ""
    raise SkillPackageError(f"Skill file '{path}' was not found.")


def replace_files(db: Session, skill: Skill, files: list[tuple[str, str]]) -> None:
    db.query(SkillFile).filter(SkillFile.skill_id == skill.id).delete()
    for path, content in files:
        db.add(SkillFile(skill_id=skill.id, path=path, content=content))
    skill.body = next(content for path, content in files if path == "SKILL.md")


def sync_runtime_agents(db: Session, skill: Skill, agent_types: list[str]) -> None:
    chosen: list[str] = []
    for item in agent_types:
        name = (item or "").strip().lower()
        if name not in RUNTIME_AGENT_TYPES:
            raise SkillPackageError(f"Unknown runtime agent: {item}")
        if name not in chosen:
            chosen.append(name)
    db.query(SkillRuntimeBinding).filter(SkillRuntimeBinding.skill_id == skill.id).delete()
    for name in chosen:
        db.add(SkillRuntimeBinding(skill_id=skill.id, agent_type=name))


def sync_workspace_agents(db: Session, skill: Skill, agent_ids: list[int], workspace_id) -> None:
    wanted = []
    seen: set[int] = set()
    for raw in agent_ids:
        try:
            agent_id = int(raw)
        except (TypeError, ValueError) as exc:
            raise SkillPackageError("Agent id must be a number.") from exc
        if agent_id not in seen:
            seen.add(agent_id)
            wanted.append(agent_id)
    found = {
        agent.id: agent
        for agent in db.query(Agent).filter(
            Agent.id.in_(wanted or [-1]),
            Agent.workspace_id == workspace_id,
            Agent.is_active.is_(True),
        ).all()
    } if wanted else {}
    if len(found) != len(wanted):
        raise SkillPackageError("One or more agents are not in this workspace.")
    db.query(AgentSkillAttachment).filter(AgentSkillAttachment.skill_id == skill.id).delete()
    for position, agent_id in enumerate(wanted):
        db.add(AgentSkillAttachment(agent_id=agent_id, skill_id=skill.id, position=position))


def skill_detail(db: Session, skill: Skill) -> dict[str, Any]:
    files = package_files(db, skill)
    bindings = (
        db.query(SkillRuntimeBinding)
        .filter(SkillRuntimeBinding.skill_id == skill.id)
        .order_by(SkillRuntimeBinding.agent_type)
        .all()
    )
    attachments = (
        db.query(AgentSkillAttachment)
        .filter(AgentSkillAttachment.skill_id == skill.id)
        .order_by(AgentSkillAttachment.position)
        .all()
    )
    return {
        "id": skill.id,
        "name": skill.name,
        "description": skill.description,
        "body": skill.body,
        "trigger_hints": skill.trigger_hints or [],
        "version": skill.version,
        "is_active": skill.is_active,
        "created_by": skill.created_by,
        "created_at": skill.created_at,
        "updated_at": skill.updated_at,
        "files": [{"path": path, "content": content} for path, content in files],
        "runtime_agents": [row.agent_type for row in bindings],
        "agent_ids": [row.agent_id for row in attachments],
    }


def visible_skills(db: Session, agent: Agent, runtime_agent_type: str | None) -> list[Skill]:
    """Skills this agent may read: attachments, plus runtime bindings for a sandbox session."""
    attached = (
        db.query(Skill)
        .join(AgentSkillAttachment, AgentSkillAttachment.skill_id == Skill.id)
        .filter(
            AgentSkillAttachment.agent_id == agent.id,
            Skill.is_active.is_(True),
        )
        .all()
    )
    bound: list[Skill] = []
    agent_type = (runtime_agent_type or "").strip().lower()
    if agent_type and agent.workspace_id:
        bound = (
            db.query(Skill)
            .join(SkillRuntimeBinding, SkillRuntimeBinding.skill_id == Skill.id)
            .filter(
                SkillRuntimeBinding.agent_type == agent_type,
                Skill.workspace_id == agent.workspace_id,
                Skill.is_active.is_(True),
            )
            .all()
        )
    by_id: dict[int, Skill] = {}
    for skill in attached + bound:
        by_id[skill.id] = skill
    return list(by_id.values())


def runtime_agent_type_from_context(db: Session, context: dict[str, Any] | None) -> str | None:
    if not context:
        return None
    session_id = str(context.get("runtime_session_id") or "").strip()
    if not session_id:
        return None
    from app.agent_runtime.models import AgentRuntimeSessionDB

    row = db.query(AgentRuntimeSessionDB).filter(AgentRuntimeSessionDB.id == session_id).first()
    if row is None:
        return None
    return (row.agent_type or "").strip().lower() or None
