"""Tests for run.sh's bundled steps. Run: python -m unittest discover -s skills/implement/scripts/tests"""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = HERE.parent / "run.sh"
BASH = shutil.which("bash")


@unittest.skipUnless(BASH, "bash not found")
class BundledSteps(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.home = self.tmp / "home"
        self.env = dict(os.environ, REPO="Owner/app", IMPLEMENT_HOME=str(self.home), ROLE="lane",
                        CLAUDE_CODE_SESSION_ID="s-1", GH="false")
        self.run_sh("issue", "7")
        self.root = self.home / "Owner" / "app"

    def run_sh(self, *args, check=True):
        p = subprocess.run([BASH, str(RUN), *args], cwd=self.tmp, env=self.env, capture_output=True,
                           text=True, encoding="utf-8")
        if check and p.returncode:
            self.fail(f"run.sh {' '.join(args)} exited {p.returncode}: {p.stderr}")
        return p

    def events(self):
        return [json.loads(l) for l in (self.root / "events.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_repo_must_be_owner_name_not_a_path(self):
        self.env["REPO"] = "G:/repos/app"
        p = self.run_sh("root", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("owner/name", p.stderr)

    def test_emit_records_the_lane_as_its_slot_number(self):
        md = self.root / "7" / "run.md"
        md.write_text(md.read_text(encoding="utf-8").replace("- Lane:", "- Lane: slot 2 (worktree G:/x/.claude/worktrees/x-7)"),
                      encoding="utf-8")
        self.run_sh("emit", "7", "-", "orchestrator", "build", "status=DONE")
        self.assertEqual(self.events()[-1]["lane"], 2)

    def test_checks_runs_each_keeps_logs_scans_and_records_once(self):
        lst = self.tmp / "checks.tsv"
        lst.write_text("# name\tjob\tcommand\n"
                       "lint\t-\techo 'src/a.ts: warning: unused'; echo ok\n"
                       "unit\t-\techo 'Uncaught TypeError'; read x; echo boom; exit 3\n", encoding="utf-8")
        p = self.run_sh("checks", "7", "-", str(lst), check=False)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("PASS lint", p.stdout)
        self.assertIn("FAIL unit (exit 3", p.stdout)
        self.assertIn("    boom", p.stdout)
        self.assertTrue((self.root / "7" / "checks" / "lint.log").exists())
        ev = self.events()
        scans = [e for e in ev if e["type"] == "checks" and "check" in e]
        self.assertEqual([(e["check"], e["warnings"], e["runtime_errors"]) for e in scans], [("lint", 1, 0), ("unit", 0, 1)])
        summary = [e for e in ev if e["type"] == "checks" and "first_pass" in e]
        self.assertEqual([(e["first_pass"], e["failed"]) for e in summary], [(False, 1)])
        self.assertEqual(summary[0]["role"], "lane")
        log = (self.root / "7" / "run.md").read_text(encoding="utf-8")
        self.assertIn("full checks: 1 of 2 passed; failed: unit", log)
        # A re-run of only the failed check.
        lst.write_text("lint\t-\techo ok\nunit\t-\techo fixed\n", encoding="utf-8")
        p = self.run_sh("checks", "7", "-", str(lst), "--only", "unit")
        self.assertIn("PASS unit", p.stdout)
        self.assertNotIn("lint", p.stdout)

    def test_pr_opened_and_merged_record_what_the_separate_steps_did(self):
        self.run_sh("pr-opened", "7", "-", "#42", "--draft")
        ev = self.events()
        self.assertEqual([(e["type"], e.get("stage"), e.get("number"), e.get("draft")) for e in ev],
                         [("stage", "pr", None, None), ("pr", None, 42, True)])
        marks = (self.root / "7" / "usage-marks.tsv").read_text(encoding="utf-8")
        self.assertIn("\t7\tpr\t", marks)
        run_md = (self.root / "7" / "run.md").read_text(encoding="utf-8")
        self.assertIn("- Stage: pr    <!--", run_md)
        self.assertIn("pr: opened #42 (draft)", run_md)
        self.assertIn("usage: ", run_md)
        self.run_sh("merged", "7", "-", "42", "auto")
        ev = self.events()[2:]
        self.assertEqual([(e["type"], e.get("route"), e.get("stage")) for e in ev], [("merge", "auto", None), ("stage", None, "merged")])
        self.assertIn("- Stage: merged", (self.root / "7" / "run.md").read_text(encoding="utf-8"))

    def test_events_carry_the_goal_label_and_its_uid(self):
        run_md = self.root / "7" / "run.md"
        text = run_md.read_text(encoding="utf-8")
        self.assertIn("- Goal:", text)
        run_md.write_text(text.replace("- Goal:", "- Goal: G1 (barebones app)", 1), encoding="utf-8")
        (self.root / "goals").mkdir()
        (self.root / "goals" / "ids.tsv").write_text(
            "# uid\tid\tcreated\n01JEX4M8Q2T5V7W9Y1Z3A5B7C9\tG1\t2026-12-03T17:59:53Z\n", encoding="utf-8")
        self.run_sh("emit", "7", "-", "lane", "note", "goal_uid=spoofed")
        e = self.events()[-1]
        self.assertEqual((e["goal"], e["goal_uid"], e["x_goal_uid"]), ("G1", "01JEX4M8Q2T5V7W9Y1Z3A5B7C9", "spoofed"))
        # A Goal uid: line in run.md wins over the lookup.
        text = run_md.read_text(encoding="utf-8")
        run_md.write_text(text.replace("- Goal: G1 (barebones app)", "- Goal: G1\n- Goal uid: 01JEX4M8Q2W1C3D5F7H9K1M3P5"),
                          encoding="utf-8")
        self.run_sh("emit", "7", "-", "lane", "note")
        self.assertEqual(self.events()[-1]["goal_uid"], "01JEX4M8Q2W1C3D5F7H9K1M3P5")
        # The director's session is registered under the label and its uid.
        self.run_sh("director-session", "G1 (barebones app)")
        rows = (self.root / "deliver" / "director-sessions.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(rows[0], "# ts\tsession\tgoal\tgoal_uid")
        self.assertEqual(rows[1].split("\t")[1:], ["s-1", "G1", "01JEX4M8Q2T5V7W9Y1Z3A5B7C9"])

    def test_a_pr_is_recorded_only_for_a_slice_that_was_begun(self):
        self.run_sh("begin", "7", "7-1", "build")
        before = len(self.events())
        for args in (("pr-opened", "7", "-", "42"), ("merged", "7", "1", "42", "auto")):
            p = self.run_sh(*args, check=False)
            self.assertEqual(p.returncode, 1)
            self.assertIn("(begun: 7-1)", p.stderr)
        self.assertEqual(len(self.events()), before)
        self.run_sh("pr-opened", "7", "7-1", "42")
        self.run_sh("merged", "7", "7-1", "42", "auto")

    def test_begin_marks_and_emits(self):
        p = self.run_sh("begin", "7", "-", "build", "--budget", "15")
        self.assertIn("marked #7 7 build", p.stdout)
        self.assertIn("budget: not collected yet, $15 allowed", p.stdout)
        self.assertEqual([(e["type"], e["stage"]) for e in self.events()], [("stage", "build")])
        self.assertTrue((self.root / "7" / "run.json").exists())

    def test_a_lane_cannot_ask_the_owner_without_a_valid_question_record(self):
        p = self.run_sh("decision", "7", "-", "D-7-1", "ask_architect", "owner", "asked", "x", check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("no question record", p.stderr)
        qdir = self.root / "7" / "questions"; qdir.mkdir()
        rec = {"id": "D-7-1", "issue": 7, "class": "ask_architect", "header": "Samples",
               "question": "Allow hand-written samples", "context": "", "holds": "lane 1",
               "options": [{"label": "Yes", "recommended": True, "pros": "p", "cons": "c"},
                           {"label": "No", "pros": "p", "cons": "c"}]}
        (qdir / "D-7-1.json").write_text(json.dumps(rec), encoding="utf-8")
        p = self.run_sh("decision", "7", "-", "D-7-1", "ask_architect", "owner", "asked", "x", check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("context is required", p.stderr)
        rec.update(question="Allow hand-written samples?", context="CODE-STYLE.md wants real files.")
        (qdir / "D-7-1.json").write_text(json.dumps(rec), encoding="utf-8")
        self.run_sh("decision", "7", "-", "D-7-1", "ask_architect", "owner", "asked", "samples")
        self.assertEqual(json.loads((qdir / "D-7-1.json").read_text(encoding="utf-8"))["status"], "open")
        # Interactive runs are only reminded.
        self.env["ROLE"] = "orchestrator"
        p = self.run_sh("decision", "7", "-", "D-7-2", "ask_architect", "owner", "asked", "y")
        self.assertIn("no question record", p.stderr)


if __name__ == "__main__":
    unittest.main()
