from types import SimpleNamespace

from app.jobs.execution_service import _notebook_job_cx_env
from app.user_manager.auth_utils import create_access_token, decode_access_token


class _Query:
    def __init__(self, row):
        self._row = row

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return self._row


class _Session:
    def __init__(self, user, workspace):
        self._user = user
        self._workspace = workspace

    def query(self, model):
        name = getattr(model, "__name__", "")
        if name == "UmUser":
            return _Query(self._user)
        return _Query(self._workspace)

    def close(self):
        return None


def test_create_access_token_accepts_custom_ttl():
    token = create_access_token("user-1", "acct-1", ["account_admin"], ttl_minutes=60)
    payload = decode_access_token(token)
    assert payload["sub"] == "user-1"
    assert payload["exp"] - payload["iat"] == 60 * 60


def test_notebook_job_cx_env_sets_kernel_session_vars(monkeypatch):
    user = SimpleNamespace(id="user-1", account_id="acct-1", status="active")
    workspace = SimpleNamespace(id="ws-1", slug="retail_demo")
    monkeypatch.setattr(
        "app.jobs.execution_service.AccountSessionLocal",
        lambda: _Session(user, workspace),
    )
    monkeypatch.setattr(
        "app.user_manager.dependencies.get_effective_account_role",
        lambda *args, **kwargs: "account_admin",
    )
    monkeypatch.setattr(
        "app.compute.shared.support._kernel_catalog_api_url",
        lambda: "http://host.docker.internal:8000/api/v1/catalog",
    )

    env = _notebook_job_cx_env(user_id="user-1", workspace_id="ws-1")

    assert env["NOTEBOOK_SESSION_TOKEN"]
    assert env["KERNEL_NOTEBOOK_SESSION_TOKEN"] == env["NOTEBOOK_SESSION_TOKEN"]
    assert env["CATALOG_API_URL"] == "http://host.docker.internal:8000/api/v1/catalog"
    assert env["WORKSPACE_ID"] == "ws-1"
    assert env["WORKSPACE_SLUG"] == "retail_demo"
    payload = decode_access_token(env["NOTEBOOK_SESSION_TOKEN"])
    assert payload["sub"] == "user-1"
