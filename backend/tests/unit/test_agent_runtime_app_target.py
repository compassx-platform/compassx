"""Pure checks for the agent-runtime app target."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from types import SimpleNamespace

from unittest.mock import patch

from app.agent_runtime.app_target import (
    _CLONE_SCRIPT,
    _env_view,
    _redact,
    git_push_env,
    preview_hmr_hint,
    preview_url_for,
    same_repository,
)
from app.config import settings


class SameRepositoryTests(unittest.TestCase):
    def test_ignores_dot_git_and_credentials(self):
        self.assertTrue(same_repository(
            "https://github.com/compassx-platform/EAM.git",
            "https://x-access-token:secret@github.com/compassx-platform/EAM",
        ))

    def test_different_repos(self):
        self.assertFalse(same_repository(
            "https://github.com/compassx-platform/EAM.git",
            "https://github.com/compassx-platform/compassx.git",
        ))


class EnvViewTests(unittest.TestCase):
    def test_masks_secret_names_and_shows_the_rest(self):
        app = type("App", (), {"config": {"env_vars": {"PORT": "8080", "API_KEY": "hidden"}}})()
        rows = {item["name"]: item["value"] for item in _env_view(app)}
        self.assertEqual(rows["PORT"], "8080")
        self.assertEqual(rows["API_KEY"], "set")

    def test_redacts_a_token_from_an_error(self):
        self.assertNotIn("ghp_secret", _redact("clone failed ghp_secret", "ghp_secret"))


class PreviewUrlTests(unittest.TestCase):
    def test_docker_preview_stays_on_the_published_port(self):
        instance = SimpleNamespace(
            id="sb-local",
            runtime_mode="docker",
            endpoints={"8080": "http://localhost:52039"},
            ports=[8080],
        )
        self.assertEqual(preview_url_for(instance), "http://localhost:52039")

    def test_kubernetes_preview_uses_the_sandbox_host(self):
        previous = settings.APP_BASE_DOMAIN
        https = settings.K8S_USE_HTTPS
        settings.APP_BASE_DOMAIN = "135.13.180.167.nip.io"
        settings.K8S_USE_HTTPS = True
        try:
            instance = SimpleNamespace(
                id="sb-24a043e1df",
                runtime_mode="kubernetes",
                endpoints={"8080": "http://compassx-sb-sb-24a043e1df.compassx.svc.cluster.local:8080"},
                ports=[8080],
            )
            self.assertEqual(
                preview_url_for(instance),
                "http://sb-24a043e1df.135.13.180.167.nip.io",
            )
        finally:
            settings.APP_BASE_DOMAIN = previous
            settings.K8S_USE_HTTPS = https

    def test_https_preview_tells_vite_to_use_the_public_socket(self):
        hint = preview_hmr_hint("https://sb-24a043e1df.135.13.180.167.nip.io")
        self.assertIn("VITE_HMR_CLIENT_PORT=443", hint)
        self.assertIn("VITE_HMR_PROTOCOL=wss", hint)

    def test_docker_preview_tells_vite_the_published_port(self):
        hint = preview_hmr_hint("http://localhost:52039")
        self.assertIn("VITE_HMR_CLIENT_PORT=52039", hint)
        self.assertNotIn("wss", hint)

    def test_http_preview_tells_vite_port_80(self):
        hint = preview_hmr_hint("http://sb-24a043e1df.135.13.180.167.nip.io")
        self.assertIn("VITE_HMR_CLIENT_PORT=80", hint)


class GitPushEnvTests(unittest.TestCase):
    def test_github_pat_is_exported_for_the_sandbox_helper(self):
        app = SimpleNamespace(git_repo_url="https://github.com/compassx-platform/FDRE.git")
        with patch("app.agent_runtime.app_target._git_token", return_value="ghp_secret"):
            env = git_push_env(app)
        self.assertEqual(env, {"GIT_TOKEN": "ghp_secret", "GIT_USERNAME": "x-access-token"})

    def test_other_hosts_use_the_oauth2_username(self):
        app = SimpleNamespace(git_repo_url="https://gitlab.example.com/group/app.git")
        with patch("app.agent_runtime.app_target._git_token", return_value="glpat"):
            env = git_push_env(app)
        self.assertEqual(env["GIT_USERNAME"], "oauth2")

    def test_missing_token_exports_nothing(self):
        app = SimpleNamespace(git_repo_url="https://github.com/compassx-platform/FDRE.git")
        with patch("app.agent_runtime.app_target._git_token", return_value=""):
            self.assertEqual(git_push_env(app), {})
        with patch("app.agent_runtime.app_target._git_token", side_effect=ValueError("missing")):
            self.assertEqual(git_push_env(app), {})


class CloneScriptTests(unittest.TestCase):
    def test_replaces_an_empty_git_init_with_the_app_repository(self):
        root = tempfile.mkdtemp(prefix="cx-clone-")
        try:
            source = os.path.join(root, "source")
            workspace = os.path.join(root, "workspace")
            os.makedirs(source)
            os.makedirs(workspace)
            with open(os.path.join(source, "README.md"), "w", encoding="utf-8") as handle:
                handle.write("hello\n")
            subprocess.run(["git", "init", "-b", "main", source], check=True, capture_output=True)
            subprocess.run(["git", "-C", source, "add", "README.md"], check=True, capture_output=True)
            subprocess.run(
                ["git", "-C", source, "-c", "user.email=test@example.com", "-c", "user.name=Test", "commit", "-m", "start"],
                check=True,
                capture_output=True,
            )
            subprocess.run(["git", "init", "-b", "main", workspace], check=True, capture_output=True)
            env = os.environ.copy()
            env.update({
                "CX_GIT_ROOT": workspace,
                "CX_GIT_URL": source,
                "CX_GIT_REF": "main",
                "CX_GIT_TOKEN": "",
            })
            result = subprocess.run(["python", "-c", _CLONE_SCRIPT], capture_output=True, text=True, env=env)
            payload = json.loads(result.stdout.strip().splitlines()[-1])
            self.assertEqual(payload["action"], "cloned")
            self.assertEqual(result.returncode, 0)
            with open(os.path.join(workspace, "README.md"), encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "hello\n")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
