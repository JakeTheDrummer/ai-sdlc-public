"""Tests for questions.py. Run: python -m unittest discover -s skills/implement/scripts/tests"""
import importlib.util, io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("questions", HERE.parent / "questions.py")
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)


def record(**over):
    rec = {
        "id": "D-19-23", "issue": 19, "slice": "19-1", "class": "ask_architect",
        "header": "Test samples",
        "question": "Allow the two hand-written test samples?",
        "context": "CODE-STYLE.md says test samples must be copies of real files.\n"
                   "No devlog chapter has been proposed yet and inbox.md was empty.",
        "options": [
            {"label": "Allow both", "recommended": True, "pros": "The slice finishes today",
             "cons": "One exemption line in CODE-STYLE.md until real files exist"},
            {"label": "Wait for real files", "pros": "No exemption",
             "cons": "The slice stays unfinished until /devlog propose runs"},
            {"label": "Leave them out", "pros": "Nothing hand-written",
             "cons": "Bridge stops reading proposed chapters and open decisions"},
        ],
        "reversing": "Allow both; replacing the samples later is one commit",
        "holds": "lane 1 (#19), and #21 after it",
    }
    rec.update(over)
    return rec


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = q.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Records(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.dir = self.root / "19" / "questions"; self.dir.mkdir(parents=True)

    def write(self, rec):
        f = self.dir / f"{rec['id']}.json"
        f.write_text(json.dumps(rec), encoding="utf-8")
        return f

    def test_a_good_record_passes_and_is_stamped_open(self):
        f = self.write(record())
        code, out, err = run("check", str(f))
        self.assertEqual(code, 0, err)
        rec = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual(rec["status"], "open")
        self.assertIn("asked", rec)

    def test_redirected_output_is_utf8_whatever_the_machine_default(self):
        f = self.write(record(context="Voilà: 20 → 40."))
        run("check", str(f))
        p = subprocess.run([sys.executable, str(HERE.parent / "questions.py"), "render", str(f), "--as", "github"],
                           capture_output=True, env=dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("➕", p.stdout.decode("utf-8"))
        self.assertIn("20 → 40", p.stdout.decode("utf-8"))

    def test_prose_shortcuts_are_refused(self):
        bad = record(question="Test samples", context="", header="Hand-written test samples",
                     options=[{"label": "Allow both (recommended)", "pros": "x", "cons": ""},
                              {"label": "Wait", "recommended": True, "pros": "y", "cons": "z"}])
        p = q.problems(bad)
        joined = "\n".join(p)
        for needle in ("ending in '?'", "context is required", "header must be", "not in the label",
                       "cons is required", "recommended option must be the first"):
            self.assertIn(needle, joined)

    def test_merge_approval_needs_a_pr_and_only_takes_changes(self):
        rec = record(id="D-19-24", **{"class": "merge_approval"}, options=[
            {"label": "Merge it yourself", "pros": "Ships now", "cons": "Risk lines unaddressed"},
            {"label": "Request changes", "pros": "The lane fixes and re-checks", "cons": "Another round"}])
        self.assertIn("needs pr", "\n".join(q.problems(rec)))
        rec["pr"] = 42
        f = self.write(rec)
        self.assertEqual(run("answer", str(f), "yes")[0], 1)
        code, out, _ = run("answer", str(f), "changes: rename the field")
        self.assertEqual((code, out.strip()), (0, "changes: rename the field"))

    def test_answers_resolve_letters_numbers_labels_and_own_words(self):
        f = self.write(record())
        for given, words in (("a", "a) Allow both"), ("2", "b) Wait for real files"),
                             ("leave them out", "c) Leave them out"), ("a) Allow both", "a) Allow both"),
                             ("a lot more samples first", "a lot more samples first")):
            code, out, err = run("answer", str(f), given, "--source", "bridge")
            self.assertEqual((code, out.strip()), (0, words), err)
        rec = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual(rec["answer"]["source"], "bridge")
        self.assertEqual(len(rec["history"]), 4)  # earlier answers kept as reversals
        self.assertEqual(run("answer", str(f), "d")[0], 1)

    def test_renders_carry_context_pros_cons_and_holds(self):
        f = self.write(record())
        md = run("render", str(f), "--as", "md")[1]
        for needle in ("**D-19-23. Allow the two", "*Context:*", "(recommended)", "➕ The slice",
                       "➖ One exemption", "*Holds:* lane 1"):
            self.assertIn(needle, md)
        self.assertIn("/deliver answer D-19-23 a", run("render", str(f), "--as", "inbox")[1])
        self.assertIn("Question for the owner (D-19-23)", run("render", str(f), "--as", "github")[1])
        form = run("render", str(f), "--as", "form")[1]
        self.assertIn('data-name="d_19_23"', form)
        self.assertIn('data-value="a) Allow both"', form)
        self.assertIn("data-other", form)

    def test_ask_rounds_hold_at_most_four_and_mark_the_recommendation(self):
        files = [self.write(record(id=f"D-19-{k}")) for k in range(1, 6)]
        rounds = json.loads(run("render", *map(str, files), "--as", "ask")[1])
        self.assertEqual([len(r["questions"]) for r in rounds], [4, 1])
        first = rounds[0]["questions"][0]
        self.assertTrue(first["options"][0]["label"].endswith("(Recommended)"))
        self.assertIn("Holds:", first["question"])
        self.assertLessEqual(len(first["header"]), 12)

    def test_form_reply_becomes_one_answer_per_id(self):
        self.write(record())
        self.write(record(id="D-19-25"))
        line = ("Decision details — D 19 23: a) Allow both · D 19 25: Other · "
                "D 19 25 (other): only the inbox sample")
        code, out, err = run("parse-form", line, "--root", str(self.root))
        self.assertEqual(out.splitlines(), ["D-19-23 a) Allow both", "D-19-25 only the inbox sample"], err)
        self.assertIn("never default", run("parse-form", "(Skipped the form — proceed with defaults)")[1])

    def test_open_lists_unanswered_most_held_first_and_sync_run_writes_the_section(self):
        a = self.write(record(id="D-19-1", holds="#22"))
        b = self.write(record(id="D-19-2", holds="lane 1 (#19), and #21 after it"))
        run("check", str(a), str(b))
        listed = run("open", "--root", str(self.root))[1].split()
        self.assertEqual([Path(p).stem for p in listed], ["D-19-2", "D-19-1"])
        run_md = self.root / "19" / "run.md"
        run_md.write_text("# Run\n\n## State\n- Stage: build\n\n## Log\n- x\n", encoding="utf-8")
        run("sync-run", str(self.root / "19"))
        text = run_md.read_text(encoding="utf-8")
        self.assertLess(text.index("## Waiting on the owner"), text.index("## Log"))
        run("answer", str(a), "a"); run("answer", str(b), "a")
        run("sync-run", str(self.root / "19"))
        self.assertNotIn("## Waiting on the owner", run_md.read_text(encoding="utf-8"))
        self.assertEqual(run("open", "--root", str(self.root))[1], "")

    def test_withdraw_closes_an_open_record_and_refuses_an_answered_one(self):
        f = self.write(record()); run("check", str(f))
        code, out, err = run("withdraw", str(f), "--reason", "PR  #7 merged")
        self.assertEqual((code, out.strip()), (0, "withdrawn D-19-23"), err)
        rec = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual(rec["status"], "withdrawn")
        entry = rec["history"][-1]
        self.assertEqual((entry["status"], entry["reason"], entry["by"]), ("withdrawn", "PR #7 merged", "director"))
        self.assertRegex(entry["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(run("open", "--root", str(self.root))[1], "")
        self.assertEqual(run("check", str(f))[0], 0)
        before = f.read_bytes()
        code, out, _ = run("withdraw", str(f), "--reason", "again")
        self.assertEqual((code, f.read_bytes()), (0, before))
        self.assertIn("already withdrawn", out)

        g = self.write(record(id="D-19-24")); run("check", str(g)); run("answer", str(g), "a")
        before = g.read_bytes()
        code, _, err = run("withdraw", str(g), "--reason", "x")
        self.assertEqual((code, g.read_bytes()), (1, before))
        self.assertIn("answered at", err)
        h = self.write(record(id="D-19-25")); run("check", str(h))
        before = h.read_bytes()
        self.assertEqual((run("withdraw", str(h), "--reason", "  ")[0], h.read_bytes()), (1, before))

    def test_a_plan_approval_is_asked_only_with_its_whole_plan_on_a_page(self):
        run_dir = self.root / "19"
        f = self.write(record(id="D-19-24", **{"class": "plan_approval"}))
        code, out, err = run("render", str(f), "--as", "ask")
        self.assertEqual(code, 1)
        self.assertIn("no brief.md", err)
        self.assertIn("run.sh plan-page", err)
        self.assertEqual(run("render", str(f), "--as", "github")[0], 0)          # GitHub never links it
        code, out, err = run("render", str(f), "--as", "form", "--without-page", "no artifacts tools")
        self.assertEqual(code, 0, err)
        self.assertIn("plan asked without its page", err)
        (run_dir / "run.md").write_text("# Run\n\n## State\n- Brief: brief.md (status: awaiting approval)\n", encoding="utf-8")
        (run_dir / "brief.md").write_text("## Plan\n\nX.\n\n### Changes\n- a\n\n### Tests\n- b\n\n"
                                          "### Verification\n- c\n\n### Risks\n- d\n", encoding="utf-8")
        (run_dir / "ticket").mkdir()
        (run_dir / "ticket" / "index.html").write_text("page", encoding="utf-8")
        spec = importlib.util.spec_from_file_location("ticket", HERE.parent / "ticket.py")
        tk = importlib.util.module_from_spec(spec); spec.loader.exec_module(tk)
        with redirect_stdout(io.StringIO()):
            tk.main(["link", str(run_dir), "--url", "https://claude.ai/artifact/PLAN",
                     "--slug", "e7bc032a-1485-457f-81c4-61db8591a5c1"])
        for fmt in ("ask", "form", "inbox", "md"):
            code, out, err = run("render", str(f), "--as", fmt)
            self.assertEqual(code, 0, err)
            self.assertIn("https://claude.ai/artifact/PLAN", out)
        self.assertNotIn("artifact/PLAN", run("render", str(f), "--as", "github")[1])
        self.assertNotIn("_plan", f.read_text(encoding="utf-8"))                  # the record is not changed

    def test_open_filters_by_slice(self):
        a = self.write(record(id="D-19-1", slice="19-1")); b = self.write(record(id="D-19-2", slice="19-2"))
        c = self.write(record(id="D-19-3")); rec = json.loads(c.read_text(encoding="utf-8")); rec.pop("slice")
        c.write_text(json.dumps(rec), encoding="utf-8")
        for f in (a, b, c):
            run("check", str(f))
        listed = run("open", "--root", str(self.root), "--slice", "19-1")[1].split()
        self.assertEqual(sorted(Path(p).stem for p in listed), ["D-19-1", "D-19-3"])


if __name__ == "__main__":
    unittest.main()
