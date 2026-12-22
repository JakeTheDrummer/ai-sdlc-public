"""Tests for dashboard.py. Run: python -m unittest discover -s skills/deliver/scripts/tests"""
import contextlib, csv, importlib.util, io, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "dashboard.py"
spec = importlib.util.spec_from_file_location("deliver_dashboard", SCRIPT)
dashboard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dashboard)
REPO = "Owner/app"

GOALS = """# Ordered: the first goal is worked first.
goals:
  - id: G1
    outcome: >-
      A person can fire up a shell: the server,
      and the UI
    done_when:
      - "#71 closed"       # the setup
      - '#72 closed'
      - "check: npm test -- --grep \\"a #b\\""
    requirements:
      - id: R1
        text: "status: not this one"
        covered_by: [71]
    untracked: []
    epics: [9, 10]
    status: active
  - id: G2
    outcome: The rest of phase 1   # later
    epics:
    - 11
    status: paused
wip_limit: 1
budget:
  per_day_usd: 60
"""


def quiet(fn, *a, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*a, **kw)
    return result, out.getvalue()


class Goals(unittest.TestCase):
    def test_reads_the_fields_goals_csv_needs(self):
        goals = dashboard.read_goals(GOALS)
        self.assertEqual([g["id"] for g in goals], ["G1", "G2"])
        self.assertEqual(goals[0]["outcome"], "A person can fire up a shell: the server, and the UI")
        self.assertEqual(goals[0]["done_when"], ["#71 closed", "#72 closed", 'check: npm test -- --grep "a #b"'])
        self.assertEqual((goals[0]["epics"], goals[0]["status"]), (["9", "10"], "active"))
        self.assertEqual((goals[1]["outcome"], goals[1]["epics"]), ("The rest of phase 1", ["11"]))
        self.assertEqual(dashboard.read_goals("goals: []\nwip_limit: 1\n"), [])
        self.assertEqual(dashboard.read_goals("goals:\n# none yet\n"), [])
        with self.assertRaises(ValueError):
            dashboard.read_goals("wip_limit: 1\n")

    def test_counts_checks_and_keeps_updated_when_nothing_changed(self):
        goals = dashboard.read_goals(GOALS)
        closed = lambda repo, n: n == "71"
        rows = dashboard.goal_rows(REPO, goals, [], {}, closed)
        self.assertEqual([(r["id"], r["epics"], r["checks_met"], r["checks_total"]) for r in rows],
                         [("G1", "#9 #10", "1", "3"), ("G2", "#11", "0", "0")])
        old = [dict(r, updated="2020-01-01T00:00:00Z") for r in rows]
        again = dashboard.goal_rows(REPO, goals, old, {}, closed)
        self.assertEqual({r["updated"] for r in again}, {"2020-01-01T00:00:00Z"})
        passed = dashboard.goal_rows(REPO, goals, old, {"G1": 5}, closed)
        self.assertEqual(passed[0]["checks_met"], "2")   # never more than the goal's check: entries
        self.assertNotEqual(passed[0]["updated"], "2020-01-01T00:00:00Z")
        goals[0]["status"] = "done"
        self.assertEqual(dashboard.goal_rows(REPO, goals, old, {}, closed)[0]["checks_met"], "3")

    def test_an_issue_gh_cannot_read_keeps_the_old_count(self):
        goals = dashboard.read_goals(GOALS)
        rows, out = quiet(dashboard.goal_rows, REPO, goals, [{"id": "G1", "checks_met": "2"}], {},
                          lambda repo, n: None)
        self.assertEqual(rows[0]["checks_met"], "2")
        self.assertIn("gh could not read", out)


@unittest.skipUnless(shutil.which("git"), "git not found")
class Refresh(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        tmp = Path(td.name)
        self.home, self.checkout, self.staging = tmp / "home", tmp / "checkout", tmp / "staging"
        self.root = self.home / "Owner" / "app"
        (self.checkout / ".claude" / "product").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.checkout)], check=True)
        # Only check: entries, so no test calls gh.
        (self.checkout / ".claude" / "product" / "goals.yaml").write_text(
            "goals:\n  - id: G1\n    outcome: Shell\n    done_when: [\"check: true\"]\n    status: active\n",
            encoding="utf-8")
        (self.root / "deliver").mkdir(parents=True)
        (self.root / "deliver" / "lanes.csv").write_text(
            ",".join(dashboard.usage.LANE_FIELDS) + f"\n{REPO},1,1,7,7,build,running,2026-01-01T00:00:00Z,s,,,\n",
            encoding="utf-8")
        shots = self.root / "7" / "usage" / "7-img"
        shots.mkdir(parents=True)
        for i, name in enumerate(("01-home.png", "02-dark.png", "03-extra.png")):
            (shots / name).write_bytes(b"png%d" % i)
        usage_row = {k: "" for k in dashboard.usage.CSV_FIELDS}
        usage_row.update(repo=REPO, issue="7", slice="7", start="2026-01-01T00:00:00Z", total_cost="1.0")
        with open(self.root / "usage.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=dashboard.usage.CSV_FIELDS)
            w.writeheader()
            w.writerow(usage_row)
        self.env = dict(os.environ, IMPLEMENT_HOME=str(self.home), AI_SDLC_STAGING=str(self.staging),
                        CLAUDE_CONFIG_DIR=str(tmp / "claude"))
        self.env.pop("CLAUDE_CODE_SESSION_ID", None)

    def run_dashboard(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(SCRIPT), *args, "--repo", REPO, "--checkout", str(self.checkout)],
                           capture_output=True, text=True, encoding="utf-8", env=self.env)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def rows(self, path):
        with open(path, encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def test_refresh_then_record_pictures_then_clean(self):
        out = self.run_dashboard("refresh", "--no-audit", "--checks-passed", "G1=1")
        staged = self.staging / "dashboard"
        self.assertIn("goals.csv: G1 1/1", out)
        self.assertIn("usage director failed (carrying on)", out)   # no session here
        self.assertIn("rollup: 1 slices", out)
        self.assertIn("pictures: 0 in images-up.csv, 2 to upload", out)
        self.assertRegex(out, r"page_version: \d+\.\d+\.\d+\+[0-9a-f]{8}\b")
        self.assertRegex(out, r"updated.at: \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
        self.assertEqual(self.rows(staged / "goals.csv")[0]["checks_met"], "1")
        names = sorted(p.name for p in (staged / "pictures").iterdir())
        self.assertEqual(len(names), 2)
        for name in dashboard.UPLOADS:
            self.assertTrue((staged / name).is_file(), name)

        # Git Bash turns "/_blob/x" in an argument into a Windows path; both spellings work.
        pairs = [f"{names[0]}=/_blob/aaa111", f"{names[1].split('.')[0]}=C:/Program Files/Git/_blob/bbb222"]
        out = self.run_dashboard("pictures", *pairs)
        self.assertIn("pictures: 2 in images-up.csv, 0 to upload", out)
        self.assertEqual(sorted(r["url"] for r in self.rows(staged / "images-up.csv")),
                         ["/_blob/aaa111", "/_blob/bbb222"])
        cache = (self.root / "dashboard-assets.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual([len(l.split("\t")) for l in cache], [3, 3])
        self.assertFalse((staged / "pictures").exists())

        self.assertIn("0 to upload", self.run_dashboard("refresh", "--no-audit"))
        self.run_dashboard("pictures", "nothing=/_blob/x", ok=False)
        self.run_dashboard("clean")
        self.assertFalse(staged.exists())

    def test_a_page_changed_without_a_new_version_reads_as_changed(self):
        page = '<meta name="ai-sdlc-dashboard-page" content="1.2.3"><p>one</p>'
        self.assertTrue(dashboard.page_version(page).startswith("1.2.3+"))
        self.assertEqual(dashboard.page_version(page), dashboard.page_version(page))
        self.assertNotEqual(dashboard.page_version(page), dashboard.page_version(page.replace("one", "two")))

    def test_refresh_leaves_a_slice_session_out_of_the_directors(self):
        (self.root / "7" / "usage-marks.tsv").write_text(
            "# ts\tsession\tslice\tstage\tbranch\tskill_version\tskill_sha\n"
            "2026-01-01T00:00:00Z\ts-7\t7\tplan\tmaster\t1.0.0\tabc\n", encoding="utf-8")
        registry = self.root / "deliver" / "director-sessions.tsv"
        self.env["CLAUDE_CODE_SESSION_ID"] = "s-7"
        self.assertIn("usage director: skipped", self.run_dashboard("refresh", "--no-audit"))
        self.assertFalse(registry.exists())
        # A session with no marks, or one already registered, counts as the director as before.
        self.env["CLAUDE_CODE_SESSION_ID"] = "s-8"
        self.assertNotIn("skipped", self.run_dashboard("refresh", "--no-audit"))
        registry.parent.mkdir(exist_ok=True)
        registry.write_text("# ts\tsession\tgoal\tgoal_uid\n2026-01-01T00:00:00Z\ts-7\tG1\t\n", encoding="utf-8")
        self.env["CLAUDE_CODE_SESSION_ID"] = "s-7"
        self.assertNotIn("skipped", self.run_dashboard("refresh", "--no-audit"))


if __name__ == "__main__":
    unittest.main()
