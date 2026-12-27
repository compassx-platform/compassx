from __future__ import annotations

import json
import uuid
from urllib.parse import urlparse

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.governance.dependencies import Guard
from app.governance.privileges import Privilege
from app.jobs.models.run_trace import JobExecution, TaskRun
from app.jobs.shared.support import _authorized_run
from services.storage.config import storage_settings
from services.storage.fs import get_fs


def _parse_output_uri(uri: str) -> tuple[str, str]:
    parsed = urlparse(uri)
    if parsed.scheme not in {"s3", "azure"}:
        raise HTTPException(status_code=404, detail="Notebook output is not available")
    bucket = parsed.netloc
    key = parsed.path.lstrip("/")
    if parsed.scheme == "azure":
        # azure://account/container/key
        parts = key.split("/", 1)
        if len(parts) != 2:
            raise HTTPException(status_code=404, detail="Notebook output is not available")
        bucket, key = parts
    if not bucket or not key:
        raise HTTPException(status_code=404, detail="Notebook output is not available")
    expected_bucket = storage_settings.STORAGE_OUTPUTS_BUCKET
    expected_prefix = storage_settings.STORAGE_OUTPUTS_PREFIX.strip("/")
    if bucket != expected_bucket or (expected_prefix and not key.startswith(f"{expected_prefix}/")):
        raise HTTPException(status_code=404, detail="Notebook output is not available")
    return bucket, key


class GetTaskOutput:
    def execute(self, run_id: str, task_key: str, db: Session, guard: Guard) -> dict:
        run, _ = _authorized_run(db, guard, run_id, Privilege.BROWSE)
        task_run = (
            db.query(TaskRun)
            .filter(TaskRun.job_run_id == run.job_run_id, TaskRun.task_key == task_key)
            .order_by(TaskRun.try_number.desc())
            .first()
        )
        if task_run is None:
            raise HTTPException(status_code=404, detail="Task run not found")

        execution = None
        if task_run.execution_ref:
            execution = (
                db.query(JobExecution)
                .filter(
                    JobExecution.execution_id == uuid.UUID(str(task_run.execution_ref)),
                    JobExecution.task_run_id == task_run.task_run_id,
                )
                .first()
            )

        notebook = None
        output_uri = execution.output_uri if execution else None
        if output_uri:
            try:
                bucket, key = _parse_output_uri(output_uri)
                execution_id = str(execution.execution_id)
                if execution_id not in key and not key.endswith("-output.ipynb"):
                    raise HTTPException(status_code=404, detail="Notebook output is not available")
                notebook = json.loads(get_fs().read_text(bucket, key))
            except HTTPException:
                notebook = None
            except Exception:
                notebook = None

        return {
            "task_key": task_run.task_key,
            "try_number": task_run.try_number,
            "state": task_run.state.value if task_run.state else "queued",
            "execution_ref": task_run.execution_ref,
            "output_uri": output_uri,
            "logs": execution.logs if execution else None,
            "error": execution.error if execution else None,
            "notebook": notebook,
        }


def get_task_output(run_id, task_key, db, guard):
    return GetTaskOutput().execute(run_id, task_key, db, guard)
