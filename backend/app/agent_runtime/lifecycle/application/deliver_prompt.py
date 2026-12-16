from __future__ import annotations

def deliver_prompt(service, session_id: str, content: str, image: str | None = None, llm_model: str | None = None, mode: str | None = None, actor_id: str | None = None) -> AgentChatMessage:
    """Start the agent tmux session if needed, then type the prompt into it."""
    import app.agent_runtime.service as _origin
    is_nova_agent = _origin.is_nova_agent
    session = service._require_session(session_id)
    prompt = (content or "").strip()
    if not prompt:
        raise ValueError("Message is empty.")
    service._require_running_sandbox(session.sandbox_id)
    if llm_model and llm_model.strip():
        session.llm_model = llm_model.strip()
        service._persist_session_row(session)
    agent_prompt = prompt
    if session.intent and not any(message.role == "user" for message in session.messages):
        from app.agent_runtime.app_target import first_prompt_context
        context = first_prompt_context(session)
        if context:
            agent_prompt = context + "\n\n" + prompt
    from app.agent_runtime.skill_install import install_session_skills
    install_session_skills(service._exec, session)
    if (session.agent_type or "").lower().strip() == "pi":
        from app.agent_runtime.pi_models import seed_pi_gateway
        seed_pi_gateway(service._exec, session.sandbox_id, getattr(session, "workspace_id", None))
    if is_nova_agent(session.agent_type):
        return service._deliver_nova(session, agent_prompt, image=image, llm_model=llm_model, mode=mode, record=prompt, actor_id=actor_id)
    service._sync_antigravity_login(session, force=True)
    service._ensure_agent_tmux(session)
    service._wait_for_agent_pane(session)
    service._type_prompt(session, agent_prompt)
    return service._append_message(session, "user", prompt, image=image)
