"""Tests for state.json, written by state.py. Run: python -m unittest discover -s skills/deliver/scripts/tests"""
import copy, csv, datetime as dt, importlib.util, io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "state.py"
SCHEMA_DIR = HERE.parents[1] / "schema"
spec = importlib.util.spec_from_file_location(
    "schema_check", HERE.parents[2] / "implement" / "scripts" / "tests" / "schema_check.py")
schema_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(schema_check)
SCHEMA = json.loads((SCHEMA_DIR / "state.schema.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(HERE))
import test_state  # noqa: E402  (the STATE and LANES fixtures)

REPO = "Owner/app"
TIME = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
VOLATILE = ("writer", "repo", "updatedAt")


def now_block(**lines):
    body = "\n".join(f"- {k.replace('_', ' ')}: {v}" for k, v in lines.items())
    return f"# Delivery — {REPO}\n\n## Now\n{body}\n\n## Waves\n\n## Lanes\n\n## Log\n"


# Now sections in the older forms the backfill has to read.
LARGE = now_block(
    Goal="G2 — The owner starts…",
    Launch="approved 2026-12-04 (proposal: launch-2026-12-04.md); D-14-1..8 and D-19-1 all (a)",
    **{"Auto-merge": "on for low-risk PRs; no daily CI for now (owner 2026-12-04)"},
    Dispatching="yes",
    **{"Spend_today": "$120.5 of $250 (slices; director not counted)", "Last_tick": "2026-12-04T17:17:16Z"})
SMALL = now_block(Goal="G1 — first version", **{"Auto-merge": "off", "Spend_today": "$6.25 of $60 (lanes)",
                                                      "Last_tick": "none"})


def doc_of(**over):
    base = {"schema": 1, "goal": None, "launch": None, "autoMerge": {"on": True, "reason": None},
            "dispatching": {"on": True, "reason": None},
            "spendToday": {"usd": None, "limitUsd": None, "date": None}, "lastTick": None}
    base.update(over)
    if "goals" not in over:   # an older state.md's one goal, picked by the director
        base["goals"] = [dict(base["goal"], slots=[], by="director")] if base["goal"] else []
    return base


class StateJson(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = Path(td.name)
        self.root = self.home / "Owner" / "app"
        self.deliver = self.root / "deliver"

    # ---- helpers ----
    def run_state(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(SCRIPT), *args, "--repo", REPO], capture_output=True, text=True,
                           encoding="utf-8", env=dict(os.environ, IMPLEMENT_HOME=str(self.home)))
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        if ok:
            self.assertEqual(schema_check.validate(self.doc(), SCHEMA), [])
        return p.stdout + p.stderr

    def seed(self, state=test_state.STATE, lanes=test_state.LANES):
        self.deliver.mkdir(parents=True, exist_ok=True)
        (self.deliver / "state.md").write_bytes(state.encode("utf-8"))
        if lanes is not None:
            (self.deliver / "lanes.csv").write_bytes(lanes.encode("utf-8"))

    def doc(self):
        return json.loads((self.deliver / "state.json").read_text(encoding="utf-8"))

    def fields(self):
        return {k: v for k, v in self.doc().items() if k not in VOLATILE}

    def md(self):
        return (self.deliver / "state.md").read_text(encoding="utf-8")

    def files(self):
        return {n: (self.deliver / n).read_bytes() if (self.deliver / n).exists() else None
                for n in ("state.md", "lanes.csv", "state.json")}

    def goals(self):
        g = self.root / "goals"
        g.mkdir(parents=True, exist_ok=True)
        (g / "ids.tsv").write_text("# uid\tid\tcreated\n01JEX4M8Q2T5V7W9Y1Z3A5B7C9\tG1\t2026-12-01\n", encoding="utf-8")
        (g / "goals.yaml").write_text("goals:\n  - uid: 01JEX4M8Q2T5V7W9Y1Z3A5B7C9\n    id: G1\n"
                                      "    outcome: A shell the owner can open\n    status: active\n", encoding="utf-8")

    # ---- tests ----
    def test_first_call_on_an_empty_folder_writes_fresh_state(self):
        self.run_state("log", "x")
        fresh = json.loads((SCHEMA_DIR / "examples" / "fresh.json").read_text(encoding="utf-8"))
        self.assertEqual(self.fields(), {k: v for k, v in fresh.items() if k not in VOLATILE})
        self.assertEqual(self.doc()["repo"], REPO)
        self.assertEqual(self.doc()["writer"]["skill"], "deliver")
        self.assertRegex(self.doc()["updatedAt"], f"^{TIME}$")

    def test_each_now_option_sets_its_field_and_line(self):
        self.goals()
        today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        self.run_state("now", "--goal", "G1")
        self.assertIn("- Goal: G1 — A shell the owner can open\n", self.md())
        self.assertEqual(self.doc()["goal"], {"label": "G1", "uid": "01JEX4M8Q2T5V7W9Y1Z3A5B7C9"})
        self.run_state("now", "--goal", "none")
        self.assertIn("- Goal: none\n", self.md())
        self.assertIsNone(self.doc()["goal"])
        self.run_state("now", "--goal", "G7")
        self.assertEqual(self.doc()["goal"], {"label": "G7", "uid": None})
        self.assertIn("- Goal: G7\n", self.md())

        self.run_state("now", "--launch", "proposed", "--proposal", "launch-2026-12-07.md")
        first = self.doc()["launch"]
        self.assertEqual((first["status"], first["proposal"]), ("proposed", "launch-2026-12-07.md"))
        self.assertIn(f"- Launch: proposed {first['at'][:10]} (proposal: launch-2026-12-07.md)\n", self.md())
        self.run_state("now", "--launch", "approved")
        second = self.doc()["launch"]
        self.assertEqual((second["status"], second["proposal"]), ("approved", "launch-2026-12-07.md"))
        self.assertRegex(second["at"], f"^{TIME}$")
        self.run_state("now", "--launch", "approved")   # same status: the time stays
        self.assertEqual(self.doc()["launch"], second)
        self.run_state("now", "--launch", "none")
        self.assertIsNone(self.doc()["launch"])
        self.assertIn("- Launch: none\n", self.md())

        self.run_state("now", "--auto-merge", "paused", "--auto-merge-reason", "daily-ci-failure #4")
        self.assertEqual(self.doc()["autoMerge"], {"on": False, "reason": "daily-ci-failure #4"})
        self.assertIn("- Auto-merge: paused (daily-ci-failure #4)", self.md())
        self.run_state("now", "--auto-merge", "off")
        self.assertEqual(self.doc()["autoMerge"], {"on": False, "reason": None})
        self.assertIn("- Auto-merge: off", self.md())
        self.run_state("now", "--auto-merge", "on")
        self.assertEqual(self.doc()["autoMerge"], {"on": True, "reason": None})
        self.assertIn("- Auto-merge: on", self.md())

        self.run_state("now", "--dispatching", "stopped")
        self.assertEqual(self.doc()["dispatching"], {"on": False, "reason": "stopped"})
        self.assertIn("- Dispatching: stopped (/deliver stop)\n", self.md())
        self.run_state("now", "--dispatching", "budget")
        self.assertEqual(self.doc()["dispatching"], {"on": False, "reason": "budget"})
        self.assertIn(f"- Dispatching: budget reached for {today}\n", self.md())
        self.run_state("now", "--dispatching", "on")
        self.assertEqual(self.doc()["dispatching"], {"on": True, "reason": None})
        self.assertIn("- Dispatching: yes\n", self.md())

        self.run_state("now", "--spend", "6.5", "--limit", "60")
        self.assertEqual(self.doc()["spendToday"], {"usd": 6.5, "limitUsd": 60, "date": today})
        self.assertIn("- Spend today: $6.5 of $60\n", self.md())
        self.run_state("now", "--limit", "80")
        self.assertEqual(self.doc()["spendToday"], {"usd": 6.5, "limitUsd": 80, "date": today})
        self.assertIn("- Spend today: $6.5 of $80\n", self.md())

        self.run_state("now", "--tick")
        last = next(l for l in self.md().splitlines() if l.startswith("- Last tick: "))
        self.assertEqual(self.doc()["lastTick"], last[len("- Last tick: "):])

    def test_bad_options_change_nothing(self):
        self.seed()
        self.run_state("log", "start")
        before = self.files()
        bad = [
            (("--auto-merge", "paused"), "needs"),
            (("--auto-merge", "on", "--auto-merge-reason", "x"), "goes with"),
            (("--dispatching", "paused"), "on, stopped or budget"),
            (("--spend", "-1"), "0 or more"),
            (("--spend", "x"), "number of dollars"),
            (("--launch", "proposed", "--proposal", "a/b.md"), "file name"),
            (("--proposal", "x.md"), "goes with --launch"),
            (("--set", "Spend today=$1"), "typed options"),
        ]
        for args, word in bad:
            out = self.run_state("now", *args, "--log", "should not land", ok=False)
            self.assertIn(word, out, args)
            self.assertEqual(self.files(), before, args)

    def test_lines_no_option_touched_keep_their_words(self):
        self.seed(LARGE, None)
        self.run_state("now", "--tick")
        lines = self.md().splitlines()
        self.assertIn("- Launch: approved 2026-12-04 (proposal: launch-2026-12-04.md); D-14-1..8 and D-19-1 all (a)", lines)
        self.assertIn("- Spend today: $120.5 of $250 (slices; director not counted)", lines)
        self.assertIn("- Auto-merge: on for low-risk PRs; no daily CI for now (owner 2026-12-04)", lines)
        self.assertNotIn("- Last tick: 2026-12-04T17:17:16Z", lines)

    def test_backfill_reads_older_state_md_forms(self):
        cases = {
            "large": (LARGE, doc_of(
                goal={"label": "G2", "uid": None},
                launch={"status": "approved", "at": "2026-12-04", "proposal": "launch-2026-12-04.md"},
                spendToday={"usd": 120.5, "limitUsd": 250, "date": "2026-12-04"},
                lastTick="2026-12-04T17:17:16Z")),
            "small": (SMALL, doc_of(
                goal={"label": "G1", "uid": None}, autoMerge={"on": False, "reason": None},
                spendToday={"usd": 6.25, "limitUsd": 60, "date": None})),
            "plain": (test_state.STATE, doc_of(goal={"label": "G1", "uid": None}, lastTick="2026-01-01T09:00:00Z")),
            "paused and stopped": (now_block(
                Goal="G3 — x", Launch="proposed 2026-12-07T09:30Z (proposal: launch-2026-12-07.md)",
                **{"Auto-merge": "paused (daily-ci-failure #4)", "Spend_today": "$251.3 of $250",
                   "Last_tick": "2026-12-07T10:00:00Z"}, Dispatching="stopped (/deliver stop)"),
                doc_of(goal={"label": "G3", "uid": None},
                       launch={"status": "proposed", "at": "2026-12-07T09:30:00Z", "proposal": "launch-2026-12-07.md"},
                       autoMerge={"on": False, "reason": "daily-ci-failure #4"},
                       dispatching={"on": False, "reason": "stopped"},
                       spendToday={"usd": 251.3, "limitUsd": 250, "date": "2026-12-07"},
                       lastTick="2026-12-07T10:00:00Z")),
            "budget": (now_block(Goal="none", Dispatching="budget reached for 2026-12-07", **{"Auto-merge": "off"}),
                       doc_of(autoMerge={"on": False, "reason": None}, dispatching={"on": False, "reason": "budget"})),
        }
        for name, (state, want) in cases.items():
            with self.subTest(name):
                if self.deliver.exists():
                    for f in self.deliver.iterdir():
                        f.unlink()
                self.seed(state, None)
                self.run_state("log", "backfill check")
                self.assertEqual(self.fields(), {k: v for k, v in want.items() if k not in VOLATILE})
        self.seed(LARGE, None)
        (self.deliver / "state.json").unlink()
        self.run_state("log", "again")
        text = (self.deliver / "state.json").read_text(encoding="utf-8")
        self.assertIn('"limitUsd": 250,', text)
        self.assertIn('"usd": 120.5,', text)

    def test_state_md_is_parsed_only_on_first_touch(self):
        self.seed(LARGE, None)
        self.run_state("log", "first")
        before = self.doc()["autoMerge"]
        (self.deliver / "state.md").write_text(self.md().replace("- Auto-merge: on for", "- Auto-merge: paused (x) for"),
                                               encoding="utf-8")
        self.run_state("log", "y")
        self.assertEqual(self.doc()["autoMerge"], before)

    def test_written_by_renaming_a_temp_file(self):
        with mock.patch.dict(os.environ, {"IMPLEMENT_HOME": str(self.home)}):
            spec = importlib.util.spec_from_file_location("state_fresh", SCRIPT)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            with mock.patch.object(mod.os, "replace", wraps=os.replace) as replace, redirect_stdout(io.StringIO()):
                mod.main(["log", "x", "--repo", REPO])
        pairs = [(Path(c.args[0]), Path(c.args[1])) for c in replace.call_args_list]
        self.assertIn((f".state.json.tmp.{os.getpid()}", "state.json"), [(src.name, dst.name) for src, dst in pairs])
        src, dst = next((s, d) for s, d in pairs if d.name == "state.json")
        self.assertEqual((src.parent, src.parent.name), (dst.parent, "deliver"))
        self.assertEqual(list(self.deliver.glob(".*.tmp.*")), [])
        self.assertEqual(schema_check.validate(self.doc(), SCHEMA), [])

    def test_newer_schema_is_refused(self):
        self.seed()
        self.run_state("log", "first")
        doc = self.doc()
        doc["schema"] = 2
        (self.deliver / "state.json").write_text(json.dumps(doc), encoding="utf-8")
        before = self.files()
        out = self.run_state("now", "--auto-merge", "off", ok=False)
        self.assertIn("newer skill (schema 2)", out)
        self.assertEqual(self.files(), before)

    def test_unreadable_state_json_is_kept_and_rebuilt(self):
        self.seed()
        self.deliver.joinpath("state.json").write_text("{not json", encoding="utf-8")
        out = self.run_state("log", "x")
        self.assertIn("state.json unreadable; kept as state.json.unreadable", out)
        self.assertEqual((self.deliver / "state.json.unreadable").read_text(encoding="utf-8"), "{not json")
        self.assertEqual(self.doc()["goal"], {"label": "G1", "uid": None})
        self.assertEqual(self.doc()["lastTick"], "2026-01-01T09:00:00Z")

    def test_a_failed_rename_of_an_unreadable_file_leaves_state_md_alone(self):
        self.seed()
        self.deliver.joinpath("state.json").write_text("{not json", encoding="utf-8")
        before = self.files()
        with mock.patch.dict(os.environ, {"IMPLEMENT_HOME": str(self.home)}):
            spec = importlib.util.spec_from_file_location("state_fresh2", SCRIPT)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            real = os.replace

            def replace(src, dst):
                if Path(dst).name == "state.json.unreadable":
                    raise PermissionError("in use")
                return real(src, dst)
            with mock.patch.object(mod.os, "replace", replace), mock.patch.object(mod.time, "sleep"), \
                    self.assertRaises(PermissionError):
                mod.main(["log", "x", "--repo", REPO])
        self.assertEqual(self.files(), before)

    def test_the_writer_sets_repo_and_a_damaged_file_never_stays_invalid(self):
        self.seed()
        self.run_state("log", "first")
        doc = self.doc()
        doc.update(repo="Other/thing", autoMerge=None, spendToday="x", lastTick=5)
        (self.deliver / "state.json").write_text(json.dumps(doc), encoding="utf-8")
        self.run_state("log", "second")   # run_state validates the file against the schema
        self.assertEqual(self.doc()["repo"], REPO)
        self.assertEqual(self.doc()["autoMerge"], {"on": True, "reason": None})
        doc["schema"] = 0
        (self.deliver / "state.json").write_text(json.dumps(doc), encoding="utf-8")
        out = self.run_state("log", "third")
        self.assertIn("state.json unreadable", out)
        self.assertTrue((self.deliver / "state.json.unreadable").exists())

    def test_schema_and_examples(self):
        self.assertLessEqual(schema_check.keywords_used(SCHEMA), schema_check.KEYWORDS)
        names = sorted(p.name for p in (SCHEMA_DIR / "examples").glob("*.json"))
        self.assertEqual(names, ["auto-merge-paused.json", "budget-reached.json", "dispatching.json",
                                 "fresh.json", "stopped.json"])
        try:
            import jsonschema
        except ImportError:
            jsonschema = None
        examples = {}
        for n in names:
            text = (SCHEMA_DIR / "examples" / n).read_text(encoding="utf-8")
            doc = json.loads(text)
            examples[n] = doc
            self.assertEqual(schema_check.validate(doc, SCHEMA), [], n)
            self.assertEqual(text, json.dumps(doc, indent=2, ensure_ascii=False) + "\n", n)
            if jsonschema:
                jsonschema.Draft202012Validator(SCHEMA).validate(doc)

        def mutated(change):
            doc = copy.deepcopy(examples["dispatching.json"])
            change(doc)
            return doc
        def drop(key):
            return lambda d: d.pop(key)
        def put(path, value):
            def f(d):
                for k in path[:-1]:
                    d = d[k]
                d[path[-1]] = value
            return f
        for label, change in {
            "extra key": put(["extra"], 1),
            "dispatching.reason paused": put(["dispatching", "reason"], "paused"),
            "missing lastTick": drop("lastTick"),
            "negative spend": put(["spendToday", "usd"], -1),
            "goal without uid": lambda d: d["goal"].pop("uid"),
            "launch.status done": put(["launch", "status"], "done"),
        }.items():
            doc = mutated(change)
            self.assertNotEqual(schema_check.validate(doc, SCHEMA), [], label)
            if jsonschema:
                with self.assertRaises(jsonschema.ValidationError, msg=label):
                    jsonschema.Draft202012Validator(SCHEMA).validate(doc)

    def test_stage_comes_from_run_json_not_run_md(self):
        self.seed()
        d = self.root / "73"
        d.mkdir(parents=True)
        (d / "run.md").write_text("## State\n- Stage: build\n", encoding="utf-8")
        (d / "run.json").write_text(json.dumps({"schema": 1, "stage": "plan"}), encoding="utf-8")
        (d / "run-73-2.json").write_text(json.dumps({"schema": 1, "stage": "build"}), encoding="utf-8")
        self.run_state("lane", "--issue", "73", "--pr", "88")
        self.assertEqual(self.lane("73")["stage"], "plan")
        self.run_state("lane", "--issue", "73", "--slice", "73-2", "--lane", "2", "--status", "running")
        self.assertEqual(self.lane("73", "73-2")["stage"], "build")
        self.run_state("lane", "--issue", "71", "--pr", "77")   # no run.json: the row's stage stays
        self.assertEqual(self.lane("71")["stage"], "merged")

    def lane(self, issue, slice_=None):
        with open(self.deliver / "lanes.csv", encoding="utf-8", newline="") as f:
            return next(r for r in csv.DictReader(f) if r["issue"] == issue and (slice_ is None or r["slice"] == slice_))


if __name__ == "__main__":
    unittest.main()
