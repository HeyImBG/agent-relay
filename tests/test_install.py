import subprocess
import sys
import tomllib

from tests.test_cli import CliCase, ROOT


class EntryPoint(CliCase):
    def test_console_entry_point_handles_errors_and_keeps_state_private(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        module, name = project["scripts"]["relay"].split(":")
        entry = [sys.executable, "-c", f"from {module} import {name}; raise SystemExit({name}())"]
        self.workers("good")
        for args, code in [(["show", "bad"], 2),
                           (["run", "Finish", "--config", str(self.config), "--verify", "true"], 0)]:
            proc = subprocess.run(entry + args, cwd=self.cwd, env=self.env, umask=0,
                                  capture_output=True, text=True, timeout=5)
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
        path = next(self.home.glob("*.json"))
        self.assertEqual(path.stat().st_mode & 0o077, 0)
