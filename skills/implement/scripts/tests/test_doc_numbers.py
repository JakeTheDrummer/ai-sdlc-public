"""Tests for doc_numbers.py: numbered doc entries kept unique across branches."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "doc_numbers.py"

DOC = """# Decisions

| # | Question | Answer |
| --- | --- | --- |
| 1 | First | yes |
| 2 | Second | no |

## Open questions

3. **Open:** still open?
"""

CONFIG = {
    "repo": "Owner/app", "default_branch": "master",
    "docs": {"files": [], "numbered": [
        {"path": "docs/DECISIONS.md", "patterns": [r"^\| (\d+) \|", r"^(\d+)\. "]}]},
}


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(f"git {args}: {r.stderr}")
    return r.stdout


class NumbersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        self._env = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.addCleanup(self._restore)
        self.origin = self.tmp / "origin.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "master", str(self.origin))
        self.repo = self.tmp / "repo"
        git(self.tmp, "clone", "-q", str(self.origin), str(self.repo))
        git(self.repo, "checkout", "-q", "-b", "master")
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "implement.config.json").write_text(json.dumps(CONFIG))
        (self.repo / "docs").mkdir()
        self.write(DOC)
        self.commit("init")
        git(self.repo, "push", "-q", "-u", "origin", "master")

    def _restore(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # helpers
    def write(self, text):
        (self.repo / "docs" / "DECISIONS.md").write_text(text)

    def add_row(self, n, text="new"):
        doc = (self.repo / "docs" / "DECISIONS.md").read_text()
        self.write(doc.replace("\n## Open", f"| {n} | {text} | x |\n\n## Open", 1))

    def commit(self, msg):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", msg)

    def branch(self, name, *rows, push=True):
        git(self.repo, "checkout", "-q", "-b", name, "master")
        for n in rows:
            self.add_row(n)
        self.commit(name)
        if push:
            git(self.repo, "push", "-q", "-u", "origin", name)
        git(self.repo, "checkout", "-q", "master")

    def run_script(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPT), *args, "--no-fetch"] if args[0] != "used" else
                           [sys.executable, str(SCRIPT), *args],
                           cwd=self.repo, capture_output=True, text=True)
        return r.returncode, r.stdout

    # tests
    def test_next_is_above_every_branch(self):
        self.branch("feat/epic", 4, 5)
        self.assertEqual(self.run_script("next"), (0, "docs/DECISIONS.md 6\n"))

    def test_next_counts_local_branches_and_the_checkout(self):
        self.branch("feat/lane", 4, push=False)
        self.add_row(7)  # uncommitted here
        self.assertEqual(self.run_script("next"), (0, "docs/DECISIONS.md 8\n"))

    def test_check_ok_when_numbers_differ(self):
        self.branch("feat/epic", 4)
        git(self.repo, "checkout", "-q", "-b", "feat/mine")
        self.add_row(5)
        self.assertEqual(self.run_script("check"), (0, "ok\n"))

    def test_check_finds_a_clash_with_another_branch(self):
        self.branch("feat/epic", 4, 5)
        git(self.repo, "checkout", "-q", "-b", "feat/mine")
        self.add_row(4)
        code, out = self.run_script("check")
        self.assertEqual(code, 1)
        self.assertIn("clash docs/DECISIONS.md 4: also added on feat/epic, origin/feat/epic", out)
        self.assertIn("free: docs/DECISIONS.md 6", out)

    def test_check_finds_a_clash_with_the_default_branch_moving_on(self):
        git(self.repo, "checkout", "-q", "-b", "feat/mine")
        self.add_row(4)
        self.commit("mine")
        git(self.repo, "checkout", "-q", "master")
        self.add_row(4, "merged meanwhile")
        self.commit("other")
        git(self.repo, "push", "-q", "origin", "master")
        git(self.repo, "checkout", "-q", "feat/mine")
        code, out = self.run_script("check")
        self.assertEqual(code, 1)
        self.assertEqual(out.count("clash "), 1)
        self.assertIn("origin/master", out)

    def start_merge_of_master(self, mine, theirs):
        """feat/mine adds `mine`, master moves on with `theirs`, and the merge is left uncommitted."""
        git(self.repo, "checkout", "-q", "-b", "feat/mine")
        (self.repo / "other.txt").write_text("x")
        if mine:
            self.write((self.repo / "docs" / "DECISIONS.md").read_text() + f"\n{mine}. **Open:** mine?\n")
        self.commit("mine")
        git(self.repo, "checkout", "-q", "master")
        for n in theirs:
            self.add_row(n, "merged meanwhile")
        self.commit("other")
        git(self.repo, "push", "-q", "origin", "master")
        git(self.repo, "checkout", "-q", "feat/mine")
        git(self.repo, "merge", "-q", "--no-commit", "--no-ff", "master")

    def test_an_uncommitted_merge_brings_no_clash(self):
        self.start_merge_of_master(6, [4, 5])
        self.assertEqual(self.run_script("check"), (0, "ok\n"))

    def test_a_real_clash_shows_during_an_uncommitted_merge(self):
        self.start_merge_of_master(4, [4, 5])
        code, out = self.run_script("check")
        self.assertEqual(code, 1)
        self.assertIn("duplicate docs/DECISIONS.md 4", out)
        self.assertNotIn("DECISIONS.md 5:", out)

    def test_own_pushed_branch_is_not_a_clash(self):
        git(self.repo, "checkout", "-q", "-b", "feat/mine")
        self.add_row(4)
        self.commit("mine")
        git(self.repo, "push", "-q", "-u", "origin", "feat/mine")
        self.assertEqual(self.run_script("check"), (0, "ok\n"))

    def test_child_of_an_epic_does_not_clash_with_the_epic(self):
        self.branch("feat/epic", 4)
        git(self.repo, "checkout", "-q", "-b", "feat/child", "feat/epic")
        self.add_row(5)
        self.assertEqual(self.run_script("check"), (0, "ok\n"))

    def test_new_duplicate_is_flagged_and_old_one_left_alone(self):
        self.add_row(2, "old duplicate")
        self.commit("old dup")
        git(self.repo, "push", "-q", "origin", "master")
        git(self.repo, "checkout", "-q", "-b", "feat/mine")
        self.assertEqual(self.run_script("check"), (0, "ok\n"))
        self.add_row(1, "new duplicate")
        code, out = self.run_script("check")
        self.assertEqual(code, 1)
        self.assertIn("duplicate docs/DECISIONS.md 1: lines", out)
        self.assertNotIn("duplicate docs/DECISIONS.md 2", out)

    def test_used_lists_numbers(self):
        self.assertEqual(self.run_script("used", "WORKTREE"), (0, "1\n2\n3\n"))

    def test_skipped_without_numbered_docs(self):
        cfg = dict(CONFIG, docs={"files": []})
        (self.repo / ".claude" / "implement.config.json").write_text(json.dumps(cfg))
        code, out = self.run_script("check")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("skipped:"))


if __name__ == "__main__":
    unittest.main()
