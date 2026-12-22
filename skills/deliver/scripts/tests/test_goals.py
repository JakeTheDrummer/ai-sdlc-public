"""Tests for goals.py. Run: python -m unittest discover -s skills/deliver/scripts/tests"""
import csv, importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "goals.py"
spec = importlib.util.spec_from_file_location("deliver_goals", SCRIPT)
goals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(goals)
REPO = "Owner/app"

TWO = """# Ordered: the first goal is worked first.
goals:
  - id: G1
    outcome: A shell   # the first
    done_when: ["#7 closed"]
    status: active
  - id: G2
    outcome: Live view
    epics:
    - 9
    status: paused
wip_limit: 2
budget:
  per_slice_usd: 15
  per_day_usd: 60
"""


class Pure(unittest.TestCase):
    def test_uids_go_in_as_the_first_key_and_are_read_back(self):
        uids = {0: "01JEX4M8Q2T5V7W9Y1Z3A5B7C9", 1: "01JEX4M8Q2W1C3D5F7H9K1M3P5"}
        text = goals.with_uids(TWO, uids)
        self.assertIn("  - uid: 01JEX4M8Q2T5V7W9Y1Z3A5B7C9\n    id: G1\n", text)
        read = goals.read_goals(text)
        self.assertEqual([(g["uid"], g["id"], g["status"]) for g in read],
                         [(uids[0], "G1", "active"), (uids[1], "G2", "paused")])
        self.assertTrue(read[1]["_definition"].startswith("- uid: 01JEX4M8Q2W1C3D5F7H9K1M3P5\n  id: G2"))
        self.assertTrue(read[1]["_definition"].endswith("status: paused"))

    def test_limits_come_out_of_the_goals(self):
        text, taken = goals.without_limits(TWO)
        self.assertNotIn("wip_limit", text)
        self.assertNotIn("per_day_usd", text)
        self.assertEqual([l.split(":")[0].strip() for l in taken if l.strip()],
                         ["wip_limit", "budget", "per_slice_usd", "per_day_usd"])
        self.assertEqual(len(goals.read_goals(text)), 2)

    def test_uids_are_ulids_in_time_order(self):
        a, b = goals.new_uid(), goals.new_uid()
        self.assertRegex(a, goals.UID.pattern)
        self.assertNotEqual(a, b)
        import datetime as dt
        old = goals.new_uid(dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc))
        self.assertLess(old[:10], a[:10])

    def test_a_comment_is_not_a_change_but_a_status_is(self):
        g = goals.read_goals(goals.with_uids(TWO, {0: "01JEX4M8Q2T5V7W9Y1Z3A5B7C9"}))[0]
        prev = {"definition": g["_definition"], "id": "G1", "status": "active", "event": "created"}
        self.assertEqual(goals.change(prev, dict(g, _definition=g["_definition"] + "\n  # a note")), "")
        self.assertEqual(goals.change(prev, dict(g, _definition=g["_definition"].replace("active", "done"),
                                                 status="done")), "done")
        self.assertEqual(goals.change(prev, dict(g, _definition=g["_definition"].replace("A shell", "B"))), "edited")
        self.assertEqual(goals.change(None, g), "created")


class Cli(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        tmp = Path(td.name)
        self.home, self.checkout = tmp / "home", tmp / "checkout"
        self.root = self.home / "Owner" / "app"
        self.gdir = self.root / "goals"
        self.checkout.mkdir()
        self.root.mkdir(parents=True)
        self.env = dict(os.environ, IMPLEMENT_HOME=str(self.home), CLAUDE_CONFIG_DIR=str(tmp / "claude"),
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")

    def goals_py(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(SCRIPT), *args, "--repo", REPO, "--checkout", str(self.checkout)],
                           capture_output=True, text=True, encoding="utf-8", env=self.env)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def history(self):
        path = self.gdir / "history.jsonl"
        return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def usage_row(self, issue, pr, goal, start):
        path = self.root / "usage.csv"
        new = not path.exists()
        with open(path, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["repo", "issue", "slice", "pr", "start", "goal"])
            if new:
                w.writeheader()
            w.writerow({"repo": REPO, "issue": issue, "slice": issue, "pr": pr, "start": start, "goal": goal})

    def test_sync_records_each_change_once_and_refuses_a_reused_label(self):
        self.gdir.mkdir(parents=True)
        path = self.gdir / "goals.yaml"
        path.write_text(goals.without_limits(TWO)[0], encoding="utf-8")
        self.assertIn("G1 created, G2 created", self.goals_py("sync", "--source", "shaping"))
        text = path.read_text(encoding="utf-8")
        uid1, uid2 = (g["uid"] for g in goals.read_goals(text))
        self.assertRegex(uid1, goals.UID.pattern)
        self.assertEqual([(e["id"], e["event"], e["source"]) for e in self.history()],
                         [("G1", "created", "shaping"), ("G2", "created", "shaping")])
        ids = (self.gdir / "ids.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual([l.split("\t")[:2] for l in ids[1:]], [[uid1, "G1"], [uid2, "G2"]])
        self.assertIn("no change", self.goals_py("sync", "--source", "tick"))

        # G1 done (its tickets come from usage.csv), G2 started, a comment added: two events.
        self.usage_row("7", "11", "G1 (a shell)", "2026-12-03T10:00:00Z")
        self.usage_row("8", "", "G2", "2026-12-03T11:00:00Z")
        text = text.replace("status: active", "status: done").replace("status: paused", "status: active")
        path.write_text(text + "# later\n", encoding="utf-8")
        self.assertIn("G1 done, G2 activated", self.goals_py("sync", "--source", "director"))
        done = self.history()[-2]
        self.assertEqual((done["status"], done["tickets"]), ("done", [{"issue": 7, "pr": 11}]))
        self.assertEqual(Path(self.goals_py("where").strip()), path)
        self.assertIn(f"{uid2} G2", self.goals_py("resolve", "G2"))

        # A new goal may not take a recorded label, and a uid may not be stripped.
        before = path.read_text(encoding="utf-8"), len(self.history())
        path.write_text(before[0] + "  - id: G2\n    outcome: Another\n    status: paused\n", encoding="utf-8")
        out = self.goals_py("sync", "--source", "tick", ok=False)
        self.assertIn("two goals have this label", out)
        path.write_text(before[0].replace(f"uid: {uid1}\n    ", ""), encoding="utf-8")
        self.assertIn(f"put back `uid: {uid1}`", self.goals_py("sync", "--source", "tick", ok=False))
        self.assertEqual(len(self.history()), before[1])

        # Removing a goal is recorded; its label stays taken.
        g2_start = before[0].index("  - uid: " + uid2)
        path.write_text(before[0][:g2_start], encoding="utf-8")
        self.assertIn("G2 removed", self.goals_py("sync", "--source", "director"))
        path.write_text(before[0][:g2_start] + "  - id: G2\n    outcome: Reused\n    status: paused\n", encoding="utf-8")
        self.assertIn("is the label of", self.goals_py("sync", "--source", "tick", ok=False))

    @unittest.skipUnless(shutil.which("git"), "git not found")
    def test_backfill_moves_rebuilds_history_and_links_the_ledgers(self):
        git = lambda *a, **kw: subprocess.run(["git", "-C", str(self.checkout), *a], check=True,
                                               capture_output=True, env=dict(self.env, **kw))
        git("init", "-q")
        repo_goals = self.checkout / ".claude" / "product" / "goals.yaml"
        repo_goals.parent.mkdir(parents=True)
        repo_goals.write_text(TWO.replace("  - id: G2\n    outcome: Live view\n    epics:\n    - 9\n    status: paused\n", ""),
                              encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "shape G1", GIT_AUTHOR_DATE="2026-12-03T17:59:53Z", GIT_COMMITTER_DATE="2026-12-03T17:59:53Z")
        repo_goals.write_text(TWO.replace("status: active", "status: done").replace("status: paused", "status: active"),
                              encoding="utf-8")
        git("commit", "-qam", "G1 done", GIT_AUTHOR_DATE="2026-12-04T08:46:28Z", GIT_COMMITTER_DATE="2026-12-04T08:46:28Z")

        self.usage_row("7", "11", "G1 (a shell)", "2026-12-03T18:00:00Z")
        (self.root / "events.jsonl").write_text(
            '{"ts":"2026-12-03T18:00:00Z","repo":"Owner/app","issue":7,"type":"stage","goal":"G1 (a shell)"}\n'
            '{"ts":"2026-12-03T18:01:00Z","repo":"Owner/app","issue":7,"type":"stage"}\n'
            '{"ts":"2026-12-03T18:02:00Z","repo":"Owner/app","issue":7,"type":"stage","goal":"G9"}\n', encoding="utf-8")
        (self.root / "7").mkdir()
        (self.root / "7" / "run.md").write_text("# #7\n\n## State\n- Goal: G1 (a shell)\n- Lane: 1\n", encoding="utf-8")
        (self.root / "deliver").mkdir()
        (self.root / "deliver" / "director-sessions.tsv").write_text(
            "# ts\tsession\tgoal\n2026-12-03T18:00:00Z\tabc\tG1\n2026-12-03T18:00:00Z\tdef\t\n", encoding="utf-8")

        out = self.goals_py("backfill")
        self.assertIn("plan only", out)
        self.assertIn("2026-12-03T17:59:53Z G1 created [git ", out)
        self.assertIn("2026-12-04T08:46:28Z G1 done [git ", out)
        self.assertIn("G2 created [git ", out)
        self.assertIn("not matched (left blank): events.jsonl: G9", out)
        self.assertFalse(self.gdir.exists())
        self.assertNotIn("goal_uid", (self.root / "usage.csv").read_text(encoding="utf-8"))

        out = self.goals_py("backfill", "--apply")
        self.assertIn("delete .claude/product/goals.yaml", out)
        self.assertIn("wip_limit: 2", out)
        moved = (self.gdir / "goals.yaml").read_text(encoding="utf-8")
        self.assertNotIn("wip_limit", moved)
        read = goals.read_goals(moved)
        uid1, uid2 = read[0]["uid"], read[1]["uid"]
        self.assertEqual(uid1[:10], goals.new_uid(goals.dt.datetime(2026, 12, 3, 17, 59, 53, tzinfo=goals.dt.timezone.utc))[:10])
        h = self.history()
        self.assertEqual([(e["id"], e["event"]) for e in h],
                         [("G1", "created"), ("G1", "done"), ("G2", "created"), ("G1", "imported"), ("G2", "imported")])
        self.assertEqual(h[1]["tickets"], [{"issue": 7, "pr": 11}])
        self.assertEqual({e["uid"] for e in h if e["id"] == "G1"}, {uid1})

        with open(self.root / "usage.csv", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual((rows[0]["goal"], rows[0]["goal_uid"]), ("G1 (a shell)", uid1))
        events = (self.root / "events.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertTrue(events[0].endswith(f',"goal_uid":"{uid1}"}}'))
        self.assertNotIn("goal_uid", events[1] + events[2])
        self.assertIn(f"- Goal: G1 (a shell)\n- Goal uid: {uid1}\n", (self.root / "7" / "run.md").read_text(encoding="utf-8"))
        sessions = (self.root / "deliver" / "director-sessions.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(sessions, ["# ts\tsession\tgoal\tgoal_uid", f"2026-12-03T18:00:00Z\tabc\tG1\t{uid1}",
                                    "2026-12-03T18:00:00Z\tdef\t\t"])
        backups = [p for p in self.gdir.iterdir() if p.name.startswith("backup-")]
        self.assertEqual(len(backups), 1)
        self.assertTrue((backups[0] / "usage.csv").is_file())
        self.assertNotIn("goal_uid", (backups[0] / "usage.csv").read_text(encoding="utf-8"))

        # Run again: nothing to change; sync agrees; the old repo file is no longer read.
        self.assertIn("nothing to change", self.goals_py("backfill", "--apply"))
        self.assertIn("no change", self.goals_py("sync", "--source", "tick"))
        self.assertEqual(Path(self.goals_py("where").strip()), self.gdir / "goals.yaml")


if __name__ == "__main__":
    unittest.main()
