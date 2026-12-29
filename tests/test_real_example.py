import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
REAL = ROOT / "examples" / "real"


class RealExample(unittest.TestCase):
    def test_dry_run_is_offline_and_passes(self):
        environment = dict(os.environ, PYTHONPATH=str(ROOT))
        result = subprocess.run(
            ["bash", str(REAL / "run.sh"), "--dry-run"],
            cwd=ROOT,
            env=environment,
            text=True,
            capture_output=True,
            timeout=30,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("FAILED", output)
        self.assertIn("Diff after the worker", output)
        self.assertIn('encoding="utf-8-sig"', output)
        self.assertIn("OK", output)

    def test_worker_commands_have_safe_flags(self):
        config = tomllib.loads((REAL / "relay.toml").read_text())
        commands = [worker["command"] for worker in config["workers"]]
        for command in commands:
            self.assertFalse(any("dangerously" in argument.lower() for argument in command))
            self.assertFalse(any(argument == "--yolo" for argument in command))
        codex = commands[0]
        self.assertIn("codex", codex)
        self.assertIn("exec", codex)
        self.assertEqual(codex[codex.index("--sandbox") + 1], "workspace-write")

    def test_antigravity_wrapper_passes_the_prompt(self):
        config = (REAL / "relay.toml").read_text()
        with tempfile.TemporaryDirectory() as directory:
            only_agy = Path(directory) / "relay.toml"
            only_agy.write_text("[[workers]]" + config.split("[[workers]]")[2])
            result = subprocess.run(
                ["bash", str(REAL / "run.sh"), "--dry-run"],
                cwd=ROOT,
                env=dict(os.environ, RELAY_CONFIG=str(only_agy)),
                text=True,
                capture_output=True,
                timeout=30,
            )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("Trying antigravity (gemini-4-neon, medium)", output)

    def test_antigravity_wrapper_grants_prompt_paths_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / "work"
            work.mkdir()
            fake = root / "agy"
            fake.write_text("""#!/usr/bin/env python3
import json, sys
settings = sys.argv[sys.argv.index('--settings') + 1]
print(json.dumps(json.loads(settings)))
""")
            fake.chmod(0o700)
            prompt = "Verify with: /tmp/example-check.py"
            result = subprocess.run(
                [str(REAL / "agy-worker.sh"), "model-medium"], cwd=work,
                env=dict(os.environ, PATH=f"{root}:{os.environ['PATH']}"),
                input=prompt, text=True, capture_output=True, timeout=5,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            allow = json.loads(result.stdout)["permissions"]["allow"]
            self.assertIn(f"read_file({work})", allow)
            self.assertIn(f"write_file({work})", allow)
            self.assertIn("read_file(/tmp/example-check.py)", allow)
            self.assertNotIn("read_file(/tmp/unmentioned.py)", allow)
            self.assertNotIn("read_file(/)", allow)

    def test_readme_documents_antigravity_permissions(self):
        readme = (ROOT / "README.md").read_text()
        for token in ("session-only", "read_file", "write_file", "edit_file",
                      "explicit absolute paths", "--dangerously-skip-permissions"):
            self.assertIn(token, readme)

    def test_readme_uses_a_real_csv_step(self):
        readme = (ROOT / "README.md").read_text()
        step = readme.split("--step '", 1)[1].split("'", 1)[0].split("::")[1]
        result = subprocess.run(step.split(), cwd=REAL / "project", capture_output=True,
                                text=True, timeout=5)
        self.assertIn("FAIL: test_bom_header", result.stderr)

    def test_copied_project_ignores_generated_bytecode(self):
        import shutil
        with tempfile.TemporaryDirectory() as directory:
            project = shutil.copytree(REAL / "project", Path(directory) / "project")
            subprocess.run(["git", "init", "-q"], cwd=project, check=True, timeout=5)
            result = subprocess.run(["git", "check-ignore", "tests/__pycache__/test.pyc"],
                                    cwd=project, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 0)
