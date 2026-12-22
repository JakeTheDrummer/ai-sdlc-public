"""Tests for state.py. Run: python -m unittest discover -s skills/deliver/scripts/tests"""
import csv, importlib.util, json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "state.py"
spec = importlib.util.spec_from_file_location(
    "schema_check", HERE.parents[2] / "implement" / "scripts" / "tests" / "schema_check.py")
schema_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(schema_check)
SCHEMA = json.loads((HERE.parents[1] / "schema" / "state.schema.json").read_text(encoding="utf-8"))
REPO = "Owner/app"
TIME = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
HEADER = "repo,lane,slot,issue,slice,stage,status,since,session,pr,model,model_reason,goal,goal_uid,page"

# As a running director's files look: Model last, fuller words in state.md than in lanes.csv.
STATE = """# Delivery — Owner/app

## Now
- Goal: G1 — the shell
- Auto-merge: on          <!-- on | paused -->
- Last tick: 2026-01-01T09:00Z

## Waves
1. #71 (done)

## Lanes
| Lane | Issue | Slice | Session | Stage | Status | Since | PR | Model |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | #71 | 71 | lane-1-71 local_aaa | merged | done | 2026-01-01T08:00Z | #76 | |
| 1 | #73 | 73 | heartbeat local_bbb | plan | running | 2026-01-01T09:00Z | | opus (API contract; from the next turn) |

## Log
- 2026-01-01T08:00Z dispatch #71
  continued on a second line
"""
LANES = f"""{HEADER}
{REPO},1,1,71,71,merged,done,2026-01-01T08:00Z,local_aaa,76
{REPO},1,1,73,73,plan,running,2026-01-01T09:00Z,local_bbb,,opus,API contract
"""


class StateScript(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = Path(td.name)
        self.root = self.home / "Owner" / "app"
        self.deliver = self.root / "deliver"

    def run_state(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(SCRIPT), *args, "--repo", REPO], capture_output=True, text=True,
                           encoding="utf-8", env=dict(os.environ, IMPLEMENT_HOME=str(self.home)))
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        if ok:
            doc = json.loads((self.deliver / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(schema_check.validate(doc, SCHEMA), [])
        return p.stdout + p.stderr

    def seed(self, state=STATE, lanes=LANES, eol="\n"):
        self.deliver.mkdir(parents=True, exist_ok=True)
        (self.deliver / "state.md").write_bytes(state.replace("\n", eol).encode("utf-8"))
        (self.deliver / "lanes.csv").write_bytes(lanes.replace("\n", eol).encode("utf-8"))

    def md(self):
        return (self.deliver / "state.md").read_text(encoding="utf-8")

    def lanes(self):
        with open(self.deliver / "lanes.csv", encoding="utf-8", newline="") as f:
            return {r["issue"]: r for r in csv.DictReader(f)}

    def row(self, issue):
        return next(l for l in self.md().splitlines() if f"| #{issue} |" in l)

    def run_json(self, issue, stage):
        d = self.root / issue
        d.mkdir(parents=True, exist_ok=True)
        (d / "run.json").write_text(json.dumps({"schema": 1, "stage": stage}), encoding="utf-8")

    def test_a_published_ticket_page_fills_the_lane_page_column(self):
        self.seed()
        page = self.root / "73" / "ticket"
        page.mkdir(parents=True)
        (page / "page.json").write_text(json.dumps({"url": "https://claude.ai/artifact/T73"}), encoding="utf-8")
        self.run_state("lane", "--issue", "73", "--stage", "build")
        self.assertEqual(self.lanes()["73"]["page"], "https://claude.ai/artifact/T73")
        self.assertEqual(self.lanes()["71"]["page"], "")
        listed = self.run_state("lanes")
        self.assertIn("\thttps://claude.ai/artifact/T73", listed)
        # Once the owner deleted it, the column goes blank.
        (page / "page.json").write_text(json.dumps({"url": "https://claude.ai/artifact/T73",
                                                    "deleted_at": "2026-12-10T00:00:00Z"}), encoding="utf-8")
        self.run_state("lane", "--issue", "73", "--stage", "pr")
        self.assertEqual(self.lanes()["73"]["page"], "")
        self.assertNotIn("artifact/T73", self.run_state("lanes"))

    def test_first_lane_creates_both_files(self):
        self.run_json("501", "plan")
        self.run_state("lane", "--issue", "#501", "--lane", "1", "--status", "running", "--session", "local_x",
                       "--name", "Lane 1 · #501", "--model", "sonnet", "--reason", "M, standard tier",
                       "--log", "dispatch #501 slot 1", "--tick")
        row = self.lanes()["501"]
        self.assertEqual((self.deliver / "lanes.csv").read_text(encoding="utf-8").splitlines()[0], HEADER)
        self.assertEqual((row["slot"], row["slice"], row["stage"], row["status"], row["session"], row["model"],
                          row["model_reason"]), ("1", "501", "plan", "running", "local_x", "sonnet",
                                                 "M, standard tier"))
        self.assertRegex(row["since"], f"^{TIME}$")
        self.assertIn("| Lane | Goal | Issue | Slice | Session | Model | Stage | Status | Since | PR |", self.md())
        self.assertIn("| 1 | | #501 | 501 | Lane 1 · #501 local_x | sonnet (M, standard tier) | plan | running |",
                      self.row(501))
        self.assertRegex(self.md(), f"## Log\n- {TIME} dispatch #501 slot 1\n")
        self.assertIn(f"- Last tick: {row['since']}", self.md())

    def test_update_changes_only_what_was_passed(self):
        self.seed()
        self.run_json("73", "build")
        self.run_state("lane", "--issue", "73", "--pr", "#88")
        row = self.lanes()["73"]
        self.assertEqual((row["stage"], row["status"], row["since"], row["pr"], row["session"], row["model_reason"]),
                         ("build", "running", "2026-01-01T09:00Z", "88", "local_bbb", "API contract"))
        # Column order and the fuller words of state.md stay.
        self.assertIn("| Lane | Issue | Slice | Session | Stage | Status | Since | PR | Model |", self.md())
        self.assertEqual(self.row(73), "| 1 | #73 | 73 | heartbeat local_bbb | build | running | 2026-01-01T09:00Z "
                                       "| #88 | opus (API contract; from the next turn) |")
        self.assertEqual(self.lanes()["71"]["status"], "done")

    def test_where_the_files_differ_state_md_wins_for_where_the_lane_stands(self):
        self.seed(state=STATE.replace("| plan | running | 2026-01-01T09:00Z |", "| pr | waiting-merge | 2026-01-01T09:30Z |"))
        self.run_state("lane", "--issue", "73", "--pr", "88")
        row = self.lanes()["73"]
        self.assertEqual((row["stage"], row["status"], row["since"], row["session"], row["model_reason"]),
                         ("pr", "waiting-merge", "2026-01-01T09:30Z", "local_bbb", "API contract"))
        self.assertIn("| pr | waiting-merge | 2026-01-01T09:30Z | #88 |", self.row(73))

    def test_since_moves_only_with_the_status_and_parked_keeps_its_decisions(self):
        self.seed()
        self.run_state("lane", "--issue", "73", "--status", "parked", "--on", "D-73-1")
        first = self.lanes()["73"]
        self.assertEqual(first["status"], "parked")
        self.assertRegex(first["since"], f"^{TIME}$")
        self.assertIn("| parked: D-73-1 |", self.row(73))
        self.run_state("lane", "--issue", "73", "--status", "parked", "--stage", "plan")
        self.assertEqual(self.lanes()["73"]["since"], first["since"])
        self.assertIn("| parked: D-73-1 |", self.row(73))
        self.run_state("lane", "--issue", "73", "--status", "running", "--model", "sonnet")
        self.assertEqual((self.lanes()["73"]["model"], self.lanes()["73"]["model_reason"]), ("sonnet", ""))
        self.assertNotIn("parked", self.row(73))

    def test_an_older_table_gains_the_model_column_in_its_place(self):
        old = STATE.replace(" PR | Model |", " PR |").replace("| --- " * 9, "| --- " * 8)
        old = old.replace("| #76 | |", "| #76 |").replace("| | opus (API contract; from the next turn) |", "| |")
        self.seed(state=old)
        self.run_state("lane", "--issue", "73", "--model", "opus", "--reason", "L")
        self.assertIn("| Lane | Issue | Slice | Session | Model | Stage |", self.md())
        self.assertIn("| heartbeat local_bbb | opus (L) | plan |", self.row(73))
        self.assertIn("| lane-1-71 local_aaa | | merged | done |", self.row(71))

    def test_a_second_slice_needs_naming(self):
        self.seed()
        self.run_state("lane", "--issue", "73", "--slice", "73-2", "--lane", "2", "--status", "running")
        self.assertIn("pass --slice", self.run_state("lane", "--issue", "73", "--pr", "1", ok=False))

    def test_log_goes_at_the_end_and_a_typed_time_is_refused(self):
        self.seed()
        self.run_state("log", "merged #71", "next wave: #73 | #74")
        self.assertRegex(self.md(), f"  continued on a second line\n- {TIME} merged #71\n- {TIME} next wave")
        before = (self.md(), (self.deliver / "lanes.csv").read_bytes())
        out = self.run_state("lane", "--issue", "73", "--status", "done", "--log", "2026-01-02T10:00Z merged",
                             ok=False)
        self.assertIn("leave the time out", out)
        self.assertEqual((self.md(), (self.deliver / "lanes.csv").read_bytes()), before)

    def test_now_lines_and_tick(self):
        self.seed()
        self.run_state("now", "--auto-merge", "paused", "--auto-merge-reason", "daily-ci-failure #4",
                       "--spend", "6", "--limit", "60", "--tick")
        md = self.md()
        self.assertIn("- Auto-merge: paused (daily-ci-failure #4)    <!-- on | paused -->\n", md)
        self.assertRegex(md, f"- Last tick: {TIME}\n- Spend today: \\$6 of \\$60\n\n## Waves")
        self.assertIn("typed options", self.run_state("now", "--set", "Last tick=noon", ok=False))
        self.assertIn("typed options", self.run_state("now", "--set", "Mood=good", ok=False))
        self.assertIn("nothing to record", self.run_state("now", ok=False))

    def test_windows_line_ends_are_kept(self):
        self.seed(eol="\r\n")
        self.run_state("lane", "--issue", "73", "--status", "done", "--log", "done")
        for name in ("state.md", "lanes.csv"):
            raw = (self.deliver / name).read_bytes()
            self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), name)


if __name__ == "__main__":
    unittest.main()
