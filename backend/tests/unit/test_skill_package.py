"""Skill package validation, visibility, and sandbox install layout."""

from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agent_runtime.pi_models import pi_launch_script, pi_provider
from app.agent_runtime.skill_install import _WRITER, assign_folder_names, skill_roots
from app.agents.services.agent.tools.read_skill_tool import ReadSkillTool
from app.agents.skills.package import (
    SkillPackageError,
    folder_name,
    parse_frontmatter,
    replace_files,
    validate_files,
    visible_skills,
)
from app.database import SystemBase
from app.models.agents import Agent, AgentSkillAttachment, Skill, SkillFile, SkillRuntimeBinding
from app.sandbox.agents import agent_registry


SKILL_MD = """---
name: anatomy
description: Draw a figure from named references.
---

# Anatomy

Open references/bones.md when a step names it.
"""


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        execution_options={"schema_translate_map": {"jobs": None, "ai": None, "auth": None, "catalog": None, "compute": None}},
        poolclass=StaticPool,
    )
    SystemBase.metadata.create_all(
        bind=engine,
        tables=[
            Agent.__table__,
            Skill.__table__,
            SkillFile.__table__,
            SkillRuntimeBinding.__table__,
            AgentSkillAttachment.__table__,
        ],
    )
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def test_frontmatter_and_paths():
    name, description = parse_frontmatter(SKILL_MD)
    assert name == "anatomy"
    assert description.startswith("Draw a figure")
    folded = "---\nname: my-skill\ndescription: >\n  Use this when\n  the user asks.\n---\n# Title\n"
    assert parse_frontmatter(folded) == ("my-skill", "Use this when the user asks.")
    with pytest.raises(SkillPackageError):
        validate_files([{"path": "../secret.md", "content": "x"}])
    with pytest.raises(SkillPackageError):
        validate_files([{"path": ".hidden", "content": "x"}])
    stored = validate_files([
        {"path": "SKILL.md", "content": SKILL_MD},
        {"path": "references/bones.md", "content": "skull"},
    ])
    assert ("references/bones.md", "skull") in stored


def test_folder_name_slug_and_collision():
    slug = Skill(name="anatomy", description="d", body="b")
    assert folder_name(slug) == "anatomy"
    legacy = Skill(id=9, name="My Skill", description="d", body="b")
    assert folder_name(legacy) == "my-skill"
    other = Skill(id=4, name="anatomy", description="d", body="b")
    names = assign_folder_names([slug, other])
    assert names[slug.id] != names[other.id]
    assert all("/" not in name for name in names.values())


def test_read_skill_returns_named_file(db_session):
    workspace_id = str(uuid.uuid4())
    agent = Agent(name="Nova", workspace_id=workspace_id, is_active=True)
    skill = Skill(
        workspace_id=workspace_id,
        name="anatomy",
        description="Draw a figure from named references.",
        body=SKILL_MD,
        trigger_hints=["draw"],
        version=1,
        is_active=True,
    )
    db_session.add_all([agent, skill])
    db_session.flush()
    replace_files(db_session, skill, [
        ("SKILL.md", SKILL_MD),
        ("references/bones.md", "skull"),
    ])
    db_session.add(AgentSkillAttachment(agent_id=agent.id, skill_id=skill.id, position=0))
    db_session.commit()

    tool = ReadSkillTool()
    entry = tool.execute({"skill_name": "anatomy"}, agent, db_session)
    assert entry.ok is True
    assert entry.result["path"] == "SKILL.md"
    assert entry.result["body"] == SKILL_MD
    assert entry.result["content"] == SKILL_MD

    named = tool.execute({"name": "anatomy", "path": "references/bones.md"}, agent, db_session)
    assert named.ok is True
    assert named.result["content"] == "skull"
    missing = tool.execute({"name": "anatomy", "path": "references/missing.md"}, agent, db_session)
    assert missing.ok is False


def test_runtime_binding_is_visible_only_for_that_agent(db_session):
    workspace_id = str(uuid.uuid4())
    agent = Agent(name="Workspace Nova", workspace_id=workspace_id, is_active=True)
    skill = Skill(
        workspace_id=workspace_id,
        name="anatomy",
        description="Draw a figure from named references.",
        body=SKILL_MD,
        version=1,
        is_active=True,
    )
    db_session.add_all([agent, skill])
    db_session.flush()
    db_session.add(SkillRuntimeBinding(skill_id=skill.id, agent_type="claude"))
    db_session.commit()

    assert visible_skills(db_session, agent, None) == []
    assert [item.name for item in visible_skills(db_session, agent, "claude")] == ["anatomy"]
    assert visible_skills(db_session, agent, "nova") == []


def test_install_writer_lays_out_skill_and_removes_stale_marker(tmp_path: Path):
    root = tmp_path / "skills"
    stale = root / "old-skill"
    stale.mkdir(parents=True)
    (stale / ".compassx-skill").write_text("1", encoding="utf-8")
    (stale / "SKILL.md").write_text("old", encoding="utf-8")
    payload = {
        "root": str(root),
        "packages": [{
            "name": "anatomy",
            "files": [
                {"path": "SKILL.md", "content": SKILL_MD},
                {"path": "references/bones.md", "content": "skull"},
            ],
        }],
    }
    blob = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    script = _WRITER % blob
    namespace: dict = {}
    exec(script, namespace)
    assert (root / "anatomy" / "SKILL.md").read_text(encoding="utf-8") == SKILL_MD
    assert (root / "anatomy" / "references" / "bones.md").read_text(encoding="utf-8") == "skull"
    assert (root / "anatomy" / ".compassx-skill").is_file()
    assert not stale.exists()


def test_install_writer_copies_every_antigravity_directory(tmp_path: Path):
    first = tmp_path / "gemini"
    second = tmp_path / "agents"
    payload = {
        "roots": [str(first), str(second)],
        "packages": [{"name": "e2e-access-check", "files": [{"path": "SKILL.md", "content": "MARKER"}]}],
    }
    blob = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    exec(_WRITER % blob, {})
    assert (first / "e2e-access-check" / "SKILL.md").read_text(encoding="utf-8") == "MARKER"
    assert (second / "e2e-access-check" / "SKILL.md").read_text(encoding="utf-8") == "MARKER"
    assert skill_roots(agent_registry.get("antigravity")) == [
        "/root/.gemini/skills",
        "/root/.agents/skills",
        "/root/.gemini/antigravity/skills",
    ]


def test_pi_launch_uses_gateway_model_without_printing_the_key():
    provider = pi_provider("http://gateway/v1", "secret-key", ["workspace-model"])
    script = pi_launch_script("workspace-model")
    assert provider["models"][0]["id"] == "workspace-model"
    assert "--provider compassx" in script
    assert "workspace-model" in script
    assert "secret-key" not in script


def test_runtime_skills_directories():
    expected = {
        "nova": "/opt/compassx/skills",
        "infra": "/opt/compassx/skills",
        "claude": "/root/.claude/skills",
        "codex": "/root/.agents/skills",
        "antigravity": "/root/.gemini/skills",
        "opencode": "/root/.config/opencode/skills",
        "pi": "/root/.pi/agent/skills",
        "cursor": "/root/.cursor/skills",
    }
    for agent_id, path in expected.items():
        agent = agent_registry.get(agent_id)
        assert agent is not None
        assert agent.skills_dir == path
    antigravity = agent_registry.get("antigravity")
    assert antigravity.skills_dirs == (
        "/root/.gemini/skills",
        "/root/.agents/skills",
        "/root/.gemini/antigravity/skills",
    )
