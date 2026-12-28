import json

from tests.test_cli import CliCase


class History(CliCase):

    def test_old_snapshot_can_be_listed_inspected_and_resumed(self):
        self.home.mkdir()
        self.workers("good")
        old = dict(id="0123456789ab", status="paused", text="Old task", floor=0,
                   cwd=str(self.cwd), config=str(self.config), verify="test -f done",
                   category="code", difficulty=2, timeout=10, check_timeout=5,
                   steps=[["file", "test -f done"]], progress={"file": {"passed": False}},
                   attempts=[dict(name="first", model="small", provider="local", strength=1,
                                  at=1700000000, result="quota", code=75, before=0, after=0,
                                  effort="low", output="private report", check="")])
        path = self.home / (old["id"] + ".json")
        path.write_text(json.dumps(old))
        listing = self.command("list")
        for field in ("paused", "0/1", "first", "Old task", old["id"]):
            self.assertIn(field, listing)
        self.assertNotIn("private report", listing)
        self.assertIn("2023-11-14", self.command("show", old["id"]))
        self.assertEqual(json.loads(path.read_text()), old)
        self.command("resume", old["id"])
        detail = self.command("show", old["id"])
        for field in ("1/1", "quota", "good", "passed", "Attempts: 2", "file"):
            self.assertIn(field, detail)
        self.assertIn("passed", self.command("list"))

    def test_empty_and_unknown_tasks(self):
        self.assertIn("No tasks", self.command("list"))
        self.command("show", "../invalid", expected=2)
        self.command("show", "0123456789ab", expected=2)

    def test_report_counts_tasks_and_reviews_without_inflating_retries(self):
        self.assertIn("No completed tasks", self.command("report"))
        self.workers("limited", "stuck", "good")
        first = self.start("--category", "csv")
        self.assertEqual(len(first["attempts"]), 4)
        self.workers("good")
        self.command("review", first["id"], "fail")
        self.start("--category", "csv")
        small = self.command("report")
        self.assertNotIn("%", small)
        self.assertNotIn("limited", small)
        self.assertIn("stuck (stuck/stuck) 1 0 1 -", " ".join(small.split()))
        third = self.start("--category", "csv")
        full = " ".join(self.command("report").split())
        for label in ("good (good/good)", "csv", "2"):
            self.assertIn(label + " 3 2 1 66.7%", full)
        self.command("review", third["id"], "invalid")
        self.assertEqual(self.command("report"), small)

    def test_html_report_is_standalone_and_escapes_labels(self):
        self.workers("good")
        self.start("--category", "<script>alert(1)</script>")
        page = self.command("report", "--html")
        self.assertIn("&lt;script&gt;", page)
        self.assertEqual(page.count("<table>"), 3)
        self.assertIn("color-scheme:dark", page)
        for token in ("<script", "src=", "href=", "url(", "@import", "%</td>"):
            self.assertNotIn(token, page)
