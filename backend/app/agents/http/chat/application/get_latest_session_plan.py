def _bind():
    import app.agents.http.chat.prelude as prelude
    target = globals()
    for key, value in vars(prelude).items():
        if not key.startswith("__"):
            target[key] = value


_bind()


def get_latest_session_plan(
    request: Request,
    agent_id: int,
    session_id: int,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Return the newest markdown plan in this session."""
    _get_session_or_404(db, agent_id, session_id, guard, Privilege.BROWSE)
    from app.agents.http.chat.application.list_session_plans import list_session_plans

    plans = list_session_plans(
        request=request,
        agent_id=agent_id,
        session_id=session_id,
        db=db,
        guard=guard,
    )
    return plans[-1] if plans else None
