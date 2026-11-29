import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.drivers.pip_install import pip_install


class PipInstallCommandTest(unittest.TestCase):
    def test_prefers_ipv4_and_waits_longer_than_the_default_timeout(self):
        command = pip_install("-r requirements.txt")
        self.assertIn("precedence ::ffff:0:0/96  100", command)
        self.assertIn("pip install --no-cache-dir --timeout 20 --retries 1 -r requirements.txt", command)
        self.assertIn("--index-url https://mirrors.aliyun.com/pypi/simple/ -r requirements.txt", command)
        self.assertFalse(command.endswith("|| true)"))

    def test_optional_install_does_not_stop_startup(self):
        command = pip_install("uvicorn fastapi", tolerate_failure=True)
        self.assertTrue(command.startswith("("))
        self.assertTrue(command.endswith(" || true)"))
