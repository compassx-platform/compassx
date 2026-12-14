def _bind():
    import app.agents.http.skills.prelude as prelude
    target = globals()
    for key, value in vars(prelude).items():
        if not key.startswith("__"):
            target[key] = value


_bind()


def create_skill(
    request: Request,
    body: SkillCreate,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Add a skill to the workspace library.

    Admin: the library is shared, and anyone who can add to it can put text in
    front of an agent that other people will later attach without reading.
    """
    guard.require_workspace_admin("Creating a skill")
    from app.agents.skills.package import (
        SkillPackageError,
        parse_frontmatter,
        replace_files,
        skill_detail,
        sync_runtime_agents,
        sync_workspace_agents,
        validate_files,
    )

    workspace_id = guard.workspace_id
    try:
        if body.files is not None:
            stored = validate_files([item.model_dump() for item in body.files])
            skill_md = next(content for path, content in stored if path == "SKILL.md")
            name, description = parse_frontmatter(skill_md)
        else:
            stored = [("SKILL.md", body.body or "")]
            name = body.name.strip()
            description = body.description.strip()
    except SkillPackageError as exc:
        raise HTTPException(400, str(exc)) from exc

    existing = (
        db.query(Skill)
        .filter(
            Skill.name.ilike(name),
            Skill.is_active.is_(True),
            Skill.workspace_id == workspace_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(400, "Skill with this name already exists")

    skill = Skill(
        workspace_id=workspace_id,
        name=name,
        description=description,
        body=next(content for path, content in stored if path == "SKILL.md"),
        trigger_hints=body.trigger_hints,
        version=1,
        is_active=True,
        created_by=str(guard.principal.id),
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(skill)
    db.flush()
    try:
        replace_files(db, skill, stored)
        if body.runtime_agents is not None:
            sync_runtime_agents(db, skill, body.runtime_agents)
        if body.agent_ids is not None:
            sync_workspace_agents(db, skill, body.agent_ids, workspace_id)
    except SkillPackageError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    db.refresh(skill)
    return skill_detail(db, skill)
