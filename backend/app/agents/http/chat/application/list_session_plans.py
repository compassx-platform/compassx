def _bind():
    import app.agents.http.chat.prelude as prelude
    target = globals()
    for key, value in vars(prelude).items():
        if not key.startswith("__"):
            target[key] = value


_bind()


def list_session_plans(
    request: Request,
    agent_id: int,
    session_id: int,
    db: Session = Depends(get_db),
    guard: Guard = Depends(get_guard),
):
    """Return the markdown plans written in this session, oldest first."""
    _get_session_or_404(db, agent_id, session_id, guard, Privilege.BROWSE)
    from app.models.agents import ChatMessage

    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_id, ChatMessage.tool_name == "write_plan")
        .order_by(ChatMessage.id.asc())
        .all()
    )
    plans = []
    for message in messages:
        payload = message.tool_result or {}
        result = payload.get("result") or {}
        args = payload.get("args") or {}
        content = result.get("content") or args.get("content") or ""
        if not str(content).strip():
            continue
        name = result.get("name") or args.get("name") or "plan"
        plans.append({
            "id": str(message.id),
            "name": name,
            "title": result.get("title") or name,
            "content": content,
        })
    return plans
