def _bind():
    import app.agents.http.skills.prelude as prelude
    target = globals()
    for key, value in vars(prelude).items():
        if not key.startswith("__"):
            target[key] = value


_bind()


def update_skill(
    request: Request,
    skill_id: int,
    body: SkillUpdate,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Update a skill. Increments the version field.

    Admin, for the reason given in the module docstring: the edit propagates
    to every agent this skill is attached to, whoever owns them.
    """
    guard.require_workspace_admin("Editing a skill")
    from app.agents.skills.package import (
        SkillPackageError,
        parse_frontmatter,
        replace_files,
        skill_detail,
        sync_runtime_agents,
        sync_workspace_agents,
        validate_files,
    )

    skill = _get_skill(db, skill_id, guard)

    try:
        if body.files is not None:
            stored = validate_files([item.model_dump() for item in body.files])
            skill_md = next(content for path, content in stored if path == "SKILL.md")
            name, description = parse_frontmatter(skill_md)
        else:
            stored = None
            name = body.name.strip() if body.name is not None else skill.name
            description = body.description.strip() if body.description is not None else skill.description
    except SkillPackageError as exc:
        raise HTTPException(400, str(exc)) from exc

    if name.lower() != skill.name.lower():
        existing = (
            db.query(Skill)
            .filter(
                Skill.name.ilike(name),
                Skill.is_active.is_(True),
                Skill.workspace_id == guard.workspace_id,
            )
            .first()
        )
        if existing:
            raise HTTPException(400, "Skill with this name already exists")
    skill.name = name
    skill.description = description

    if stored is None and body.body is not None:
        skill.body = body.body
        stored = [("SKILL.md", body.body)]

    if body.trigger_hints is not None:
        skill.trigger_hints = body.trigger_hints

    try:
        if stored is not None:
            replace_files(db, skill, stored)
        if body.runtime_agents is not None:
            sync_runtime_agents(db, skill, body.runtime_agents)
        if body.agent_ids is not None:
            sync_workspace_agents(db, skill, body.agent_ids, guard.workspace_id)
    except SkillPackageError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc

    skill.version += 1
    skill.updated_at = _utcnow()

    db.commit()
    db.refresh(skill)
    return skill_detail(db, skill)
