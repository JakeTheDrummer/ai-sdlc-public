"""Tests for breakdown.py. Run: python -m pytest skills/implement/scripts/tests/test_breakdown.py"""
import importlib.util, io, json, os, tempfile, textwrap, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("breakdown", HERE.parent / "breakdown.py")
bd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bd)

BREAKDOWN = textwrap.dedent("""\
    # Receipts — ticket breakdown

    ## Parent: Receipts
    People upload a receipt and split it.

    ## Tickets

    ### 1. Store receipts  (Size: M · Priority: P0 · Depends on: none)
    Implements: FR-1
    Part of: #<parent>
    Depends on: none

    Keep the uploaded file and its owner.

    **Acceptance criteria**
    - [ ] A receipt is stored with its owner

    **Verification**
    - API test uploads and reads one back

    ### 3. Split a receipt  (Size: S · Priority: P1 · Depends on: #2)
    Part of: #<parent>
    Depends on: #2, #93 (existing)

    Design: follows the expense form

    **Acceptance criteria**
    - [ ] The split adds up to the total

    ### 2. Read receipts  (Size: L · Priority: P0 · Type: chore)
    Part of: #<parent>
    Depends on: #1

    **Acceptance criteria**
    - [ ] Totals are read from the image

    **Verification**
    - Fixture images give their totals
    """)

# A stand-in for gh: logs each call, answers issue create with a new URL, label list with one label.
FAKE_GH = textwrap.dedent("""\
    import json, os, sys
    log = os.environ["FAKE_GH_LOG"]
    args = sys.argv[1:]
    calls = json.load(open(log)) if os.path.exists(log) else []
    body = ""
    if "--body-file" in args:
        body = open(args[args.index("--body-file") + 1], encoding="utf-8").read()
    calls.append({"args": args, "body": body})
    json.dump(calls, open(log, "w"))
    if args[:2] == ["issue", "create"]:
        n = 100 + sum(1 for c in calls if c["args"][:2] == ["issue", "create"])
        print(f"https://github.com/o/r/issues/{n}")
    elif args[:2] == ["label", "list"]:
        print("enhancement")
    """)


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = bd.main(list(argv))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


class Parse(unittest.TestCase):
    def setUp(self):
        self.b = bd.parse(BREAKDOWN)
        self.t = {t["key"]: t for t in self.b["tickets"]}

    def test_parent_and_tickets(self):
        self.assertEqual(self.b["parent"]["title"], "Receipts")
        self.assertIn("upload a receipt", self.b["parent"]["body"])
        self.assertEqual(sorted(self.t), [1, 2, 3])

    def test_meta_and_type(self):
        self.assertEqual((self.t[1]["size"], self.t[1]["priority"]), ("M", "P0"))
        self.assertEqual(self.t[2]["type"], "chore")
        self.assertEqual(self.t[1]["type"], "")

    def test_dependencies_inside_and_existing(self):
        self.assertEqual(self.t[3]["depends"], [2])
        self.assertEqual(self.t[3]["existing"], [93])
        self.assertEqual(self.t[1]["depends"], [])

    def test_order_follows_dependencies(self):
        seq, errs = bd.order(self.b["tickets"])
        self.assertEqual([t["key"] for t in seq], [1, 2, 3])
        self.assertEqual(errs, [])

    def test_gaps(self):
        self.assertEqual(bd.gaps(self.t[1]), [])
        self.assertEqual(bd.gaps(self.t[3]), ["R2 no Verification"])

    def test_cycle_is_an_error(self):
        b = bd.parse(BREAKDOWN.replace("Depends on: none\n\nKeep", "Depends on: #3\n\nKeep"))
        self.assertTrue(any("cycle" in e for e in bd.problems(b)))

    def test_body_rewrites_links(self):
        body = bd.child_body(self.t[3], 50, {1: 51, 2: 52})
        self.assertIn("Part of: #50", body)
        self.assertIn("Depends on: #52, #93", body)
        self.assertIn("## Acceptance criteria", body)
        self.assertIn("Design: follows the expense form", body)
        self.assertIn("Size: S · Priority: P1", body)
        self.assertNotIn("#<parent>", body)


class Commands(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        d = Path(self.dir.name)
        self.file = d / "breakdown.md"
        self.file.write_text(BREAKDOWN, encoding="utf-8")
        fake = d / "gh.py"
        fake.write_text(FAKE_GH, encoding="utf-8")
        self.log = d / "calls.json"
        os.environ["AI_SDLC_GH"] = str(fake)
        os.environ["FAKE_GH_LOG"] = str(self.log)

    def tearDown(self):
        os.environ.pop("AI_SDLC_GH", None)
        os.environ.pop("FAKE_GH_LOG", None)
        self.dir.cleanup()

    def calls(self):
        return json.loads(self.log.read_text()) if self.log.exists() else []

    def test_check_lists_gaps_without_gh(self):
        code, out, _ = run("check", str(self.file))
        self.assertEqual(code, 0)
        self.assertIn("R2 no Verification", out)
        self.assertEqual(self.calls(), [])

    def test_dry_run_calls_nothing(self):
        code, out, _ = run("raise", str(self.file), "--repo", "o/r", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("would raise parent: Receipts", out)
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.file.with_name("breakdown.md.issues.json").exists())

    def test_raise_in_order_with_real_numbers(self):
        code, out, err = run("raise", str(self.file), "--repo", "o/r", "--label", "receipts")
        self.assertEqual(code, 0, err)
        creates = [c for c in self.calls() if c["args"][:2] == ["issue", "create"]]
        self.assertEqual([c["args"][c["args"].index("--title") + 1] for c in creates],
                         ["Receipts", "Store receipts", "Read receipts", "Split a receipt"])
        # parent 101; tickets 1, 2, 3 are 102, 103, 104
        self.assertIn("Depends on: #103, #93", creates[3]["body"])
        self.assertIn("Part of: #101", creates[1]["body"])
        self.assertIn("chore,receipts", creates[2]["args"])
        labels = [c["args"][2] for c in self.calls() if c["args"][:2] == ["label", "create"]]
        self.assertEqual(sorted(labels), ["chore", "receipts"])
        edit = [c for c in self.calls() if c["args"][:2] == ["issue", "edit"]][0]
        self.assertIn("- [ ] #104 Split a receipt", edit["body"])
        self.assertIn("#3\t104\t", out)

    def test_second_run_raises_nothing_new(self):
        run("raise", str(self.file), "--repo", "o/r")
        before = len([c for c in self.calls() if c["args"][:2] == ["issue", "create"]])
        code, _, _ = run("raise", str(self.file), "--repo", "o/r")
        after = len([c for c in self.calls() if c["args"][:2] == ["issue", "create"]])
        self.assertEqual((code, before, after), (0, 4, 4))

    def test_existing_parent_is_not_edited(self):
        code, _, _ = run("raise", str(self.file), "--repo", "o/r", "--parent", "#7")
        self.assertEqual(code, 0)
        creates = [c for c in self.calls() if c["args"][:2] == ["issue", "create"]]
        self.assertEqual(len(creates), 3)
        self.assertIn("Part of: #7", creates[0]["body"])
        self.assertFalse([c for c in self.calls() if c["args"][:2] == ["issue", "edit"]])

    def test_repo_must_be_owner_name(self):
        code, _, _ = run("raise", str(self.file), "--repo", "G:/repos/x")
        self.assertNotEqual(code, 0)


class LaneSlot(unittest.TestCase):
    def test_usage_lane_slot(self):
        spec = importlib.util.spec_from_file_location("usage", HERE.parent / "usage.py")
        u = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(u)
        self.assertEqual(u.lane_slot("slot 2 (worktree G:/repos/x/.claude/worktrees/x-22)"), "2")
        self.assertEqual(u.lane_slot("1"), "1")
        self.assertEqual(u.lane_slot(""), "")


if __name__ == "__main__":
    unittest.main()
