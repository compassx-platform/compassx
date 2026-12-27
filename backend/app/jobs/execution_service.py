"""Profile-aware execution of Jobs tasks outside Airflow workers."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shlex
from abc import ABC, abstractmethod
from pathlib import PurePosixPath

from app.database import AccountSessionLocal, SystemSessionLocal
from app.jobs.models.run_trace import JobExecution
from app.jobs.security import utcnow
from services.storage.config import storage_settings

logger = logging.getLogger(__name__)


class TaskExecutor(ABC):
    """Execution strategy selected by task type, independent of Airflow."""

    task_type: str

    @abstractmethod
    def execute(
        self,
        execution_id: str,
        *,
        target_ref: str,
        parameters: dict,
        user_id: str,
        workspace_id: str,
        access_token: str,
        runtime_manager,
    ) -> None:
        raise NotImplementedError


class TaskExecutorRegistry:
    def __init__(self) -> None:
        self._executors: dict[str, TaskExecutor] = {}

    def register(self, executor: TaskExecutor) -> None:
        self._executors[executor.task_type] = executor

    def get(self, task_type: str) -> TaskExecutor:
        try:
            return self._executors[task_type]
        except KeyError as exc:
            raise ValueError(f"No execution adapter is registered for task type: {task_type}") from exc

    def registered_types(self) -> set[str]:
        return set(self._executors)


def _notebook_output_name(notebook_path: str, execution_id: str) -> str:
    safe_name = PurePosixPath(notebook_path).stem or "notebook"
    return f"{execution_id}/{safe_name}-output.ipynb"


def _saved_notebook_output_uri(execution_id: str, notebook_path: str, stdout: str | None) -> str | None:
    from services.storage.fs import get_fs

    key = storage_settings.outputs_object_name(_notebook_output_name(notebook_path, execution_id))
    bucket = storage_settings.STORAGE_OUTPUTS_BUCKET
    try:
        if get_fs().exists(bucket, key):
            if storage_settings.STORAGE_BACKEND.lower() == "azure":
                account = storage_settings.AZURE_STORAGE_ACCOUNT_NAME or "storage"
                return f"azure://{account}/{bucket}/{key}"
            return f"s3://{bucket}/{key}"
    except Exception:
        logger.warning("Could not confirm notebook output object %s/%s", bucket, key, exc_info=True)
    output_lines = [line.strip() for line in (stdout or "").splitlines() if line.strip()]
    return next((line for line in reversed(output_lines) if line.startswith(("s3://", "azure://"))), None)


def _notebook_command(notebook_path: str, parameters: dict, execution_id: str) -> list[str]:
    safe_name = PurePosixPath(notebook_path).stem or "notebook"
    input_path = f"/tmp/compassx/{execution_id}/{safe_name}.ipynb"
    output_path = f"/tmp/compassx/{execution_id}/{safe_name}-output.ipynb"
    parameter_args = " ".join(
        f"-p {shlex.quote(str(key))} {shlex.quote(json.dumps(value) if not isinstance(value, str) else value)}"
        for key, value in parameters.items()
    )
    output_name = f"{execution_id}/{PurePosixPath(output_path).name}"
    command = " && ".join(
        [
            f"mkdir -p {shlex.quote(str(PurePosixPath(input_path).parent))}",
            (
                "python /opt/compassx/download_notebook.py "
                f"{shlex.quote(execution_id)} {shlex.quote(input_path)}"
            ),
            (
                f"papermill {shlex.quote(input_path)} {shlex.quote(output_path)} "
                f"{parameter_args}".rstrip()
            ),
        ]
    )
    # Keep the executed notebook even when papermill fails, so each run still
    # has its own output snapshot.
    command = (
        f"{command}; status=$?; "
        f"if [ -f {shlex.quote(output_path)} ]; then "
        f"COMPASSX_OUTPUT_FILENAME={shlex.quote(output_name)} "
        "python /opt/compassx/upload_notebook_output.py "
        f"{shlex.quote(output_path)} || exit $?; "
        "fi; "
        "exit $status"
    )
    return ["sh", "-c", command]


def _notebook_job_cx_env(*, user_id: str, workspace_id: str) -> dict[str, str]:
    """Give a job notebook the same cx:// session env interactive kernels get."""
    if not user_id:
        raise RuntimeError("Job notebook is missing a scoped user for volume access")

    from app.compute.shared.support import _kernel_catalog_api_url
    from app.user_manager.auth_utils import create_access_token
    from app.user_manager.dependencies import get_effective_account_role
    from app.user_manager.models.account_models import UmUser
    from app.workspace.models import Workspace

    db = AccountSessionLocal()
    try:
        user = db.query(UmUser).filter(UmUser.id == user_id, UmUser.status == "active").first()
        if user is None:
            raise RuntimeError(f"Job notebook user is not active: {user_id}")
        role = get_effective_account_role(user.id, user.account_id, db)
        session_token = create_access_token(
            user.id,
            user.account_id,
            [role] if role else [],
            ttl_minutes=60,
        )
        workspace_slug = ""
        if workspace_id:
            workspace = db.query(Workspace).filter(
                (Workspace.id == workspace_id) | (Workspace.slug == workspace_id)
            ).first()
            if workspace is not None:
                workspace_slug = workspace.slug or ""
                workspace_id = str(workspace.id)
    finally:
        db.close()

    catalog_url = _kernel_catalog_api_url()
    env = {
        "NOTEBOOK_SESSION_TOKEN": session_token,
        "KERNEL_NOTEBOOK_SESSION_TOKEN": session_token,
        "CATALOG_API_URL": catalog_url,
        "KERNEL_CATALOG_API_URL": catalog_url,
    }
    if workspace_id:
        env["WORKSPACE_ID"] = workspace_id
        env["KERNEL_WORKSPACE_ID"] = workspace_id
    if workspace_slug:
        env["WORKSPACE_SLUG"] = workspace_slug
        env["KERNEL_WORKSPACE_SLUG"] = workspace_slug
    return env


def _execute_notebook(
    execution_id: str,
    *,
    notebook_path: str,
    parameters: dict,
    user_id: str,
    workspace_id: str,
    access_token: str,
    runtime_manager,
) -> None:
    """Background entry point; owns its DB session and ephemeral runtime."""
    db = SystemSessionLocal()
    runtime_id = f"job-exec-{execution_id.replace('-', '')[:12]}"
    execution = db.query(JobExecution).filter(
        JobExecution.execution_id == execution_id
    ).first()
    if execution is None:
        db.close()
        return
    try:
        execution.state = "running"
        execution.runtime_id = runtime_id
        execution.started_at = utcnow()
        db.commit()

        async def _run():
            extra_env = {
                "COMPASSX_ENV": "runtime",
                "STORAGE_BACKEND": storage_settings.STORAGE_BACKEND,
                "STORAGE_NOTEBOOKS_BUCKET": storage_settings.STORAGE_NOTEBOOKS_BUCKET,
                "STORAGE_NOTEBOOKS_PREFIX": storage_settings.STORAGE_NOTEBOOKS_PREFIX,
                "STORAGE_OUTPUTS_BUCKET": storage_settings.STORAGE_OUTPUTS_BUCKET,
                "STORAGE_OUTPUTS_PREFIX": storage_settings.STORAGE_OUTPUTS_PREFIX,
                "RUSTFS_INTERNAL_ENDPOINT": __import__(
                    "compassx.lookup", fromlist=["try_resolve_url_container"]
                ).try_resolve_url_container("rustfs", storage_settings.RUSTFS_INTERNAL_ENDPOINT),
                "RUSTFS_ACCESS_KEY": os.environ.get("STORAGE_ACCESS_KEY")
                or storage_settings.RUSTFS_ACCESS_KEY,
                "RUSTFS_SECRET_KEY": os.environ.get("STORAGE_SECRET_KEY")
                or storage_settings.RUSTFS_SECRET_KEY,
                "COMPASSX_BACKEND_URL": __import__(
                    "compassx.lookup", fromlist=["platform_backend_env"]
                ).platform_backend_env(container=True)["COMPASSX_BACKEND_URL"],
                "COMPASSX_PLATFORM_PROFILE": os.environ.get(
                    "COMPASSX_PLATFORM_PROFILE", "local-dev"
                ),
                "COMPASSX_EXECUTION_TOKEN": access_token,
            }
            extra_env.update(_notebook_job_cx_env(user_id=user_id, workspace_id=workspace_id))
            await runtime_manager.create_runtime(
                "notebook-job",
                runtime_id=runtime_id,
                user_id=user_id,
                workspace_id=workspace_id,
                options={
                    "profile_id": "job",
                    "requests": {"cpu": "250m", "memory": "512Mi"},
                    "limits": {"cpu": "1", "memory": "1Gi"},
                    "extra_env": extra_env,
                },
            )
            return await runtime_manager.exec(
                runtime_id,
                _notebook_command(notebook_path, parameters, execution_id),
            )

        result = asyncio.run(_run())
        combined_logs = "\n".join(
            part for part in ((result.stdout or "").strip(), (result.stderr or "").strip()) if part
        )
        execution.logs = combined_logs[-100_000:]
        execution.output_uri = _saved_notebook_output_uri(execution_id, notebook_path, result.stdout)
        if result.exit_code:
            raise RuntimeError(result.stderr or f"Notebook exited with code {result.exit_code}")
        execution.state = "success"
    except Exception as exc:
        logger.exception("Notebook job execution failed: %s", execution_id)
        execution.state = "failed"
        execution.error = str(exc)[:10_000]
    finally:
        execution.ended_at = utcnow()
        db.commit()
        try:
            asyncio.run(runtime_manager.delete_runtime(runtime_id))
        except Exception:
            logger.warning("Could not delete job runtime %s", runtime_id, exc_info=True)
        db.close()


class NotebookTaskExecutor(TaskExecutor):
    task_type = "notebook"

    def execute(
        self,
        execution_id: str,
        *,
        target_ref: str,
        parameters: dict,
        user_id: str,
        workspace_id: str,
        access_token: str,
        runtime_manager,
    ) -> None:
        _execute_notebook(
            execution_id,
            notebook_path=target_ref,
            parameters=parameters,
            user_id=user_id,
            workspace_id=workspace_id,
            access_token=access_token,
            runtime_manager=runtime_manager,
        )


task_executors = TaskExecutorRegistry()
task_executors.register(NotebookTaskExecutor())


def execute_task(
    execution_id: str,
    *,
    task_type: str,
    target_ref: str,
    parameters: dict,
    user_id: str,
    workspace_id: str,
    access_token: str,
    runtime_manager,
) -> None:
    task_executors.get(task_type).execute(
        execution_id,
        target_ref=target_ref,
        parameters=parameters,
        user_id=user_id,
        workspace_id=workspace_id,
        access_token=access_token,
        runtime_manager=runtime_manager,
    )


def recover_orphaned_executions(runtime_manager) -> int:
    """Fail and clean executions whose owning backend process was restarted."""
    from app.jobs.task.application.recover_orphaned_executions import (
        recover_orphaned_executions as recover,
    )
    return recover(runtime_manager)
