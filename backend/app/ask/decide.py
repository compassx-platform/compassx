"""Choose one source from the assets a question already matched."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.ask.search import AssetHit, SearchBundle, narrow_dashboards, overlap, tokens


@dataclass
class Choice:
    action: str
    agent_id: str | None = None
    dashboard_id: str | None = None
    question: str = ""
    prompt: str = ""
    options: list[dict] = field(default_factory=list)
    sentence: str = ""


_GENERIC = frozenset({"monitoring", "engineering", "observability", "data"})


def _agent_score(dashboard: AssetHit, agent: AssetHit) -> int:
    needed = [token for token in tokens(dashboard.name) if token not in _GENERIC]
    if not needed:
        needed = tokens(dashboard.name)
    blob = f"{agent.name} {agent.detail}".lower()
    return sum(1 for token in needed if token in blob)


def _best_agents(dashboard: AssetHit, agents: list[AssetHit]) -> list[AssetHit]:
    scored = [( _agent_score(dashboard, agent), agent) for agent in agents]
    scored = [(score, agent) for score, agent in scored if score > 0]
    if not scored:
        return []
    top = max(score for score, _agent in scored)
    return [agent for score, agent in scored if score == top]


def _option(hit: AssetHit, kind: str, dashboard_id: str | None = None) -> dict:
    row = {"id": hit.id, "name": hit.name, "kind": kind}
    if dashboard_id:
        row["dashboard_id"] = dashboard_id
    return row


def decide(question: str, bundle: SearchBundle) -> Choice:
    """Pick one agent, one dashboard, a warehouse query, or a clarification."""
    boards = narrow_dashboards(question, bundle.dashboards, bundle.snippets)
    if len(boards) > 1:
        return Choice(
            action="clarify",
            prompt="Which source should answer this?",
            options=[_option(hit, "dashboard") for hit in boards],
            sentence="More than one dashboard still fits.",
        )
    if len(boards) == 1:
        board = boards[0]
        winners = _best_agents(board, bundle.agents)
        if len(winners) > 1:
            return Choice(
                action="clarify",
                prompt="Which agent should answer this?",
                options=[_option(hit, "agent", board.id) for hit in winners],
                sentence=f"{board.name} fits, and more than one agent matches it.",
            )
        if len(winners) == 1:
            agent = winners[0]
            return Choice(
                action="ask_agent",
                agent_id=agent.id,
                dashboard_id=board.id,
                question=question.strip(),
                sentence=f"{board.name} fits, so Ask will ask {agent.name}.",
            )
        return Choice(
            action="use_dashboard",
            dashboard_id=board.id,
            sentence=f"{board.name} fits, so Ask will run its dataset.",
        )

    matched_agents = [agent for agent in bundle.agents if overlap(question, [agent.name, agent.detail]) > 0]
    if len(matched_agents) > 1:
        return Choice(
            action="clarify",
            prompt="Which agent should answer this?",
            options=[_option(hit, "agent") for hit in matched_agents],
            sentence="More than one agent fits.",
        )
    if len(matched_agents) == 1:
        agent = matched_agents[0]
        return Choice(
            action="ask_agent",
            agent_id=agent.id,
            question=question.strip(),
            sentence=f"{agent.name} fits.",
        )
    if tokens(question) and (bundle.tables or bundle.notebooks or bundle.snippets):
        sentence = "No agent or dashboard matched, so Ask will query the warehouse."
    else:
        sentence = "No agent or dashboard matched, so Ask will query the warehouse."
    return Choice(action="query", sentence=sentence)
