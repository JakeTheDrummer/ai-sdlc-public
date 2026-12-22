"""Two goals delivered side by side: each lane records its goal, and one goal's /deliver next,
the director's plan and the counts never contend with the other's lanes.
Run: python -m unittest discover -s skills/deliver/scripts/tests"""
import csv, importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = HERE.parent / "state.py"
GOALS = HERE.parent / "goals.py"
spec = importlib.util.spec_from_file_location(
    "schema_check", HERE.parents[2] / "implement" / "scripts" / "tests" / "schema_check.py")
schema_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(schema_check)
SCHEMA = json.loads((HERE.parents[1] / "schema" / "state.schema.json").read_text(encoding="utf-8"))
REPO = "Owner/app"
G3, G5 = "01JEX4M8Q2T5V7W9Y1Z3A5B7C3", "01JEX4M8Q2T5V7W9Y1Z3A5B7C5"
GOALS_YAML = f"""goals:
  - uid: {G3}
    id: G3
    outcome: Export invoices
    epics: [300]
    status: active
  - uid: 01JEX4M8Q2T5V7W9Y1Z3A5B7C4
    id: G4
    outcome: Later
    status: paused
  - uid: {G5}
    id: G5
    outcome: The admin's web app
    epics: [565]
    slots: [2]
    status: active
"""


class SideBySide(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = Path(td.name)
        self.root = self.home / "Owner" / "app"
        self.deliver = self.root / "deliver"
        g = self.root / "goals"
        g.mkdir(parents=True)
        (g / "goals.yaml").write_text(GOALS_YAML, encoding="utf-8")
        (g / "ids.tsv").write_text(f"# uid\tid\tcreated\n{G3}\tG3\t2026-12-01\n{G5}\tG5\t2026-12-10\n",
                                   encoding="utf-8")

    # ---- helpers ----
    def call(self, script, *args, code=0):
        p = subprocess.run([sys.executable, str(script), *args, "--repo", REPO], capture_output=True, text=True,
                           encoding="utf-8", env=dict(os.environ, IMPLEMENT_HOME=str(self.home)))
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def state(self, *args, code=0):
        out = self.call(STATE, *args, code=code)
        if code == 0 and args[0] not in ("lanes", "busy", "plan"):
            self.assertEqual(schema_check.validate(self.doc(), SCHEMA), [])
        return out

    def doc(self):
        return json.loads((self.deliver / "state.json").read_text(encoding="utf-8"))

    def md(self):
        return (self.deliver / "state.md").read_text(encoding="utf-8")

    def lanes_csv(self):
        with open(self.deliver / "lanes.csv", encoding="utf-8", newline="") as f:
            return {r["issue"]: r for r in csv.DictReader(f)}

    def two_goals_running(self):
        """G3 driven by the director, G5 by /deliver next and pinned to slot 2; one lane of each,
        running in different sessions."""
        self.state("now", "--goal", "G3")
        self.state("now", "--add-goal", "G5", "--by", "next")
        self.state("lane", "--issue", "301", "--goal", "G3", "--lane", "1", "--status", "running",
                   "--session", "local_a", "--name", "Lane 1 · #301")
        self.state("lane", "--issue", "566", "--goal", "G5", "--lane", "2", "--status", "running",
                   "--session", "local_b", "--name", "next")

    # ---- tests ----
    def test_now_lists_every_goal_with_who_picks_and_its_pins(self):
        self.state("now", "--goal", "G3")
        self.assertIn("- Goal: G3 — Export invoices\n", self.md())
        self.state("now", "--add-goal", "G5", "--by", "next")
        self.assertIn("- Goals: G3 — Export invoices · G5 — The admin's web app (next; slot 2)\n", self.md())
        self.assertNotIn("- Goal:", self.md())
        doc = self.doc()
        self.assertEqual(doc["goals"], [{"label": "G3", "uid": G3, "slots": [], "by": "director"},
                                        {"label": "G5", "uid": G5, "slots": [2], "by": "next"}])
        self.assertEqual(doc["goal"], {"label": "G3", "uid": G3})   # the first, for one-goal readers
        # Added out of order, they still follow the goals file's order (its priority).
        self.state("now", "--goal", "G5", "--by", "next")
        self.state("now", "--add-goal", "G3")
        self.assertEqual([g["label"] for g in self.doc()["goals"]], ["G3", "G5"])
        self.assertEqual(self.doc()["goals"][1]["by"], "next")   # adding another keeps G5's driver
        self.state("now", "--drop-goal", "G3")
        self.assertIn("- Goal: G5 — The admin's web app (next; slot 2)\n", self.md())
        self.assertEqual(self.doc()["goal"], {"label": "G5", "uid": G5})
        self.state("now", "--goal", "none")
        self.assertEqual((self.doc()["goals"], self.doc()["goal"]), ([], None))
        for bad in (["--by", "next"], ["--add-goal", "two words"], ["--goal", "none", "--add-goal", "G3"],
                    ["--add-goal", "G3", "--by", "nobody"]):
            self.state("now", *bad, code=1)

    def test_each_lane_records_its_goal(self):
        self.two_goals_running()
        md = self.md()
        self.assertIn("| Lane | Goal | Issue |", md)
        self.assertRegex(md, r"\| 1 \| G3 \| #301 \|")
        self.assertRegex(md, r"\| 2 \| G5 \| #566 \|")
        rows = self.lanes_csv()
        self.assertEqual((rows["301"]["goal"], rows["301"]["goal_uid"]), ("G3", G3))
        self.assertEqual((rows["566"]["goal"], rows["566"]["goal_uid"], rows["566"]["slot"]), ("G5", G5, "2"))
        # A new lane must name its goal when several are delivered; a running lane keeps its own.
        out = self.state("lane", "--issue", "302", "--lane", "3", "--status", "running", code=1)
        self.assertIn("several goals are being delivered (G3, G5): pass --goal", out)
        out = self.state("lane", "--issue", "301", "--goal", "G5", code=1)
        self.assertIn("#301 is G3's lane (running)", out)
        self.state("lane", "--issue", "301", "--status", "parked", "--on", "D-301-1")   # no --goal: it stays G3
        self.assertEqual(self.lanes_csv()["301"]["goal"], "G3")
        # With one goal, a new lane takes it without being told.
        self.state("now", "--goal", "G3")
        self.state("lane", "--issue", "303", "--lane", "3", "--status", "running")
        self.assertEqual(self.lanes_csv()["303"]["goal"], "G3")

    def test_next_for_one_goal_ignores_the_other_goals_lanes(self):
        self.two_goals_running()
        # G5's own next session (slot 2) is free: G3's lane runs in another session and slot.
        out = self.state("busy", "--goal", "G5", "--slot", "2", "--session", "local_b")
        self.assertTrue(out.startswith("free"), out)
        # G3's next session (slot 1, the one G3's lane runs in) is free too.
        self.state("busy", "--goal", "G3", "--slot", "1", "--session", "local_a")
        # A second session picking G5 meets G5's running lane.
        out = self.state("busy", "--goal", "G5", "--slot", "2", "--session", "local_c", code=3)
        self.assertIn("G5's lane 2 (#566) is running in session local_b", out)
        # G3 picked in slot 2: pinned to G5 and held by G5's lane.
        out = self.state("busy", "--goal", "G3", "--slot", "2", "--session", "local_a", code=3)
        self.assertIn("slot 2 is pinned to G5", out)
        self.assertIn("slot 2 is held by G5's lane 2 (#566)", out)
        # G5 outside its pinned slot.
        out = self.state("busy", "--goal", "G5", "--slot", "3", "--session", "local_b", code=3)
        self.assertIn("G5 is pinned to slot 2; this session is slot 3", out)

    def test_a_director_tick_holds_only_the_goals_it_delivers(self):
        self.two_goals_running()
        self.state("now", "--tick")
        out = self.state("busy", "--goal", "G3", "--slot", "1", "--session", "local_a", code=3)
        self.assertIn("the director delivers G3", out)
        out = self.state("busy", "--goal", "G5", "--slot", "2", "--session", "local_b")
        self.assertTrue(out.startswith("free"), out)

    def test_the_directors_plan_shares_slots_and_wip_across_goals(self):
        self.two_goals_running()
        self.state("now", "--add-goal", "G5", "--by", "director")   # now the director delivers both
        out = self.state("plan", "--slots", "4", "--wip", "3")
        self.assertIn("room: 1 (3 lanes at most across every goal, 2 running; free slots: 3, 4)", out)
        self.assertIn("G3: may use slot 3, 4", out)
        self.assertIn("G5: no free slot it may use (pinned to slot 2)", out)
        out = self.state("plan", "--slots", "4", "--wip", "4", "--ready", "G3=5", "--ready", "G5=1")
        self.assertIn("G3: may use slot 3, 4; dispatch 2 on slot 3, 4", out)
        self.assertIn("G5: no free slot it may use (pinned to slot 2); dispatch 0", out)
        # G5's lane done: its pinned slot is free for G5 only.
        self.state("lane", "--issue", "566", "--status", "done", "--pr", "590")
        out = self.state("plan", "--slots", "3", "--wip", "3", "--ready", "G3=5", "--ready", "G5=1")
        self.assertIn("room: 2", out)
        self.assertIn("G3: may use slot 3; dispatch 1 on slot 3", out)
        self.assertIn("G5: may use slot 2 (pinned to slot 2); dispatch 1 on slot 2", out)
        # A goal /deliver next picks gets nothing from the director.
        self.state("now", "--add-goal", "G5", "--by", "next")
        out = self.state("plan", "--slots", "3", "--ready", "G5=1")
        self.assertIn("G5: picked by /deliver next; the director dispatches none of it (pinned to slot 2)", out)

    def test_lanes_and_counts_per_goal(self):
        self.two_goals_running()
        self.state("lane", "--issue", "302", "--goal", "G3", "--lane", "3", "--status", "waiting-merge", "--pr", "310")
        out = self.state("lanes", "--by-goal")
        self.assertEqual(out.splitlines(), ["G3\t1 running, 1 waiting-merge", "G5\t1 running"])
        out = self.state("lanes", "--goal", "G5")
        self.assertEqual(len(out.splitlines()), 2)
        self.assertTrue(out.splitlines()[1].startswith("G5\t2\t2\t566\t"), out)
        out = self.state("lanes", "--status", "running")
        self.assertEqual([l.split("\t")[3] for l in out.splitlines()[1:]], ["301", "566"])

    def test_a_lane_from_before_goals_ran_side_by_side(self):
        """A row with no goal: its run.md's Goal line, else the first goal being delivered."""
        self.deliver.mkdir(parents=True)
        (self.deliver / "state.md").write_text(
            "# Delivery — Owner/app\n\n## Now\n- Goal: G3 — Export invoices\n- Last tick: none\n\n## Lanes\n"
            "| Lane | Issue | Slice | Session | Stage | Status | Since | PR |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n"
            "| 1 | #301 | 301 | next local_a | build | running | 2026-12-10T08:00Z | |\n"
            "| 2 | #566 | 566 | next local_b | build | running | 2026-12-10T08:30Z | |\n\n## Log\n", encoding="utf-8")
        run = self.root / "566"
        run.mkdir()
        (run / "run.md").write_text("# #566\n\n## State\n- Goal: G5\n- Goal uid: x\n", encoding="utf-8")
        out = self.state("lanes")
        self.assertIn("G3\t1\t1\t301\t", out)
        self.assertIn("G5\t2\t2\t566\t", out)
        out = self.state("busy", "--goal", "G5", "--session", "local_z", code=3)
        self.assertIn("G5's lane 2 (#566)", out)
        self.assertNotIn("#301", out)
        # The old state.md gives state.json one goal, picked by the director.
        self.state("log", "first write")
        self.assertEqual(self.doc()["goals"], [{"label": "G3", "uid": G3, "slots": [], "by": "director"}])

    def test_a_goals_line_is_read_back_when_state_json_is_missing(self):
        self.state("now", "--goal", "G3")
        self.state("now", "--add-goal", "G5", "--by", "next")
        before = self.doc()["goals"]
        (self.deliver / "state.json").unlink()
        self.state("log", "rebuilt")
        self.assertEqual(self.doc()["goals"], before)

    def test_goals_py_lists_the_active_goals_with_their_pins(self):
        out = self.call(GOALS, "active", "--checkout", str(self.home))
        self.assertEqual(out.splitlines(), [
            "label\tuid\tslots\tepics\toutcome",
            f"G3\t{G3}\t\t#300\tExport invoices",
            f"G5\t{G5}\t2\t#565\tThe admin's web app",
        ])
        (self.root / "goals" / "goals.yaml").write_text(GOALS_YAML.replace("epics: [300]", "epics: [300]\n    slots: [2]"),
                                                       encoding="utf-8")
        out = self.call(GOALS, "active", "--checkout", str(self.home))
        self.assertIn("G5 and G3 are both pinned to slot 2", out)

    def test_the_dashboard_counts_each_goals_lanes(self):
        spec = importlib.util.spec_from_file_location("deliver_dashboard", HERE.parent / "dashboard.py")
        dashboard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dashboard)
        goals = dashboard.read_goals(GOALS_YAML)
        lanes = [{"goal": "G3", "status": "running"}, {"goal": "G3", "status": "done"},
                 {"goal": "G5", "status": "parked"}, {"goal": "G5", "status": "waiting-merge"}]
        rows = dashboard.goal_rows(REPO, goals, [], {}, lambda repo, n: False, lanes=lanes)
        got = {r["id"]: (r["lanes_running"], r["lanes_parked"], r["lanes_waiting"], r["lanes_done"]) for r in rows}
        self.assertEqual(got, {"G3": ("1", "0", "0", "1"), "G4": ("0", "0", "0", "0"), "G5": ("0", "1", "1", "0")})
        old = [dict(r, updated="2020-01-01T00:00:00Z") for r in rows]
        lanes[0]["status"] = "done"   # counts move; the goal itself did not change
        again = dashboard.goal_rows(REPO, goals, old, {}, lambda repo, n: False, lanes=lanes)
        self.assertEqual({r["updated"] for r in again}, {"2020-01-01T00:00:00Z"})
        self.assertEqual(again[0]["lanes_done"], "2")
        self.assertEqual(list(dashboard.GOAL_FIELDS[-4:]), ["lanes_running", "lanes_parked", "lanes_waiting", "lanes_done"])


if __name__ == "__main__":
    unittest.main()
