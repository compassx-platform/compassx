from app.jobs.execution_service import _notebook_command
from app.jobs.run.application.get_task_output import _parse_output_uri


def test_notebook_command_stores_output_under_execution_id():
    command = _notebook_command("daily_retail_ingest", {}, "exec-123")[2]
    assert "notebook-runs" not in command
    assert "COMPASSX_OUTPUT_FILENAME=exec-123/daily_retail_ingest-output.ipynb" in command
    assert "if [ -f /tmp/compassx/exec-123/daily_retail_ingest-output.ipynb ]" in command


def test_parse_output_uri_reads_s3_bucket_and_key():
    bucket, key = _parse_output_uri(
        "s3://compassx-outputs/notebook-runs/exec-123/daily_retail_ingest-output.ipynb"
    )
    assert bucket == "compassx-outputs"
    assert key == "notebook-runs/exec-123/daily_retail_ingest-output.ipynb"


def test_parse_output_uri_rejects_other_buckets():
    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        _parse_output_uri("s3://compassx-notebooks/notebooks/secret.ipynb")
