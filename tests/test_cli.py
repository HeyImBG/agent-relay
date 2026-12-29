import json
import os
import select
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
FAKE = str(ROOT / "tests" / "fake.py")
CLI = [sys.executable, "-m", "relay"]


class CliCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cwd = self.root / "work"
        self.cwd.mkdir()
        self.home = self.root / "state"
        self.env = dict(os.environ, RELAY_HOME=str(self.home), PYTHONPATH=str(ROOT))
        self.config = self.root / "relay.toml"

    def workers(self, *models, probes=""):
        rows = [probes]
        for index, model in enumerate(models):
            rows.append(f"""
[[workers]]
name = "{model}"
provider = "{model.split('-')[0]}"
model = "{model}"
command = {json.dumps([sys.executable, FAKE, "{model}", "{effort}"])}
efforts = ["low", "medium", "high", "high"]
strength = {index + 1}
prior = [0.8, {0.8 - index * 0.05}, 0.5, 0.5]
""")
        self.config.write_text("\n".join(rows))

    def command(self, *args, expected=0):
        proc = subprocess.run([*CLI, *args], cwd=self.cwd, env=self.env, text=True,
                              capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout

    def start(self, *args, expected=0, verify="test -f done"):
        output = self.command("run", "Finish", "--config", str(self.config),
                              "--verify", verify, *args, expected=expected)
        return self.snapshot(output.splitlines()[0].split()[1])

    def snapshot(self, task_id):
        return json.loads((self.home / (task_id + ".json")).read_text())

    def calls(self):
        return (self.cwd / "calls").read_text().splitlines()


class Flow(CliCase):
    def test_bad_config_does_not_start_a_worker(self):
        self.config.write_text("workers = [1]")
        self.command("run", "Finish", "--config", str(self.config), "--verify", "true", expected=2)
        self.assertFalse(self.home.exists())

    def test_codex_probe_uses_fake_server(self):
        self.workers("first", "second", probes='[quota]\nfirst="codex"')
        server = self.root / "codex"
        server.write_text("#!" + sys.executable + """
import json, sys, time
for line in sys.stdin:
    if json.loads(line)["method"] == "account/rateLimits/read":
        windows = {key: dict(windowDurationMins=minutes, usedPercent=100, resetsAt=time.time()+60)
                   for key, minutes in [("primary", 300), ("secondary", 10080)]}
        print(json.dumps(dict(id=2, result=dict(rateLimits=windows))), flush=True)
        break
""")
        server.chmod(0o700)
        self.env["PATH"] = str(self.root)
        self.start()
        self.assertEqual(self.calls(), ["second medium"])

    def test_demo(self):
        proc = subprocess.run([ROOT / "demo.sh"], capture_output=True, text=True,
                              timeout=15, check=True)
        self.assertIn("quota (1/2 steps)", proc.stdout)
        self.assertIn("passed (2/2 steps)", proc.stdout)

    def test_no_progress_escalates_and_worker_claim_is_ignored(self):
        self.workers("stuck", "good")
        task = self.start("--step", "file::test -f done", verify="true")
        self.assertEqual(self.calls(), ["stuck medium", "good medium"])
        self.assertEqual(task["status"], "passed")
        self.assertIn("file (test -f done) failed", (self.cwd / "prompt").read_text())

    def test_permission_denial_is_unavailable_and_escalates(self):
        self.workers("denied", "good")
        task = self.start()
        self.assertEqual(self.calls(), ["denied medium", "good medium"])
        self.assertEqual(task["attempts"][0]["result"], "unavailable")
        self.assertIn("permission", task["attempts"][0]["output"])
        self.assertEqual(task["status"], "passed")

    def test_finished_work_passes_despite_permission_denial(self):
        self.workers("denied-done", "good")
        task = self.start()
        self.assertEqual(self.calls(), ["denied-done medium"])
        self.assertEqual(task["status"], "passed")

    def test_progress_earns_retry(self):
        self.workers("partial", "backup")
        self.start("--step", "title::test -f title", "--step", "body::test -f done")
        self.assertEqual(self.calls(), ["partial medium"] * 2)

    def test_retry_limit_and_failure_review(self):
        self.workers("stuck")
        task = self.start(expected=3)
        self.assertEqual(len(task["attempts"]), 2)
        self.command("review", task["id"], "pass", expected=2)
        self.command("review", task["id"], "invalid")

    def test_handover_skips_provider_even_with_weak_verification(self):
        self.workers("limited", "limited-plus", "good")
        self.start(verify="true")
        self.assertEqual(self.calls(), ["limited medium", "good medium"])
        self.assertIn("Saved the title", (self.cwd / "prompt").read_text())

    def test_pause_resume_and_unknown_quota(self):
        self.workers("limited")
        task = self.start(expected=4)
        self.workers("limited", "good", probes='[quota]\nlimited=["echo","0"]\ngood=["echo","?"]')
        self.command("resume", task["id"])
        self.assertEqual(self.calls(), ["limited medium", "good medium"])
        self.assertEqual(self.snapshot(task["id"])["status"], "passed")

    def test_review_affects_next_selection_and_last_verdict_wins(self):
        self.workers("first", "second")
        task = self.start()
        self.command("review", task["id"], "fail")
        self.start()
        self.command("review", task["id"], "pass")
        self.start()
        self.assertEqual(self.calls(), ["first medium", "second medium", "first medium"])

    def test_worktree_keeps_main_clean(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.cwd, text=True, timeout=5).strip()
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Test")
        git("config", "user.email", "test.invalid")
        git("commit", "-qm", "Start", "--allow-empty")
        (self.cwd / "local").write_text("unfinished")
        git("add", "local")
        (self.cwd / "local").write_text("newer")
        original = git("status", "--porcelain")
        self.workers("limited", "good")
        task = self.start("--worktree")
        self.assertEqual(git("status", "--porcelain"), original)
        self.assertEqual((self.cwd / "local").read_text(), "newer")
        self.assertIn("title", git("show", task["branch"] + ":prompt"))
        self.assertFalse(Path(task["cwd"]).exists())

    def assert_child_stopped(self):
        child = (self.cwd / "child").read_text()
        for _ in range(100):
            try:
                status = Path(f"/proc/{child}/stat").read_text()
            except FileNotFoundError:
                return
            if status.split()[2] == "Z":
                return
            time.sleep(0.02)
        self.fail("worker descendant is still running")

    def test_timeout_kills_process_group(self):
        self.workers("slow")
        task = self.start("--timeout", "1", "--step", "file::test -f done", expected=3)
        self.assertEqual(task["attempts"][0]["result"], "timeout")
        self.assert_child_stopped()

    def test_kill_nine_and_resume(self):
        self.workers("interrupted")
        proc = subprocess.Popen([*CLI, "run", "Finish", "--verify", "test -f done",
                                 "--config", str(self.config)], cwd=self.cwd, env=self.env,
                                stdout=subprocess.PIPE, text=True)
        with proc:
            try:
                self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
                task_id = proc.stdout.readline().split()[1]
                for _ in range(200):
                    if (self.cwd / "child").exists():
                        break
                    time.sleep(0.02)
                self.assertTrue((self.cwd / "child").exists())
                self.command("resume", task_id, expected=2)
            finally:
                proc.kill()
        self.assertEqual(proc.returncode, -9)
        self.assert_child_stopped()
        self.command("resume", task_id)
        self.assertIn("interrupted", (self.cwd / "prompt").read_text())
        self.assertEqual(self.snapshot(task_id)["status"], "passed")
        self.command("resume", task_id, expected=2)

    def test_worker_killed_mid_edit_cannot_pass_a_weak_check(self):
        self.workers("killed", "good")
        task = self.start("--step", "check::true")
        self.assertEqual(self.calls(), ["killed medium", "good medium"])
        self.assertEqual(task["attempts"][0]["result"], "killed")

    def test_oversized_probe_is_unknown_even_with_numeric_tail(self):
        self.workers("good", probes="""[quota]
good = ["sh", "-c", "printf 'oops%4000d' 0"]""")
        self.start()

    def test_malformed_worker_settings_fail_before_setup(self):
        for setting in ('name = "   "', 'command = ["bad\\u0000arg"]', '', 'model = 42'):
            with self.subTest(setting=setting):
                self.workers("good")
                config = self.config.read_text()
                key = setting.partition(" ")[0] or "provider"
                line = next(s for s in config.splitlines() if s.startswith(key + " ="))
                self.config.write_text(config.replace(line, setting))
                self.command("run", "Finish", "--config", str(self.config),
                             "--verify", "true", expected=2)
                self.assertFalse(self.home.exists())

    def test_broken_history_does_not_block_other_tasks(self):
        self.workers("good")
        self.home.mkdir()
        for i, contents in enumerate(("{", '{"status":"passed"}', "null", "[" * 5000)):
            path = self.home / f"{i:012d}.json"
            path.write_text(contents)
            with self.subTest(contents=contents[:30]):
                self.start()
                self.command("resume", path.stem, expected=2)
                self.assertEqual(path.read_text(), contents)
            path.unlink()

    def test_hanging_check_and_large_output(self):
        self.workers("verbose")
        task = self.start("--check-timeout", "1", "--step", "pending::false",
                          verify="sleep 30", expected=3)
        row = task["attempts"][0]
        self.assertEqual(row["check"], "check timed out")
        self.assertTrue(row["output"].endswith("last line"))
        self.assertLess(len(row["output"]), 3100)

    def test_shared_home_in_two_non_git_directories(self):
        self.workers("good")
        self.home = self.root / "shared state é"
        self.env["RELAY_HOME"] = str(self.home)
        other = self.root / "another project λ"
        other.mkdir()
        args = [*CLI, "run", "Finish", "--config", str(self.config), "--verify", "test -f done"]
        with subprocess.Popen(args, cwd=other, env=self.env, stdout=subprocess.PIPE,
                              text=True) as concurrent:
            try:
                first = self.start()
                output, _ = concurrent.communicate(timeout=10)
            finally:
                if concurrent.poll() is None:
                    concurrent.kill()
        second = self.snapshot(output.split()[1])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["status"], "passed")
        self.assertEqual(second["cwd"], str(other))
        self.command(*args[3:], "--worktree", expected=2)

    def test_log_excerpt_uses_file_size_after_worker_rewinds_stdout(self):
        self.workers("rewind")
        output = self.start()["attempts"][0]["output"]
        self.assertLess(len(output), 3100)
        self.assertTrue(output.endswith("end"))

    def test_hanging_probe_times_out_and_worker_stays_eligible(self):
        self.workers("good", probes='[quota]\ngood = ["sleep", "30"]')
        self.start()
        self.assertEqual(self.calls(), ["good medium"])
