"""Tests for run.sh's run.json (schema: skills/implement/schema/run.schema.json).
Run: python -m unittest discover -s skills/implement/scripts/tests -p "test_run_json.py" """
import copy, json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import schema_check  # noqa: E402

RUN = HERE.parent / "run.sh"
SCHEMA_DIR = HERE.parent.parent / "schema"
SCHEMA = json.loads((SCHEMA_DIR / "run.schema.json").read_text(encoding="utf-8"))
BASH = shutil.which("bash")
TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

FAKE_GH = """#!/usr/bin/env bash
[ -z "${FAKE_LOG:-}" ] || echo call >> "$FAKE_LOG"
if [ -n "${FAKE_ISSUE:-}" ]; then printf '%s%s\\n' "$FAKE_ISSUE" "${FAKE_EOL:-}"; exit 0; fi
exit 1
"""


@unittest.skipUnless(BASH, "bash not found")
class RunJson(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        (self.tmp / "bin").mkdir()
        gh = self.tmp / "bin" / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8", newline="\n")
        gh.chmod(0o755)
        self.home = self.tmp / "home"
        self.env = dict(os.environ, REPO="Owner/app", IMPLEMENT_HOME=str(self.home), ROLE="lane",
                        CLAUDE_CODE_SESSION_ID="s-1", GH=gh.as_posix())
        self.env.pop("FAKE_ISSUE", None)
        self.root = self.home / "Owner" / "app"
        self.run_sh("issue", "7")

    # -- helpers
    def run_sh(self, *args, check=True, cwd=None):
        p = subprocess.run([BASH, str(RUN), *args], cwd=cwd or self.tmp, env=self.env, capture_output=True,
                           text=True, encoding="utf-8")
        if check and p.returncode:
            self.fail(f"run.sh {' '.join(args)} exited {p.returncode}: {p.stderr}")
        if p.returncode == 0:
            self.check_files()
        return p

    def files(self):
        return sorted(p for p in self.root.glob("*/run*.json"))

    def check_files(self):
        for f in self.files():
            text = f.read_text(encoding="utf-8")
            self.assertEqual(schema_check.validate(json.loads(text), SCHEMA), [], f"{f}\n{text}")
            self.assertTrue(schema_check.layout_ok(text), f"layout of {f}:\n{text}")

    def data(self, name="run.json", n="7"):
        return json.loads((self.root / n / name).read_text(encoding="utf-8"))

    def run_md(self):
        return (self.root / "7" / "run.md").read_text(encoding="utf-8")

    def fake_issue(self, title="T", url="https://github.com/Owner/app/issues/7", typ="", labels=""):
        self.env["FAKE_ISSUE"] = "\t".join([title, url, typ, labels])

    def ids(self):
        (self.root / "goals").mkdir(exist_ok=True)
        (self.root / "goals" / "ids.tsv").write_text(
            "# uid\tid\tcreated\n01JEX4M8Q2T5V7W9Y1Z3A5B7C9\tG1\t2026-12-03T17:59:53Z\n", encoding="utf-8")

    # -- tests
    def test_begin_plan_writes_issue_repo_mode_goal_stage_and_session(self):
        self.ids()
        title = 'Say "hi", a\\b\there ", "x"'
        self.fake_issue(title="Say \"hi\", a\\\\b\\there \", \"x\"", labels="enhancement")
        self.run_sh("begin", "7", "-", "plan", "--goal", "G1 (barebones app)")
        d = self.data()
        self.assertEqual(d["schema"], 1)
        self.assertEqual(d["repo"], "Owner/app")
        self.assertEqual(d["issue"], {"number": 7, "title": title, "type": "feature",
                                      "url": "https://github.com/Owner/app/issues/7"})
        self.assertIsNone(d["slice"])
        self.assertEqual(d["mode"], "lane")
        self.assertEqual(d["goal"], {"label": "G1", "uid": "01JEX4M8Q2T5V7W9Y1Z3A5B7C9"})
        self.assertEqual(d["stage"], "plan")
        self.assertRegex(d["stageSince"], TS)
        self.assertEqual([(s["id"], s["role"]) for s in d["sessions"]], [("s-1", "lane")])
        self.assertTrue((self.root / "7" / "run.json").exists())
        self.assertIn("- Stage: plan", self.run_md())
        # The title survives a second write unchanged (read back by regex).
        self.run_sh("begin", "7", "-", "build")
        self.assertEqual(self.data()["issue"]["title"], title)

    def test_issue_type_from_type_field_then_labels_never_title(self):
        self.fake_issue(typ="Task")
        self.run_sh("begin", "7", "-", "plan")
        self.assertEqual(self.data()["issue"]["type"], "chore")
        self.fake_issue(labels="bug,enhancement")
        (self.root / "7" / "run.json").unlink()
        self.run_sh("begin", "7", "-", "plan")
        self.assertEqual(self.data()["issue"]["type"], "bug")
        self.fake_issue(title="feat: x")
        (self.root / "7" / "run.json").unlink()
        self.run_sh("begin", "7", "-", "plan")
        self.assertIsNone(self.data()["issue"]["type"])
        self.assertEqual(self.data()["issue"]["title"], "feat: x")

    def test_gh_failure_is_not_fatal(self):
        self.env["GH"] = "false"
        p = self.run_sh("begin", "7", "-", "plan")
        self.assertIn("issue #7 not fetched", p.stderr)
        d = self.data()
        self.assertIsNone(d["issue"]["title"])
        self.assertEqual(d["stage"], "plan")

    def test_begin_build_records_branch_worktree_and_slot(self):
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True)
        subprocess.run(["git", "checkout", "-q", "-b", "feat/app-7"], cwd=self.tmp, check=True)
        self.run_sh("begin", "7", "-", "build", "--slot", "2")
        d = self.data()
        self.assertEqual(d["branch"], "feat/app-7")
        self.assertEqual(Path(d["worktree"]).resolve(), self.tmp.resolve())
        self.assertNotIn("\\", d["worktree"])
        self.assertEqual(d["slot"], 2)
        p = self.run_sh("begin", "7", "-", "build", "--slot", "x", check=False)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(self.data()["slot"], 2)

    def test_park_and_unpark(self):
        self.run_sh("begin", "7", "-", "plan")
        self.run_sh("park", "7", "-", "D-7-1")
        d = self.data()
        since = re.search(r"- Parked on: D-7-1 \(since (\S+)\)", self.run_md()).group(1)
        self.assertEqual(d["parked"], {"on": "D-7-1", "since": since})
        self.run_sh("lane-end", "7", "-", "parked")
        self.assertEqual(self.data()["outcome"], "parked")
        self.assertIn("lane: ended parked", self.run_md())
        self.run_sh("unpark", "7", "-")
        d = self.data()
        self.assertIsNone(d["parked"])
        self.assertIsNone(d["outcome"])

    def test_begin_clears_failed_outcome_but_not_done(self):
        self.run_sh("begin", "7", "-", "plan")
        self.run_sh("lane-end", "7", "-", "failed")
        self.assertEqual(self.data()["outcome"], "failed")
        self.run_sh("begin", "7", "-", "build")
        self.assertIsNone(self.data()["outcome"])
        self.run_sh("merged", "7", "-", "42", "auto")
        self.assertEqual(self.data()["outcome"], "done")
        self.run_sh("begin", "7", "-", "build")
        self.assertEqual(self.data()["outcome"], "done")

    def test_pr_opened_merged_and_set_pr_draft(self):
        self.run_sh("begin", "7", "-", "build")
        self.run_sh("pr-opened", "7", "-", "#42", "--draft")
        d = self.data()
        self.assertEqual(d["pr"], {"number": 42, "draft": True})
        self.assertEqual(d["stage"], "pr")
        self.run_sh("set", "7", "-", "pr.draft", "false")
        self.assertEqual(self.data()["pr"], {"number": 42, "draft": False})
        self.run_sh("merged", "7", "-", "42", "owner")
        d = self.data()
        self.assertEqual((d["stage"], d["outcome"]), ("merged", "done"))
        self.assertRegex(d["stageSince"], TS)
        self.assertIn("- Stage: merged", self.run_md())

    def test_lane_end_refuses_other_values(self):
        self.run_sh("begin", "7", "-", "plan")
        before = (self.root / "7" / "run.json").read_bytes()
        for v in ("done", "bogus"):
            self.assertEqual(self.run_sh("lane-end", "7", "-", v, check=False).returncode, 1)
        self.assertEqual((self.root / "7" / "run.json").read_bytes(), before)

    def test_set_changes_fields_and_refuses_others(self):
        self.ids()
        self.run_sh("begin", "7", "-", "plan")
        self.run_sh("set", "7", "-", "stage", "build")
        d = self.data()
        self.assertEqual(d["stage"], "build")
        self.assertRegex(d["stageSince"], TS)
        self.assertIn("- Stage: build", self.run_md())
        self.run_sh("set", "7", "-", "goal", "G1")
        self.assertEqual(self.data()["goal"], {"label": "G1", "uid": "01JEX4M8Q2T5V7W9Y1Z3A5B7C9"})
        self.run_sh("set", "7", "-", "slot", "3")
        self.assertEqual(self.data()["slot"], 3)
        self.run_sh("set", "7", "-", "slot", "null")
        self.assertIsNone(self.data()["slot"])
        self.run_sh("set", "7", "-", "issue.type", "chore")
        self.run_sh("set", "7", "-", "issue.title", "A title")
        self.run_sh("set", "7", "-", "mode", "interactive")
        self.run_sh("set", "7", "-", "pr", "9")
        self.assertEqual(self.data()["pr"], {"number": 9, "draft": False})
        d = self.data()
        self.assertEqual((d["issue"]["type"], d["issue"]["title"], d["mode"]), ("chore", "A title", "interactive"))
        self.run_sh("set", "7", "-", "pr", "null")
        self.assertIsNone(self.data()["pr"])
        before = (self.root / "7" / "run.json").read_bytes()
        refused = [("nope", "x", "run.json has no field 'nope'"), ("parked", "x", "use run.sh park / unpark"),
                   ("parked.on", "x", "use run.sh park / unpark"),
                   ("sessions", "x", "sessions join with run.sh begin"),
                   ("issue.number", "3", "issue.number is written by run.sh itself"),
                   ("updatedAt", "x", "updatedAt is written by run.sh itself"),
                   ("slot", "x", "set: slot must be"), ("mode", "robot", "set: mode must be"),
                   ("stage", "later", "set: stage must be"), ("outcome", "merged", "set: outcome must be"),
                   ("pr.draft", "true", "set: pr.draft needs a pr")]
        for field, value, msg in refused:
            p = self.run_sh("set", "7", "-", field, value, check=False)
            self.assertEqual(p.returncode, 1, field)
            self.assertIn(msg, p.stderr, field)
            self.assertEqual((self.root / "7" / "run.json").read_bytes(), before, field)
        self.assertFalse(list((self.root / "7").glob(".run*")))

    def test_second_session_joins_with_its_role(self):
        self.run_sh("begin", "7", "-", "plan")
        self.env["CLAUDE_CODE_SESSION_ID"] = "s-2"
        del self.env["ROLE"]
        self.run_sh("begin", "7", "-", "build")
        self.assertEqual([(s["id"], s["role"]) for s in self.data()["sessions"]], [("s-1", "lane"), ("s-2", "orchestrator")])
        self.assertEqual(self.data()["mode"], "lane")
        self.run_sh("begin", "7", "-", "pr")
        self.assertEqual(len(self.data()["sessions"]), 2)
        del self.env["CLAUDE_CODE_SESSION_ID"]
        self.run_sh("begin", "7", "-", "pr")
        self.assertEqual(len(self.data()["sessions"]), 2)

    def test_a_slice_writes_its_own_file(self):
        self.run_sh("begin", "7", "7-2", "plan")
        self.assertEqual(self.data("run-7-2.json")["slice"], "7-2")
        self.assertFalse((self.root / "7" / "run.json").exists())

    def test_backfill_on_first_touch_from_an_old_run_md(self):
        self.ids()
        d7 = self.root / "7"
        (d7 / "run.md").write_text(
            "# Run — Owner/app #7\n\n## State\n- Stage: pr    <!-- prepare | plan | build | pr | done -->\n"
            "- Tier: Standard\n- Branch: feat/app-7 (worktree C:/wt/app-7, deps installed)\n- Board item: none\n"
            "- Goal: G2 (x)\n- Goal uid: 01JEX4M8Q2T5V7W9Y1Z3A5B7DB\n- Lane: 1 (slot 1)\n"
            "- Parked on: D-7-3 (since 2026-12-07T11:32:16Z)\n\n## Issue\n"
            "<!-- title, url, and the body verbatim:\n     fetched once -->\n\n"
            "feat: Draw the graph\nhttps://github.com/Owner/app/issues/7\n\n## Summary\nbody https://github.com/Owner/app/issues/9\n\n"
            "## Log\n- 2026-12-07 plan: planned\n", encoding="utf-8")
        (d7 / "usage-marks.tsv").write_text(
            "# ts\tsession\tslice\tstage\tbranch\tskill_version\tskill_sha\n"
            "2026-12-07T09:00:00Z\ts-a\t7\tplan\tmain\t2.16.0\tabc\n"
            "\ts-b\t7\tbuild\tfeat/app-7\t2.16.0\tabc\n"
            "2026-12-07T10:30:00Z\ts-b\t7\tpr\tfeat/app-7\t2.16.0\tabc\n"
            "2026-12-07T10:31:00Z\tunknown\t7\tbuild\tfeat/app-7\t2.16.0\tabc\n"
            "2026-12-07T10:32:00Z\ts-c\t8\tplan\tx\t2.16.0\tabc\n", encoding="utf-8")
        (self.root / "events.jsonl").write_text(
            '{"ts":"2026-12-07T10:00:00Z","repo":"Owner/app","issue":7,"slice":"7","role":"lane","type":"pr","number":41,"draft":false}\n'
            '{"ts":"2026-12-07T10:30:00Z","repo":"Owner/app","issue":7,"slice":"7","role":"lane","type":"pr","number":42,"draft":true}\n'
            '{"ts":"2026-12-07T10:31:00Z","repo":"Owner/app","issue":8,"slice":"8","role":"lane","type":"pr","number":50,"draft":false}\n',
            encoding="utf-8")
        self.run_sh("unpark", "7", "-")
        d = self.data()
        expected = {
            "schema": 1, "writer": d["writer"], "repo": "Owner/app",
            "issue": {"number": 7, "title": "feat: Draw the graph", "type": None, "url": "https://github.com/Owner/app/issues/7"},
            "slice": None, "mode": "lane", "goal": {"label": "G2", "uid": "01JEX4M8Q2T5V7W9Y1Z3A5B7DB"},
            "stage": "pr", "stageSince": "2026-12-07T10:30:00Z", "branch": "feat/app-7", "worktree": "C:/wt/app-7",
            "slot": 1, "parked": None, "pr": {"number": 42, "draft": True}, "outcome": None,
            "sessions": [{"id": "s-a", "role": "lane", "since": "2026-12-07T09:00:00Z"},
                         {"id": "s-b", "role": "lane", "since": None}],
            "updatedAt": d["updatedAt"]}
        self.assertEqual(d, expected)
        # The older form: "- Title:" / "- URL:", an interactive run, and a LANE line in the Log.
        (d7 / "run.json").unlink()
        (d7 / "run.md").write_text(
            "# Run — Owner/app #7\n\n## State\n- Stage: build\n- Branch: feat/x\n- Goal:\n- Lane:\n- Parked on:\n\n## Issue\n"
            "- Title: Draw it\n- URL: https://github.com/Owner/app/issues/7\n\n## Summary\nbody\n\n## Log\n"
            "- 2026-12-07 lane report: LANE #7 7: FAILED · broke\n", encoding="utf-8")
        self.run_sh("set", "7", "-", "slot", "null")
        d = self.data()
        self.assertEqual((d["issue"]["title"], d["issue"]["url"], d["mode"], d["outcome"], d["goal"], d["slot"]),
                         ("Draw it", "https://github.com/Owner/app/issues/7", "interactive", "failed", None, None))
        self.assertEqual([s["role"] for s in d["sessions"]], ["orchestrator", "orchestrator"])
        self.assertEqual(d["branch"], "feat/x")
        self.assertIsNone(d["worktree"])
        # Bare "Title:" / "URL:" lines, as in this repo's own ledgers.
        (d7 / "run.json").unlink()
        (d7 / "run.md").write_text(
            "## State\n- Stage: merged\n\n## Issue\n<!-- c -->\nTitle: Plain\nURL: https://github.com/Owner/app/issues/7\nLabels: x\n\n## Summary\nb\n",
            encoding="utf-8")
        self.run_sh("set", "7", "-", "slot", "null")
        d = self.data()
        self.assertEqual((d["issue"]["title"], d["outcome"], d["stage"]), ("Plain", "done", "merged"))

    def test_manifest_all_writes_missing_and_keeps_existing(self):
        self.run_sh("begin", "7", "-", "plan")
        kept = (self.root / "7" / "run.json").read_bytes()
        self.run_sh("issue", "8")
        self.run_sh("issue", "9")
        (self.root / "9" / "usage-marks.tsv").write_text(
            "# ts\tsession\tslice\tstage\tbranch\tskill_version\tskill_sha\n"
            "2026-12-07T09:00:00Z\ts-x\t9-2\tplan\tmain\t2.16.0\tabc\n", encoding="utf-8")
        p = self.run_sh("manifest", "--all")
        self.assertIn("manifest: wrote 2, kept 1", p.stdout)
        self.assertEqual((self.root / "7" / "run.json").read_bytes(), kept)
        self.assertTrue((self.root / "8" / "run.json").exists())
        self.assertEqual(self.data("run-9-2.json", "9")["slice"], "9-2")
        self.assertFalse((self.root / "9" / "run.json").exists())
        self.assertIn("manifest: wrote 0, kept 3", self.run_sh("manifest", "--all").stdout)
        self.assertEqual(self.run_sh("manifest", check=False).returncode, 1)

    def test_written_by_renaming_a_temp_file(self):
        bindir = self.tmp / "bin"
        log = self.tmp / "mv.log"
        stub = bindir / "mv"
        stub.write_text('#!/usr/bin/env bash\necho "$@" >> "%s"\n'
                        'for m in /usr/bin/mv /bin/mv; do [ -x "$m" ] && exec "$m" "$@"; done\nexit 1\n' % log.as_posix(),
                        encoding="utf-8", newline="\n")
        stub.chmod(0o755)
        self.env["PATH"] = str(bindir) + os.pathsep + self.env["PATH"]
        self.run_sh("begin", "7", "-", "plan")
        calls = [l for l in log.read_text(encoding="utf-8").splitlines() if "/.run.json.tmp." in l]
        self.assertEqual(len(calls), 1, calls)
        self.assertRegex(calls[0], r"/\.run\.json\.tmp\.\d+ \S*/7/run\.json$")
        self.assertEqual(list((self.root / "7").glob(".run*")), [])

    def test_a_stale_lock_is_taken_after_waiting(self):
        (self.root / "7" / ".run.json.lock").mkdir()
        t = time.time()
        p = self.run_sh("begin", "7", "-", "plan")
        self.assertLess(time.time() - t, 15)
        self.assertGreaterEqual(time.time() - t, 4)
        self.assertIn("taking it over", p.stderr)
        self.assertEqual(list((self.root / "7").glob(".run*")), [])

    def test_newer_schema_is_refused(self):
        self.run_sh("begin", "7", "-", "plan")
        f = self.root / "7" / "run.json"
        f.write_text(f.read_text(encoding="utf-8").replace('"schema": 1', '"schema": 2'), encoding="utf-8", newline="\n")
        before = f.read_bytes()
        p = self.run_sh("begin", "7", "-", "build", check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("run.json written by a newer skill (schema 2)", p.stderr)
        self.assertEqual(f.read_bytes(), before)
        self.assertEqual(list((self.root / "7").glob(".run*")), [])

    def test_slot_refuses_leading_zeros(self):
        self.assertEqual(self.run_sh("begin", "7", "-", "build", "--slot", "007", check=False).returncode, 1)
        self.run_sh("begin", "7", "-", "plan")
        p = self.run_sh("set", "7", "-", "slot", "007", check=False)
        self.assertEqual(p.returncode, 1)
        self.run_sh("set", "7", "-", "slot", "0")
        self.assertEqual(self.data()["slot"], 0)

    def test_control_characters_are_escaped_and_survive_a_rewrite(self):
        weird = "a\fb\x1bc\x08"
        self.run_sh("begin", "7", "-", "plan")
        self.run_sh("set", "7", "-", "branch", weird)
        self.assertEqual(self.data()["branch"], weird)
        self.run_sh("set", "7", "-", "slot", "1")
        self.assertEqual(self.data()["branch"], weird)

    def test_issue_is_fetched_only_to_fill_what_is_null(self):
        log = self.tmp / "gh.log"
        self.env["FAKE_LOG"] = str(log)
        self.fake_issue(title="From GitHub", labels="")
        self.run_sh("begin", "7", "-", "plan")
        self.assertEqual(self.data()["issue"]["title"], "From GitHub")
        self.assertIsNone(self.data()["issue"]["type"])
        self.run_sh("set", "7", "-", "issue.title", "Mine")
        self.run_sh("begin", "7", "-", "build")  # title and url set, type null: no gh call
        self.assertEqual(len(log.read_text().splitlines()), 1)
        self.assertEqual(self.data()["issue"]["title"], "Mine")
        self.run_sh("begin", "7", "-", "plan")  # plan fetches again but overwrites nothing
        self.assertEqual(len(log.read_text().splitlines()), 2)
        self.assertEqual(self.data()["issue"]["title"], "Mine")

    def test_crlf_from_gh_does_not_hide_the_labels(self):
        self.env["FAKE_EOL"] = "\r"
        self.fake_issue(labels="bug")
        self.run_sh("begin", "7", "-", "plan")
        self.assertEqual(self.data()["issue"]["type"], "bug")

    def test_build_keeps_branch_and_worktree_when_git_has_none(self):
        self.run_sh("begin", "7", "-", "plan")
        self.run_sh("set", "7", "-", "branch", "feat/keep")
        self.run_sh("set", "7", "-", "worktree", "C:/keep")
        self.run_sh("begin", "7", "-", "build")  # cwd is not a git checkout
        d = self.data()
        self.assertEqual((d["branch"], d["worktree"]), ("feat/keep", "C:/keep"))

    def test_a_lock_taken_over_is_not_released_by_its_old_holder(self):
        lock = self.root / "7" / ".run.json.lock"
        lock.mkdir()
        (lock / "owner").write_text("999999\n")
        p = self.run_sh("begin", "7", "-", "plan")
        self.assertIn("taking it over", p.stderr)
        self.assertFalse(lock.exists())

    def test_a_file_without_a_schema_line_is_backed_up_and_rebuilt(self):
        f = self.root / "7" / "run.json"
        f.write_text("not json\n", encoding="utf-8")
        p = self.run_sh("begin", "7", "-", "plan")
        self.assertIn("unreadable", p.stderr)
        self.assertEqual((self.root / "7" / "run.json.unreadable").read_text(encoding="utf-8"), "not json\n")
        self.assertEqual(self.data()["stage"], "plan")

    def test_schema_and_examples(self):
        self.assertLessEqual(schema_check.keywords_used(SCHEMA), schema_check.KEYWORDS)
        with self.assertRaises(ValueError):
            schema_check.validate({}, {"oneOf": []})
        examples = sorted((SCHEMA_DIR / "examples").glob("*.json"))
        self.assertEqual([p.name for p in examples], ["backfilled.json", "interactive.json", "lane.json", "parked-lane.json"])
        try:
            import jsonschema
        except ImportError:
            jsonschema = None
        for p in examples:
            text = p.read_text(encoding="utf-8")
            self.assertEqual(schema_check.validate(json.loads(text), SCHEMA), [], p.name)
            self.assertTrue(schema_check.layout_ok(text), p.name)
            if jsonschema:
                jsonschema.validate(json.loads(text), SCHEMA)
        base = json.loads((SCHEMA_DIR / "examples" / "lane.json").read_text(encoding="utf-8"))

        def mutate(fn):
            d = copy.deepcopy(base); fn(d)
            errs = schema_check.validate(d, SCHEMA)
            self.assertTrue(errs)
            if jsonschema:
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(d, SCHEMA)
        mutate(lambda d: d.update(extra=1))
        mutate(lambda d: d.update(outcome="merged"))
        mutate(lambda d: d.pop("sessions"))
        mutate(lambda d: d.update(slot=-1))
        mutate(lambda d: d["pr"].update(draft="no"))
        mutate(lambda d: d["issue"].update(type="Feature"))


if __name__ == "__main__":
    unittest.main()
