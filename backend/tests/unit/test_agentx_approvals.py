import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import SystemBase
from app.agentx.ids import new_id
from app.agentx.models import AgentXApproval, AgentXChannel, AgentXProfile, AgentXTask
from app.agentx.profile.application.get_profile import GetProfile
from app.agentx.runtime.approvals import create_approval, needs_approval

ADMIN = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
OTHER = {"id": "u2", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
OTHER_WORKSPACE = {"id": "u1", "workspace_id": "w2", "is_account_admin": True, "workspace_role": "workspace_admin"}
MEMBER = {"id": "u1", "workspace_id": "w1", "is_account_admin": False, "workspace_role": "workspace_member"}


def test_reads_do_not_need_approval():
    assert needs_approval("catalog.search") is False
    assert needs_approval("sql.read") is False
    assert needs_approval("draft.reply") is False


def test_job_reads_do_not_need_approval():
    assert needs_approval("jobs.list") is False
    assert needs_approval("jobs.get") is False
    assert needs_approval("catalog.get") is False


def test_bypass_and_empty_names_need_approval():
    assert needs_approval("draft.publish") is True
    assert needs_approval("sql.readwrite") is True
    assert needs_approval("jobs.run.get") is True
    assert needs_approval("catalog.search_and_replace") is True
    assert needs_approval(None) is True
    assert needs_approval("") is True
    assert needs_approval("   ") is True


def test_writes_and_runs_need_approval():
    assert needs_approval("catalog.update") is True
    assert needs_approval("sql.write") is True
    assert needs_approval("jobs.run") is True
    assert needs_approval("jobs.publish") is True
    assert needs_approval("notebooks.run") is True
    assert needs_approval("files.delete") is True
    assert needs_approval("jobs.cancel") is True
    assert needs_approval("workspace.unknown") is True


def _task_setup():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(
        bind=engine,
        tables=[AgentXProfile.__table__, AgentXChannel.__table__, AgentXTask.__table__, AgentXApproval.__table__],
    )
    db = sessionmaker(bind=engine)()
    profile = GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)
    channel = db.query(AgentXChannel).filter_by(profile_id=profile.id, kind="main").one()
    task = AgentXTask(
        id=new_id("axt"),
        workspace_id="w1",
        user_id="u1",
        profile_id=profile.id,
        channel_id=channel.id,
        title="Run job",
        status="active",
        steps=[],
    )
    db.add(task)
    db.commit()
    return db, task


def test_create_approval_inserts_pending_and_sets_task_waiting():
    db, task = _task_setup()
    approval = create_approval(db, ADMIN, task, "jobs.run", "daily-sales", "Run job daily-sales")
    db.refresh(task)
    stored = db.query(AgentXApproval).filter_by(id=approval.id).one()
    assert approval.id.startswith("axa_")
    assert stored.status == "pending"
    assert stored.action == "jobs.run"
    assert stored.target == "daily-sales"
    assert stored.summary == "Run job daily-sales"
    assert stored.task_id == task.id
    assert stored.user_id == "u1"
    assert stored.workspace_id == "w1"
    assert stored.resolved_at is None
    assert task.status == "waiting"


def test_create_approval_404s_when_task_is_not_owned():
    db, task = _task_setup()
    for user in (OTHER, OTHER_WORKSPACE):
        with pytest.raises(HTTPException) as exc:
            create_approval(db, user, task, "jobs.run", "daily-sales", "Run job daily-sales")
        assert exc.value.status_code == 404
        assert exc.value.detail == "task not found"
    db.refresh(task)
    assert task.status == "active"
    assert db.query(AgentXApproval).count() == 0


def test_create_approval_member_is_403():
    db, task = _task_setup()
    with pytest.raises(HTTPException) as exc:
        create_approval(db, MEMBER, task, "jobs.run", "daily-sales", "Run job daily-sales")
    assert exc.value.status_code == 403
    assert exc.value.detail == "AgentX is available to workspace admins and developers."
    db.refresh(task)
    assert task.status == "active"
    assert db.query(AgentXApproval).count() == 0
