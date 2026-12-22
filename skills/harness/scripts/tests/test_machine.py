"""Tests for the harness's machine settings. Run: python -m unittest discover -s skills/harness/scripts/tests"""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
BASH = shutil.which("bash")
CONFIG = {
    "slots": 3, "port_base": 5100, "port_block": 100,
    "worktrees": {"1": ".claude/worktrees/slot-1", "3": ".claude/worktrees/slot-3"},
    "ports": {"web": 80}, "env": {"DB_NAME": "app_s{slot}"},
    "budget": {"cpu": 12, "ram_gb": 24},
    "jobs": {"jest": {"cpu": 4, "ram_gb": 4}, "e2e-web": {"cpu": 6, "ram_gb": 8, "exclusive": True}},
}
AUTONOMY = """auto_merge:
  enabled: true
wip_limit: 2   # lanes at once
budget:        # what a day may cost
  per_slice_usd: 30   # a slice
  per_day_usd: 120
lane_model: sonnet
"""


class Machine(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name).resolve()
        self.repo, self.home = self.tmp / "app", self.tmp / "home"
        (self.repo / ".claude" / "product").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.env = {**os.environ, "REPO": "Owner/app", "IMPLEMENT_HOME": str(self.home)}
        self.root = self.home / "Owner" / "app"
        self.file = self.root / "machine.json"

    def project(self, config=CONFIG, autonomy=AUTONOMY):
        (self.repo / ".claude" / "harness.config.json").write_text(json.dumps(config), encoding="utf-8")
        (self.repo / ".claude" / "product" / "autonomy.yaml").write_text(autonomy, encoding="utf-8")

    def separated(self):
        """A project with its machine settings moved out."""
        self.project({k: v for k, v in CONFIG.items() if k not in ("slots", "worktrees", "budget")},
                     "auto_merge:\n  enabled: true\n")

    def run_it(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(SCRIPTS / "machine.py"), *args], cwd=self.repo, env=self.env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return (p.stdout if ok else p.stderr).strip()

    def bash(self, script, *args, ok=True):
        p = subprocess.run([BASH, str(SCRIPTS / script), *args], cwd=self.repo, env=self.env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def derived(self):
        return (self.root / "harness" / "harness.env").read_text(encoding="utf-8").splitlines()

    def test_committed_values_hold_until_the_machine_has_its_own(self):
        self.project()
        self.assertEqual(self.run_it("get", "lanes"), "2")
        self.assertEqual(self.run_it("get", "slots"), "3")
        self.assertEqual(self.run_it("get", "spend.per_day_usd"), "120")
        self.assertEqual(self.run_it("get", "lane_model"), "sonnet")
        self.run_it("set", "lanes=5", "spend.per_day_usd=12.5")
        self.assertEqual(self.run_it("get", "lanes"), "5")
        self.assertEqual(self.run_it("get", "slots"), "5")
        self.assertEqual(self.run_it("get", "spend.per_day_usd"), "12.5")
        self.assertEqual(self.run_it("get", "spend.per_slice_usd"), "30")
        self.run_it("unset", "lanes")
        self.assertEqual(self.run_it("get", "lanes"), "2")

    def test_a_project_without_them_runs_one_lane_within_the_default_spend(self):
        self.separated()
        self.assertEqual(self.run_it("get", "lanes"), "1")
        self.assertEqual(self.run_it("get", "spend.per_slice_usd"), "15")
        self.run_it("derive")
        self.assertIn("SLOTS=1", self.derived())
        self.assertIn("BUDGET_CPU=0", self.derived())

    def test_an_inline_budget_is_read(self):
        self.project(autonomy="budget: { per_slice_usd: 7, per_day_usd: 70 }  # x\n")
        self.assertEqual(self.run_it("get", "spend.per_slice_usd"), "7")
        self.assertEqual(self.run_it("get", "spend.per_day_usd"), "70")

    def test_adopt_keeps_todays_values_after_the_project_drops_them(self):
        self.project()
        self.run_it("adopt")
        self.separated()
        self.run_it("derive")
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {
            "lanes": 2, "slots": 3, "budget": {"cpu": 12, "ram_gb": 24}, "worktrees": CONFIG["worktrees"],
            "spend": {"per_slice_usd": 30, "per_day_usd": 120}, "lane_model": "sonnet"})
        self.assertEqual(self.run_it("get", "spend.per_day_usd"), "120")
        self.assertIn("already there", self.run_it("adopt", ok=False))

    def test_derived_settings(self):
        self.project()
        self.run_it("set", "lanes=3", "jobs.jest.cpu=2")
        for line in ("SLOTS=3", "PORT_BASE=5100", "PORT_BLOCK=100", "WORKTREE_1='.claude/worktrees/slot-1'",
                     "HPORT_WEB=80", "HENV_DB_NAME='app_s{slot}'", "BUDGET_CPU=12", "JOB_JEST_CPU=2",
                     "JOB_JEST_RAM_GB=4", "JOB_E2E_WEB_EXCLUSIVE=1"):
            self.assertIn(line, self.derived())

    def test_rules_and_bad_values_are_refused_and_nothing_is_written(self):
        self.project()
        for bad in ("auto_merge.enabled=true", "lanes=0", "lanes=two", "slots=0", "budget.cpu=1.5", "spend.per_day_usd=-1",
                    "spend.per_day_usd=nan", "spend.per_day_usd=inf", "jobs.jest.exclusive=0", "jobs.nope.cpu=1",
                    "lane_model=gpt", "worktrees.x=a", "lanes="):
            self.run_it("set", bad, ok=False)
        self.assertFalse(self.file.exists())

    def test_a_hand_edit_with_a_rule_in_it_is_refused(self):
        self.project()
        self.root.mkdir(parents=True)
        self.file.write_text('{"lanes": 1, "auto_merge": {"enabled": true}}', encoding="utf-8")
        self.assertIn("unknown key auto_merge", self.run_it("show", ok=False))

    def test_works_without_a_harness(self):
        self.assertIn("nothing to derive", self.run_it("set", "lanes=2"))
        self.assertEqual(self.run_it("get", "lanes"), "2")

    @unittest.skipUnless(BASH, "bash not found")
    def test_scripts_follow_the_machine_file(self):
        self.separated()
        self.run_it("set", "lanes=2", "budget.cpu=8")
        self.assertEqual(len(self.bash("slot.sh", "list").strip().splitlines()), 3)
        self.assertIn("cpu 8", self.bash("budget.sh", "status"))
        self.file.write_text('{"lanes": 4}', encoding="utf-8")
        self.assertIn("machine.json changed", self.bash("slot.sh", "list", ok=False))
        self.run_it("derive")
        self.assertEqual(len(self.bash("slot.sh", "list").strip().splitlines()), 5)

    @unittest.skipUnless(BASH, "bash not found")
    def test_lanes_cannot_drop_below_a_held_slot(self):
        self.separated()
        self.run_it("set", "lanes=2")
        for name in ("a", "b"):
            (self.repo / name).mkdir()
            self.bash("slot.sh", "acquire", str(self.repo / name))
        self.assertIn("slot 2 is held", self.run_it("set", "lanes=1", ok=False))
        self.assertEqual(self.run_it("get", "lanes"), "2")
        self.run_it("set", "lanes=1", "slots=2")  # fewer lanes, with the parked one keeping its slot
        self.assertEqual((self.run_it("get", "lanes"), self.run_it("get", "slots")), ("1", "2"))
        self.assertIn("at least the number of lanes", self.run_it("set", "lanes=3", ok=False))
        self.assertIn("slot 2 is held", self.run_it("unset", "slots", ok=False))
        self.bash("slot.sh", "release", "2")
        self.run_it("unset", "slots")
        self.run_it("set", "lanes=1")


if __name__ == "__main__":
    unittest.main()
