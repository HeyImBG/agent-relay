import time
import unittest
from unittest.mock import patch

from relay import codex_quota, process, selection


def worker(name, strength):
    return dict(name=name, model=name, provider=name, strength=strength,
                prior=[0.8, 0.8, 0.5, 0.5] if strength == 1 else [0.5, 0.7, 0.8, 0.9])


class Selection(unittest.TestCase):
    def setUp(self):
        self.small = worker("small", 1)
        self.large = worker("large", 2)
        self.task = dict(category="code", difficulty=2, floor=0)
        self.config = dict(workers=[self.small, self.large])

    def choose(self):
        with patch.object(selection.state, "history", return_value=[]):
            return selection.choose(self.task, self.config, set())

    def test_difficulty_and_floor(self):
        self.assertEqual(self.choose(), self.small)
        self.task["difficulty"] = 4
        self.assertEqual(self.choose(), self.large)
        self.task.update(difficulty=1, floor=1)
        self.assertEqual(self.choose(), self.large)

    def test_quota_threshold_and_fallback(self):
        self.config["quota"] = {"small": ["probe"], "large": ["probe"]}
        with patch.object(selection, "quota", side_effect=[2, 1, 5, 1, 5, 90, None, 1]):
            self.assertIsNone(self.choose())
            self.assertEqual(self.choose(), self.small)
            self.assertEqual(self.choose(), self.large)
            self.assertEqual(self.choose(), self.small)

    def test_category_model_and_recency(self):
        row = dict(self.small, result="failed", at=time.time())
        past = [dict(self.task, attempts=[row])]
        def score():
            return selection.score(self.small, self.task, past)
        same = score()
        past[0]["category"] = "docs"
        self.assertGreater(score(), same)
        row["at"] -= 365 * 86400
        self.assertGreater(score(), 0.79)
        row["result"] = "quota"
        self.assertEqual(score(), 0.8)
        row.update(result="failed", model="old")
        self.assertEqual(score(), 0.8)

    def test_reused_pid_is_ignored(self):
        with patch.object(process, "identity", return_value=["boot", "new"]), \
                patch.object(process, "kill_group") as kill:
            process.recover({"group": {"pid": 42, "identity": ["boot", "old"]}})
            kill.assert_not_called()

    def test_codex_windows(self):
        def window(minutes, used):
            return dict(windowDurationMins=minutes, usedPercent=used, resetsAt=time.time() + 60)
        limits = dict(primary=window(300, 41), secondary=window(10080, 90))
        self.assertEqual(codex_quota.remaining(dict(rateLimits=limits)), 10)
        for key, value in [("usedPercent", 101), ("windowDurationMins", 1), ("resetsAt", 0)]:
            limits["primary"] = dict(window(300, 10), **{key: value})
            self.assertIsNone(codex_quota.remaining(dict(rateLimits=limits)))

    def test_git_commands_have_a_deadline(self):
        from relay import workspace
        with patch.object(workspace.subprocess, "run") as run:
            workspace.git(".", "status")
        self.assertGreater(run.call_args.kwargs.get("timeout", 0), 0)
