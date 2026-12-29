from tests.test_cli import CliCase


class Protection(CliCase):
    def test_worker_rewriting_the_check_cannot_get_a_pass(self):
        self.workers("rewrite", "good", probes='protect = ["tests"]')
        (self.cwd / "tests").mkdir()
        (self.cwd / "tests/check").write_text("exit 1")
        task = self.start(verify="sh tests/check", expected=3)
        self.assertEqual(self.calls(), ["rewrite medium"])
        self.assertFalse((self.cwd / "ran").exists())
        self.assertIn("tests/check", task["attempts"][0]["check"])
        self.assertIn("tests/check", self.command("show", task["id"]))

    def test_cli_adds_to_config_and_allows_unchanged_files(self):
        self.workers("good", probes='protect = ["original"]')
        (self.cwd / "original").write_text("dirty")
        self.start("--protect", "other file é", "--protect", "more")
        task = self.start("--protect", "calls", expected=3)
        self.assertIn("calls", task["attempts"][0]["check"])
        self.assertIn("original", (self.cwd / "prompt").read_text())

    def test_reject_absolute_parent_and_symlink_paths(self):
        self.workers("good")
        (self.cwd / "link").symlink_to(self.root)
        for path in ("/tmp", "../outside", "link/file", "."):
            self.command("run", "Finish", "--config", str(self.config),
                         "--verify", "true", "--protect", path, expected=2)
        self.assertFalse((self.cwd / "calls").exists())

    def test_resume_keeps_the_original_baseline(self):
        self.workers("limited")
        task = self.start("--protect", "new", expected=4)
        (self.cwd / "new").touch()
        self.workers("good")
        self.assertIn("new", self.command("resume", task["id"], expected=3))
        self.assertEqual(self.calls(), ["limited medium"])

    def test_check_deleting_a_protected_file_also_stops_the_task(self):
        self.workers("good")
        (self.cwd / "expected").touch()
        task = self.start("--protect", "expected", verify="rm expected", expected=3)
        self.assertIn("expected", task["reason"])
        self.assertEqual(task["status"], "failed")

    def test_bad_protected_path_leaves_no_untracked_worktree(self):
        import subprocess

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.cwd, text=True, timeout=5)

        self.workers("good")
        git("init", "-q")
        (self.cwd / "link").symlink_to("elsewhere")
        git("add", "link")
        git("-c", "user.name=Test", "-c", "user.email=test.invalid", "commit", "-qm", "Start")
        before = git("worktree", "list", "--porcelain")
        self.command("run", "Finish", "--config", str(self.config),
                     "--verify", "true", "--protect", "link", "--worktree", expected=2)
        self.assertEqual(git("worktree", "list", "--porcelain"), before)
        self.assertEqual(git("branch", "--list", "relay/*"), "")
