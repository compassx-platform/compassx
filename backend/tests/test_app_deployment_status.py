"""Deployment history stays in progress until the app process is actually up."""

import os
import unittest

os.environ.setdefault("SKIP_DB_INIT", "1")


class _Db:
    def commit(self):
        return None

    def refresh(self, _app):
        return None


class _App:
    def __init__(self, deployments, status="active"):
        self.id = "app_test"
        self.status = status
        self.config = {"deployments": deployments}


class DeploymentReconcileTests(unittest.TestCase):
    def test_creating_kubernetes_objects_does_not_mark_the_deploy_successful(self):
        from app.apps.record.prelude import _reconcile_app_deployments

        app = _App([
            {
                "deployment_id": "dep_new",
                "status": "in_progress",
                "duration_seconds": 3.18,
                "created_at": "2026-12-12T02:53:00+00:00",
                "logs": [
                    "[SUCCESS] Kubernetes Deployment, Service, and Ingress (fdre) created successfully.",
                ],
            }
        ])

        deployments = _reconcile_app_deployments(app, _Db())

        self.assertEqual(deployments[0]["status"], "in_progress")

    def test_a_running_server_log_marks_the_deploy_successful(self):
        from app.apps.record.prelude import _reconcile_app_deployments

        app = _App([
            {
                "deployment_id": "dep_ready",
                "status": "in_progress",
                "duration_seconds": 3.18,
                "created_at": "2026-12-12T02:53:00+00:00",
                "logs": ["Uvicorn running on http://0.0.0.0:8080"],
            }
        ], status="starting")

        from app.apps.record.prelude import _rollout_status

        self.assertEqual(_rollout_status(app.config["deployments"][0]["logs"]), "success")
        self.assertIsNone(_rollout_status([
            "[SUCCESS] Kubernetes Deployment, Service, and Ingress (fdre) created successfully.",
        ]))
