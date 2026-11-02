import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/serve.py"
spec = importlib.util.spec_from_file_location("serve_script", SCRIPT)
serve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serve)


class PortTests(unittest.TestCase):
    def test_automatic_ports_do_not_conflict(self):
        with serve.bind_local(0) as first, serve.bind_local(0) as second:
            self.assertNotEqual(first.getsockname()[1], second.getsockname()[1])
            self.assertEqual(first.getsockname()[0], "127.0.0.1")

    def test_occupied_port_rejected_without_touching_listener(self):
        with serve.bind_local(0) as listener:
            port = listener.getsockname()[1]
            with self.assertRaises(OSError):
                serve.bind_local(port)
            self.assertEqual(listener.getsockname()[1], port)

    def test_preflight_runs_from_another_directory_without_api(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--check", "--port", "0"],
                cwd=folder,
                env={**os.environ, "PYTHONPATH": ""},
                text=True,
                capture_output=True,
                check=True,
            )
        payload = json.loads(result.stdout)
        self.assertTrue(payload["check_only"])
        self.assertIn("127.0.0.1:", payload["url"])
