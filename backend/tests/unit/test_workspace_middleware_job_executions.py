from app.workspace.middleware import _product_api_requires_workspace


def test_job_execution_routes_use_their_own_token():
    assert _product_api_requires_workspace("/api/v1/job-executions/run") is False
    assert _product_api_requires_workspace(
        "/api/v1/job-executions/9f2eb635-4474-4b69-9100-e9726df3c548/notebook"
    ) is False


def test_product_apis_still_require_workspace_auth():
    assert _product_api_requires_workspace("/api/v1/jobs") is True
    assert _product_api_requires_workspace("/api/v1/internal/job-tasks/prepare") is False
    assert _product_api_requires_workspace("/api/v1/webhooks/airflow/task-state") is False
