import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.drivers.pip_install import pip_install


class PipInstallCommandTest(unittest.TestCase):
    def test_installs_from_the_mirror_before_pypi(self):
        command = pip_install("-r requirements.txt")
        self.assertIn("precedence ::ffff:0:0/96  100", command)
        mirror = command.index("--index-url https://mirrors.aliyun.com/pypi/simple/ -r requirements.txt")
        pypi = command.index("pip install --no-cache-dir --timeout 20 --retries 1 -r requirements.txt")
        self.assertLess(mirror, pypi)
        self.assertFalse(command.endswith("|| true)"))

    def test_optional_install_does_not_stop_startup(self):
        command = pip_install("uvicorn fastapi", tolerate_failure=True)
        self.assertTrue(command.startswith("("))
        self.assertTrue(command.endswith(" || true)"))
