"""Tests for decision_pages.py: a page for each decision, with the rule in force at the top."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "decision_pages.py"
CONFIG = {"repo": "Owner/app", "default_branch": "master",
          "docs": {"decisions": {"index": "docs/DECISIONS.md", "dir": "docs/decisions", "max_rule_words": 12}}}
NONE = "No changes since it was decided."


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(f"git {args}: {r.stderr}")
    return r.stdout


def page(n, rule="Backups always run.", history=NONE, status="In force", title="Backups"):
    return (f"# Decision {n}: {title}\n\n- **Status:** {status}\n- **Decided:** 2026-01-0{n}\n\n"
            f"## The rule now\n\n{rule}\n\n## Details and reasons\n\nBecause.\n\n## History\n\n{history}\n")


class PagesTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        git(self.repo, "init", "-q", "-b", "master")
        git(self.repo, "config", "user.name", "t")
        git(self.repo, "config", "user.email", "t@example.com")
        self.config(CONFIG)
        self.put("README.md", "# How\n")
        self.put("001-backups.md", page(1))
        self.put("002-café.md", page(2, "Ask first – always."))
        self.index("001-backups.md", "002-café.md")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "update-ref", "refs/remotes/origin/master", "HEAD")

    # helpers
    def config(self, value):
        (self.repo / ".claude").mkdir(exist_ok=True)
        (self.repo / ".claude" / "implement.config.json").write_text(json.dumps(value), encoding="utf-8")

    def put(self, name, text):
        (self.repo / "docs" / "decisions").mkdir(parents=True, exist_ok=True)
        (self.repo / "docs" / "decisions" / name).write_text(text, encoding="utf-8")

    def index(self, *names, extra=""):
        rows = "".join(f"| {int(n[:3])} | T | [Page](decisions/{n}) |\n" for n in names)
        (self.repo / "docs" / "DECISIONS.md").write_text(
            f"# Decisions\n\n| # | Q | A |\n| --- | --- | --- |\n{rows}{extra}\n3. An open question\n", encoding="utf-8")

    def check(self, *args, code=0):
        r = subprocess.run([sys.executable, str(SCRIPT), "check", *args], cwd=self.repo, capture_output=True,
                           text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "cp1252"})
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout

    # shape and index
    def test_good_pages_pass(self):
        self.assertEqual(self.check().strip(), "ok")

    def test_skipped_without_config(self):
        self.config({"repo": "Owner/app"})
        self.assertIn("skipped", self.check())

    def test_a_missing_section_and_an_unknown_status(self):
        self.put("001-backups.md", page(1, status="Maybe").replace("## History", "## Later"))
        out = self.check(code=1)
        self.assertIn('"Maybe" is not a status', out)
        self.assertIn('"## History" is missing', out)

    def test_every_status_form(self):
        for status in ("Open", "Deferred", "Deferred by decision 2", "Replaced by decision 2",
                       "Replaced in part by decisions 2 and 3"):
            self.put("003-more.md", page(3))
            self.index("001-backups.md", "002-café.md", "003-more.md")
            self.put("001-backups.md", page(1, status=status))
            self.assertEqual(self.check().strip(), "ok", status)

    def test_a_status_names_a_page_that_exists(self):
        self.put("001-backups.md", page(1, status="Replaced by decision 9"))
        self.assertIn("names decision 9", self.check(code=1))

    def test_title_and_file_name_agree(self):
        self.put("001-backups.md", page(2))
        self.assertIn("the title says decision 2", self.check(code=1))

    def test_the_rule_comes_before_history(self):
        self.put("001-backups.md", "# Decision 1: X\n\n- **Status:** Open\n\n## History\n\nNone.\n\n## The rule now\n\nBackups always run.\n")
        self.assertIn("must come before", self.check(code=1))

    def test_a_page_without_a_row_and_a_row_without_a_page(self):
        self.put("004-new.md", page(4))
        self.index("001-backups.md", "002-café.md", extra="| 7 | T | written here |\n")
        out = self.check(code=1)
        self.assertIn("decision 4 needs one row", out)
        self.assertIn("decision 7 has a row and no page", out)

    def test_two_pages_with_one_number(self):
        self.put("001-again.md", page(1))
        self.assertIn("already has", self.check(code=1))

    def test_a_link_to_a_page_that_is_not_there(self):
        self.index("001-backups.md", "002-café.md", extra="\nSee [x](decisions/008-gone.md).\n")
        self.assertIn("008-gone.md, which is not there", self.check(code=1))

    # changes
    def test_a_changed_rule_needs_history(self):
        self.put("001-backups.md", page(1, "Backups sometimes run."))
        self.assertIn("the rule changed and History says nothing new", self.check(code=1))

    def test_a_changed_rule_with_history_passes_committed_or_not(self):
        self.put("001-backups.md", page(1, "Backups sometimes run.", "2026-02-01, the owner: was\n\n> Backups always run."))
        self.assertEqual(self.check().strip(), "ok")
        git(self.repo, "commit", "-qam", "change")
        self.assertEqual(self.check().strip(), "ok")

    def test_marks_links_and_details_are_not_a_change_of_rule(self):
        self.put("002-café.md", page(2, "**Ask first** –\nalways.").replace("Because.", "Because of [this](x.md)."))
        self.assertEqual(self.check().strip(), "ok")

    def test_history_is_never_lost(self):
        self.put("001-backups.md", page(1, "Backups sometimes run.", "2026-02-01: was always."))
        git(self.repo, "commit", "-qam", "change")
        git(self.repo, "update-ref", "refs/remotes/origin/master", "HEAD")
        self.put("001-backups.md", page(1, "Backups never run.", "2026-03-01: was sometimes."))
        self.assertIn("History lost", self.check(code=1))

    def test_a_long_new_rule_fails_and_an_old_one_is_left_alone(self):
        long = "word " * 13
        self.put("001-backups.md", page(1, long))
        git(self.repo, "commit", "-qam", "long")
        git(self.repo, "update-ref", "refs/remotes/origin/master", "HEAD")
        self.assertEqual(self.check().strip(), "ok")
        self.put("004-new.md", page(4, long))
        self.index("001-backups.md", "002-café.md", "004-new.md")
        self.assertIn("13 words, over 12", self.check(code=1))

    def test_a_removed_page(self):
        (self.repo / "docs" / "decisions" / "001-backups.md").unlink()
        self.index("002-café.md")
        self.assertIn("the page is gone", self.check(code=1))

    def test_a_renamed_page_keeps_its_history_rules(self):
        (self.repo / "docs" / "decisions" / "001-backups.md").unlink()
        self.put("001-copies.md", page(1, "Backups sometimes run."))
        self.index("001-copies.md", "002-café.md")
        self.assertIn("History says nothing new", self.check(code=1))

    def test_no_common_history_warns_and_checks_the_shape(self):
        git(self.repo, "update-ref", "-d", "refs/remotes/origin/master")
        self.assertEqual(self.check().strip(), "ok")


if __name__ == "__main__":
    unittest.main()
