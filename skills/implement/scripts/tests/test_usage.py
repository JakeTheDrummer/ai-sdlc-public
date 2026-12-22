"""Tests for usage.py collect. Run: python -m unittest discover -s skills/implement/scripts/tests"""
import argparse, contextlib, csv, importlib.util, io, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("usage", HERE.parent / "usage.py")
usage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usage)

SESSION = "c37e721e-0000-4000-8000-000000000071"
REPO = "Owner/bridge"


def line(kind, t, cwd, branch, rid=None, model="claude-sonnet-5-5", out=20000):
    d = {"type": kind, "timestamp": t, "cwd": cwd, "gitBranch": branch, "sessionId": SESSION}
    if kind == "assistant":
        d.update(requestId=rid, version="2.1.0",
                 message={"id": rid, "model": model, "content": [{"type": "text", "text": "x"}],
                          "usage": {"input_tokens": 10, "output_tokens": out, "cache_read_input_tokens": 1000,
                                    "cache_creation_input_tokens": 0}})
    else:
        d["message"] = {"content": "go"}
    return json.dumps(d)


class CollectForeignSession(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.config = self.tmp / "config"
        # The lane ran in a worktree of ANOTHER repo (the director's), then cd'ed into this one.
        self.other = str(self.tmp / "repos" / "director" / ".claude" / "worktrees" / "lane-1")
        self.root = str(self.tmp / "repos" / "bridge")
        slug = "".join(c if c.isalnum() else "-" for c in self.other)
        proj = self.config / "projects" / slug
        proj.mkdir(parents=True)
        lines = [
            line("user", "2026-12-03T20:20:00Z", self.other, "claude/lane-1"),
            line("assistant", "2026-12-03T20:25:00Z", self.other, "claude/lane-1", "r1"),
            line("assistant", "2026-12-03T20:30:00Z", self.other, "claude/lane-1", "r2"),
            line("assistant", "2026-12-03T20:35:00Z", self.other, "claude/lane-1", "r3"),
        ]
        (proj / f"{SESSION}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        sub = proj / SESSION / "subagents"
        sub.mkdir(parents=True)
        (sub / "agent-abc.jsonl").write_text(
            line("assistant", "2026-12-03T20:26:00Z", self.other, "claude/lane-1", "s1") + "\n", encoding="utf-8")
        (sub / "agent-abc.meta.json").write_text(
            json.dumps({"agentType": "implement-implementer", "description": "Build #71"}), encoding="utf-8")

        self.home = self.tmp / "implement"
        run = self.home / "Owner" / "bridge" / "71"
        run.mkdir(parents=True)
        (run / "usage-marks.tsv").write_text(
            "# ts\tsession\tslice\tstage\tbranch\tskill_version\tskill_sha\n"
            f"2026-12-03T20:24:00Z\t{SESSION}\t71\tbuild\tchore/bridge-71\t2.8.0\tabc\n"
            f"2026-12-03T20:32:00Z\t{SESSION}\t71\tpr\tchore/bridge-71\t2.8.0\tabc\n", encoding="utf-8")
        self.patches = [
            mock.patch.object(usage, "PROJECTS", self.config / "projects"),
            mock.patch.object(usage, "HOME", self.home),
            mock.patch.object(usage, "repo_root", lambda: self.root),
            mock.patch.object(usage, "default_branch", lambda: "main"),
            mock.patch.object(usage, "sh", lambda *a, **k: ""),
            # Fixture files are written now; the run's window is in the past.
            mock.patch.object(usage, "now", lambda: usage.ts("2026-12-03T21:00:00Z")),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def collect(self):
        a = argparse.Namespace(repo=REPO, issue="71", slice="", pr="", note="", force=False)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            usage.cmd_collect(a)
        return out.getvalue(), err.getvalue()

    def test_foreign_session_is_found_and_attributed(self):
        trs = usage.transcripts(self.root, usage.ts("2026-12-03T20:24:00Z"), {SESSION})
        self.assertEqual(sorted(t.role for t in trs), ["implementer", "orchestrator"])
        self.assertTrue(all(t.foreign for t in trs))

        out, err = self.collect()
        self.assertIn("#71 71:", out, err)
        with open(self.home / "Owner" / "bridge" / "usage.csv", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 1)
        r = rows[0]
        # 20:25, 20:30 and 20:35 fall in the window (20:24..now); the branch differs from the slice's.
        self.assertEqual(r["orchestrator_calls"], "3")
        self.assertGreater(float(r["orchestrator_cost"]), 0)
        self.assertEqual(r["implementer_calls"], "1")
        self.assertEqual(r["branch"], "chore/bridge-71")

    def two_slices(self, *marks, row):
        """Marks as (time, slice, stage); `row` is (slice, end) of a row already in the ledger."""
        bridge = self.home / "Owner" / "bridge"
        (bridge / "71" / "usage-marks.tsv").write_text(
            "# ts\tsession\tslice\tstage\tbranch\tskill_version\tskill_sha\n"
            + "".join(f"2026-12-03T{t}:00Z\t{SESSION}\t{s}\t{stage}\tchore/bridge-{s}\t2.8.0\tabc\n"
                      for t, s, stage in marks), encoding="utf-8")
        ledger = {k: "" for k in usage.CSV_FIELDS}
        ledger.update(repo=REPO, issue="71", slice=row[0], start="2026-12-03T20:00:00Z", end=f"2026-12-03T{row[1]}:00Z")
        usage.upsert(bridge / "usage.csv", ledger)
        self.collect()
        with open(bridge / "usage.csv", encoding="utf-8", newline="") as f:
            return {r["slice"]: r["orchestrator_calls"] for r in csv.DictReader(f)}

    def test_one_build_raised_as_two_prs_is_counted_once(self):
        calls = self.two_slices(("20:20", "71-1", "plan"), ("20:24", "71-1", "build"),
                                ("20:32", "71-1-api", "build"), ("20:33", "71-1-api", "pr"), row=("71-0", "20:10"))
        self.assertEqual((calls["71-1"], calls["71-1-api"]), ("2", "1"))

    def test_a_slice_marked_late_starts_where_the_finished_one_ended(self):
        calls = self.two_slices(("20:20", "71-1", "plan"), ("20:28", "71-1", "pr"),
                                ("20:32", "71-2", "build"), row=("71-1", "20:26"))
        self.assertEqual(calls["71-2"], "2")   # 20:30 (its planning, not marked) and 20:35

    def test_not_loaded_without_the_mark(self):
        self.assertEqual(usage.transcripts(self.root, usage.ts("2026-12-03T20:24:00Z")), [])

    def test_prints_a_line_when_nothing_is_written(self):
        marks = self.home / "Owner" / "bridge" / "71" / "usage-marks.tsv"
        marks.write_text(marks.read_text(encoding="utf-8").replace(SESSION, "other-session"), encoding="utf-8")
        out, err = self.collect()
        self.assertEqual(out, "")
        self.assertIn("#71 71: nothing written", err)
        self.assertFalse((self.home / "Owner" / "bridge" / "usage.csv").exists())


    def test_director_session_is_left_out_of_the_slice(self):
        reg = self.home / "Owner" / "bridge" / "deliver"
        reg.mkdir(parents=True)
        (reg / "director-sessions.tsv").write_text(f"# ts\tsession\tgoal\n2026-12-03T20:00:00Z\t{SESSION}\tG1\n",
                                                   encoding="utf-8")
        out, err = self.collect()
        with open(self.home / "Owner" / "bridge" / "usage.csv", encoding="utf-8", newline="") as f:
            r = list(csv.DictReader(f))[0]
        self.assertEqual(r["orchestrator_calls"], "0")
        self.assertEqual(r["implementer_calls"], "1")


    def test_a_model_without_a_price_is_named_and_recollecting_fixes_the_saved_row(self):
        for f in (self.config / "projects").rglob("*.jsonl"):
            f.write_text(f.read_text(encoding="utf-8").replace("claude-sonnet-5-5", "claude-opus-5-6"), encoding="utf-8")
        ledger = self.home / "Owner" / "bridge" / "usage.csv"
        prices = usage.load_prices()
        old = {**prices, "models": {k: v for k, v in prices["models"].items() if k != "claude-opus-5-6"}}
        out = io.StringIO()
        with mock.patch.object(usage, "load_prices", lambda: old):
            self.assertIn("no price for claude-opus-5-6", self.collect()[0])
            with contextlib.redirect_stdout(out):
                usage.cmd_report(argparse.Namespace(repo=REPO, out=""))
                usage.cmd_rollup(argparse.Namespace(repo=REPO, out=str(self.tmp / "dash")))
        self.assertEqual(out.getvalue().count("no price for claude-opus-5-6"), 2)
        self.assertEqual(usage.read_csv(ledger)[0]["total_cost"], "0.00")

        self.assertNotIn("WARNING", self.collect()[0])
        # 4 calls of 10 input, 20,000 output and 1,000 cache-read tokens at $4, $20 and $0.20.
        self.assertEqual([r["total_cost"] for r in usage.read_csv(ledger)], ["1.60"])


class Prices(unittest.TestCase):
    def cost(self, model, **tokens):
        return usage.cost(model, {**dict.fromkeys(usage.TOKENS, 0), **tokens}, usage.load_prices())

    def test_current_models_and_dated_ids_have_a_price(self):
        self.assertEqual(usage.unpriced(["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-4-5-20251001"],
                                        usage.load_prices()), [])
        self.assertAlmostEqual(self.cost("claude-opus-5-6", input=1_000_000, cw5m=1_000_000, cw1h=1_000_000), 17)
        self.assertAlmostEqual(self.cost("claude-sonnet-5-6", output=1_000_000, cache_read=1_000_000), 10.1)

    def test_a_long_prompt_is_charged_at_the_long_rate(self):
        self.assertAlmostEqual(self.cost("claude-haiku-5-5", input=1000, cache_read=99_000), 0.00109)
        self.assertAlmostEqual(self.cost("claude-haiku-5-5", input=1000, cache_read=99_001), 0.00545005)


DIRECTOR = "d1d1d1d1-0000-4000-8000-000000000001"


def dline(t, rid, ctx, sidechain=False):
    return json.dumps({"type": "assistant", "timestamp": t, "cwd": "/repo", "gitBranch": "main",
                       "sessionId": DIRECTOR, "requestId": rid, "isSidechain": sidechain,
                       "message": {"id": rid, "model": "claude-opus-5-5", "content": [{"type": "text", "text": "x"}],
                                   "usage": {"input_tokens": 5, "output_tokens": 100, "cache_read_input_tokens": ctx,
                                             "cache_creation_input_tokens": 0}}})


class DirectorUsage(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        proj = self.tmp / "projects" / "G--repos-bridge"
        proj.mkdir(parents=True)
        self.path = proj / f"{DIRECTOR}.jsonl"
        self.path.write_text("\n".join([
            dline("2026-12-02T23:50:00Z", "a1", 80000),
            dline("2026-12-03T00:10:00Z", "a2", 150000),
            dline("2026-12-03T01:00:00Z", "a3", 210000),
        ]) + "\n", encoding="utf-8")
        sub = proj / DIRECTOR / "subagents"
        sub.mkdir(parents=True)
        (sub / "agent-p.jsonl").write_text(dline("2026-12-03T00:20:00Z", "p1", 1000) + "\n", encoding="utf-8")
        (sub / "agent-p.meta.json").write_text(json.dumps({"agentType": "implement-planner", "description": "Plan #71"}))
        (sub / "agent-g.jsonl").write_text(dline("2026-12-03T00:30:00Z", "g1", 1000) + "\n", encoding="utf-8")
        (sub / "agent-g.meta.json").write_text(json.dumps({"agentType": "general-purpose", "description": "Readiness sweep"}))
        self.home = self.tmp / "implement"
        self.patches = [mock.patch.object(usage, "PROJECTS", self.tmp / "projects"),
                        mock.patch.object(usage, "HOME", self.home)]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def run_cmd(self, fn, **kw):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fn(argparse.Namespace(**kw))
        return out.getvalue()

    def test_rows_per_day_and_subagents_naming_an_issue_left_out(self):
        self.run_cmd(usage.cmd_director, repo=REPO, session=DIRECTOR, transcript="", goal="G1")
        rows = usage.read_csv(self.home / "Owner" / "bridge" / "director.csv")
        self.assertEqual([r["day"] for r in rows], ["2026-12-02", "2026-12-03"])
        self.assertTrue(all(r["kind"] == "director" and r["goal"] == "G1" for r in rows))
        d3 = rows[1]
        self.assertEqual((d3["calls"], d3["sub_calls"]), ("2", "1"))  # the planner for #71 is the slice's
        self.assertEqual(d3["context_last"], str(5 + 210000))
        self.assertEqual(d3["source"], "collect")
        self.assertIn(DIRECTOR, usage.director_sessions(REPO))
        self.assertEqual(len(usage.read_csv(self.home / "director-all.csv")), 2)
        # Collecting again replaces the rows instead of adding to them.
        self.run_cmd(usage.cmd_director, repo=REPO, session=DIRECTOR, transcript="", goal="G1")
        self.assertEqual(len(usage.read_csv(self.home / "Owner" / "bridge" / "director.csv")), 2)

    def test_a_subagent_model_without_a_price_is_named(self):
        sub = self.path.parent / DIRECTOR / "subagents" / "agent-g.jsonl"
        sub.write_text(sub.read_text(encoding="utf-8").replace("claude-opus-5-5", "claude-new-9"), encoding="utf-8")
        out = self.run_cmd(usage.cmd_director, repo=REPO, session=DIRECTOR, transcript="", goal="G1").splitlines()
        self.assertEqual(["claude-new-9" in l for l in out], [False, True])

    def test_backfill_from_a_transcript_and_rollup(self):
        self.run_cmd(usage.cmd_director, repo=REPO, session="", transcript=str(self.path), goal="")
        rows = usage.read_csv(self.home / "Owner" / "bridge" / "director.csv")
        self.assertEqual({r["source"] for r in rows}, {"backfill"})
        out = self.tmp / "dash"
        self.run_cmd(usage.cmd_rollup, out=str(out), repo=REPO)
        self.assertEqual(len(usage.read_csv(out / "director.csv")), 2)
        self.assertEqual(usage.read_csv(out / "slices.csv"), [])

    def test_context_is_the_latest_main_call(self):
        out = self.run_cmd(usage.cmd_context, session=DIRECTOR, transcript="", limit=200000)
        self.assertEqual(out.strip(), f"context {5 + 210000} limit 200000 over")
        out = self.run_cmd(usage.cmd_context, session=DIRECTOR, transcript="", limit=0)
        self.assertTrue(out.strip().endswith("ok"))


class SliceImages(unittest.TestCase):
    """A lane's screenshots are kept even when run.sh wrote the folder as a Git Bash path."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.run_dir = Path(td.name) / "81"
        self.shots = self.run_dir / "screenshots"
        self.shots.mkdir(parents=True)
        for i in range(4):
            (self.shots / f"shot-{i}.png").write_bytes(b"png")
        (self.shots / "notes.md").write_text("not a picture")

    def kept(self):
        return sorted(p.name for p in (self.run_dir / "usage" / "81-img").glob("*"))

    def test_local_path_turns_git_bash_drive_into_windows_drive(self):
        lp = usage.local_path
        self.assertEqual(lp("/c/Users/someone/.claude/implement/81/screenshots", windows=True),
                         "C:/Users/someone/.claude/implement/81/screenshots")
        self.assertEqual(lp("/g", windows=True), "G:/")
        self.assertEqual(lp("/c/x", windows=False), "/c/x")
        self.assertEqual(lp("/usr/local", windows=True), "/usr/local")
        self.assertEqual(lp("C:/x", windows=True), "C:/x")
        self.assertEqual(lp("", windows=True), "")

    @unittest.skipUnless(sys.platform == "win32", "Git Bash paths only occur on Windows")
    def test_event_dir_in_git_bash_form_is_found(self):
        drive, rest = str(self.shots.resolve()).replace("\\", "/").split(":", 1)
        evs = [{"type": "screenshots", "dir": f"/{drive.lower()}{rest}"}]
        # Window far in the past: the event dir is used as is, not filtered by time.
        when = usage.dt.datetime(2000, 1, 1, tzinfo=usage.dt.timezone.utc)
        self.assertEqual(usage.slice_images(self.run_dir, "81", when, when, evs), 4)
        self.assertEqual(len(self.kept()), 4)

    def test_fallback_finds_a_screenshots_folder(self):
        evs = [{"type": "screenshots", "dir": "/nowhere/at/all"}]
        self.assertEqual(usage.slice_images(self.run_dir, "81", None, None, evs), 4)
        self.assertEqual(self.kept(), [f"0{i + 1}-shot-{i}.png" for i in range(4)])

    def test_design_references_are_not_kept(self):
        # The comparison saves the design beside the app picture; it sorts first and must not
        # take the slice's slots, or the dashboard shows the design instead of what was built.
        for i in range(4):
            (self.shots / f"shot-{i}-design.png").write_bytes(b"png")
        (self.shots / "design").mkdir()
        (self.shots / "design" / "board.png").write_bytes(b"png")
        (self.shots / "home-mockup.png").write_bytes(b"png")
        evs = [{"type": "screenshots", "dir": str(self.shots)}]
        self.assertEqual(usage.slice_images(self.run_dir, "81", None, None, evs), 4)
        self.assertEqual(self.kept(), [f"0{i + 1}-shot-{i}.png" for i in range(4)])

    def test_design_references_already_kept_are_not_counted(self):
        dest = self.run_dir / "usage" / "81-img"
        dest.mkdir(parents=True)
        (dest / "01-home-dark-1440-design.png").write_bytes(b"png")
        (dest / "02-home-dark-1440.png").write_bytes(b"png")
        self.assertEqual(usage.slice_images(self.run_dir, "81", None, None, []), 1)
        self.assertFalse(usage.is_picture(dest / "01-home-dark-1440-design.png"))
        self.assertTrue(usage.is_picture(dest / "02-home-dark-1440.png"))
        self.assertTrue(usage.is_picture(dest / "03-design-system-page.png"))


if __name__ == "__main__":
    unittest.main()
