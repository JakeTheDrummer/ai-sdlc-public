"""Tests for explain.py (the explainer page) and its use in questions.py."""
import importlib.util, io, json, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ex = load("explain")
qs = load("questions")
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def record(**over):
    rec = {
        "id": "D-93-12", "issue": 93, "slice": "93-7", "class": "new_pattern", "header": "Lease lapse",
        "question": "Where should expired sessions be closed from?",
        "context": "Today the server closes them when the lease runs out.\nThe app could close them too.",
        "holds": "#93 slice 7",
        "options": [
            {"label": "Server only", "recommended": True, "pros": "One close path", "cons": "Up to 3 s"},
            {"label": "App first", "pros": "Under a second", "cons": "Two close paths"},
        ],
        "explain": {
            "summary": "Every session holds a **renewable lease**.\n\n- renewed each *second*\n- swept every 0.5 s",
            "visuals": [
                {"kind": "mermaid", "title": "Today", "source": "sequenceDiagram\n  App->>Api: <renew>"},
                {"kind": "code", "path": "src/Lease.cs", "lines": "2-3", "caption": "The renewal"},
                {"kind": "image", "path": "shot.png", "caption": "The canvas"},
                {"kind": "svg", "svg": '<svg viewBox="0 0 10 10" onload="alert(1)"><script>x()</script><rect width="5" height="5"/></svg>'},
            ],
            "options": [{"changes": "Nothing."}, {"rules_out": "One authority", "visuals": [
                {"kind": "mermaid", "source": "flowchart LR\n  A-->B"}]}],
            "links": [{"label": "ADR 41", "href": "https://example.com/adr/41"}],
        },
    }
    rec.update(over)
    return rec


def run(mod, *argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = mod.main(list(argv))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


class Problems(unittest.TestCase):
    def test_a_good_record_has_none(self):
        self.assertEqual(ex.problems(record()), [])

    def test_bad_visuals_are_named(self):
        rec = record()
        rec["explain"]["visuals"] = [{"kind": "video"}, {"kind": "mermaid"}, {"kind": "image", "path": "x.avif"},
                                     {"kind": "code", "lines": "a-b"}]
        p = "\n".join(ex.problems(rec))
        for want in ("kind must be one of", "needs source", "an image needs a path", "needs code, or path", "lines must look like"):
            self.assertIn(want, p)

    def test_more_option_details_than_options(self):
        rec = record()
        rec["explain"]["options"] = [{}, {}, {}]
        self.assertTrue(any("one entry per option" in x for x in ex.problems(rec)))

    def test_questions_check_uses_them(self):
        rec = record()
        rec["explain"]["visuals"] = [{"kind": "video"}]
        self.assertTrue(any("kind must be one of" in x for x in qs.problems(rec)))
        rec = record()
        rec["explain"]["page"] = "http://not-https"
        self.assertIn("explain.page must be the page's https link", qs.problems(rec))
        self.assertEqual(qs.problems(record()), [])


class MermaidSafe(unittest.TestCase):
    def test_a_semicolon_in_a_label_is_escaped(self):
        for src, want in (("A[load; save] --> B", "A[load#59; save] --> B"),
                          ("A -->|yes; no| B", "A -->|yes#59; no| B"),
                          ("A->>B: hi; there", "A->>B: hi#59; there"),
                          ('A["x; y"]', 'A["x#59; y"]'),
                          ("Note over A,B: one; two;", "Note over A,B: one#59; two;"),
                          ("C ||--o{ O : places; buys", "C ||--o{ O : places#59; buys")):
            self.assertEqual(ex.mermaid_safe(src), want)

    def test_statements_codes_and_styles_are_kept(self):
        for src in ("A-->B;", "A-->B; B-->C", "A[a #59; b]", "classDef x fill:#fff;", "%% a; b", "A:::cls"):
            self.assertEqual(ex.mermaid_safe(src), src)

    def test_the_page_draws_the_safe_source_and_says_so(self):
        pg = ex.Page(Path("."))
        html = pg.visual({"kind": "mermaid", "title": "Flow", "source": "flowchart LR\n  A[a; b]-->B"}, {})
        self.assertIn("A[a#59; b]", html)
        self.assertEqual(pg.warnings, ["mermaid: ';' in a label escaped as #59; in Flow"])


class Text(unittest.TestCase):
    def test_inline(self):
        self.assertEqual(ex.inline("a *b* **c** `d*e*` <x>"),
                         "a <em>b</em> <strong>c</strong> <code>d*e*</code> &lt;x&gt;")
        self.assertEqual(ex.inline("x*y*z and a ** b"), "x*y*z and a ** b")
        self.assertIn('<a href="https://e.com/a">t</a>', ex.inline("[t](https://e.com/a)"))
        self.assertNotIn("<a", ex.inline("[t](javascript:alert(1))"))

    def test_md_lists_and_paragraphs(self):
        self.assertEqual(ex.md("one\ntwo\n\n- a\n- b"), "<p>one<br>two</p><ul><li>a</li><li>b</li></ul>")

    def test_md_tables(self):
        html = ex.md("Before.\n| Field | Today | After |\n| --- | :---: | ---: |\n| `lease` | 3 s | 1 s \\| less |\n| short |\nAfter.")
        self.assertTrue(html.startswith("<p>Before.</p><div class=\"mdtable\"><table><thead><tr><th>Field</th>"), html)
        self.assertIn('<th style="text-align:center">Today</th><th style="text-align:right">After</th>', html)
        self.assertIn("<td><code>lease</code></td>", html)
        self.assertIn('<td style="text-align:right">1 s | less</td>', html)      # an escaped pipe stays in its cell
        self.assertIn('<tr><td>short</td><td style="text-align:center"></td><td style="text-align:right"></td></tr>', html)
        self.assertTrue(html.endswith("</table></div><p>After.</p>"), html)
        self.assertNotIn("| ---", html)
        # Pipes with no rule line under the first row are text, as before.
        self.assertEqual(ex.md("| a | b |\n| c | d |"), "<p>| a | b |<br>| c | d |</p>")

    def test_md_fenced_code(self):
        html = ex.md("The goal:\n\n```yaml\ngoals:\n  - id: G5\n\n    status: <paused>\n```\n- a\n- b")
        self.assertIn('<code class="language-yaml">goals:\n  - id: G5\n\n    status: &lt;paused&gt;</code>', html)
        self.assertIn('<span class="gut" aria-hidden="true">1\n2\n3\n4</span>', html)   # the blank line stays inside
        self.assertIn("<span>yaml</span>", html)
        self.assertNotIn("```", html)
        self.assertTrue(html.endswith("<ul><li>a</li><li>b</li></ul>"), html)
        self.assertIn('class="nohighlight">x = 1</code>', ex.md("~~~\nx = 1\n~~~"))
        self.assertIn("**not bold**", ex.md("```\n**not bold**\n```"))   # no Markdown inside a block
        self.assertTrue(ex.unclosed_fence("```yaml\nkey: 1"))
        self.assertFalse(ex.unclosed_fence("```yaml\nkey: 1\n```"))

    def test_an_unclosed_code_block_is_refused(self):
        rec = record()
        rec["explain"]["summary"] = "Today:\n```yaml\ngoals: []"
        rec["explain"]["options"][0]["changes"] = "```\nx"
        p = ex.problems(rec)
        self.assertIn("D-93-12: explain.summary: a ``` code block is never closed", p)
        self.assertIn("D-93-12: explain.options[0].changes: a ``` code block is never closed", p)

    def test_svg_is_made_safe(self):
        s = ex.safe_svg('<svg onload="x()"><script>bad()</script><a href="javascript:x">l</a><rect/></svg>')
        self.assertNotIn("script", s)
        self.assertNotIn("onload", s)
        self.assertNotIn("javascript:", s)
        self.assertIn("<rect/>", s)


class PageCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "src" / "Lease.cs").write_text("line1\nlease.Extend();\nreturn Done;\nline4\n", encoding="utf-8")
        self.run_dir = Path(self.tmp.name) / "run"
        self.run_dir.mkdir()
        (self.run_dir / "shot.png").write_bytes(PNG)
        self.rec_file = self.run_dir / "D-93-12.json"
        self.rec_file.write_text(json.dumps(record()), encoding="utf-8")
        self.out = Path(self.tmp.name) / "page.html"

    def page(self, *extra):
        code, out, err = run(ex, "page", str(self.rec_file), "--repo", str(self.repo), "--out", str(self.out), *extra)
        self.assertEqual(code, 0, err)
        return self.out.read_text(encoding="utf-8"), err

    def test_page_has_tabs_and_every_visual(self):
        doc, err = self.page()
        self.assertTrue(doc.startswith("<!DOCTYPE html>"))
        self.assertIn('<meta name="claude:search"', doc)
        self.assertIn('href="#q-d-93-12"', doc)
        self.assertIn('id="overview"', doc)
        self.assertIn("App-&gt;&gt;Api: &lt;renew&gt;", doc)          # mermaid source escaped
        self.assertIn("mermaid@11.4.1", doc)
        self.assertIn("highlight.js/11.9.0", doc)
        self.assertIn("lease.Extend();\nreturn Done;", doc)          # lines 2-3 read from the repo
        self.assertIn('<span class="gut" aria-hidden="true">2\n3</span>', doc)
        self.assertIn("src/Lease.cs:2–3", doc)
        self.assertIn("data:image/png;base64,", doc)                 # the picture is embedded
        self.assertNotIn("<script>x()</script>", doc)
        self.assertNotIn('onload="alert(1)"', doc)
        self.assertIn("<strong>renewable lease</strong>", doc)
        self.assertIn('class="opt rec"', doc)
        self.assertIn("What it rules out", doc)
        self.assertIn("https://example.com/adr/41", doc)
        self.assertEqual(err, "")

    def test_a_table_and_a_yaml_block_in_the_summary_render(self):
        rec = record()
        rec["explain"] = {"summary": "| Goal | Slot |\n| --- | --- |\n| G3 | 1 |\n| G5 | 2 |\n\n```yaml\nslots: [2]\n```"}
        self.rec_file.write_text(json.dumps(rec), encoding="utf-8")
        doc, err = self.page()
        self.assertIn("<td>G5</td><td>2</td>", doc)
        self.assertIn('<code class="language-yaml">slots: [2]</code>', doc)
        self.assertIn("highlight.js/11.9.0", doc)    # a fenced block loads the highlighter
        self.assertNotIn("| --- |", doc)
        self.assertNotIn("```", doc)
        self.assertEqual(err, "")

    def test_default_and_project_theme(self):
        doc, _ = self.page()
        self.assertIn("--accent:#c96442", doc)
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "explainer-theme.json").write_text(json.dumps(
            {"name": "Example", "fonts": {"body": "'Example Sans', sans-serif", "css": ""},
             "dark": {"accent": "#3da5f2", "not_a_token": "#000"}}), encoding="utf-8")
        doc, _ = self.page()
        self.assertIn("--accent:#3da5f2", doc)       # the project's dark accent
        self.assertIn("--accent:#c96442", doc)       # light falls back to the default
        self.assertIn("--font:'Example Sans', sans-serif", doc)
        self.assertNotIn("not-a-token", doc)
        self.assertNotIn("fonts.googleapis.com", doc)  # the project said no web font

    def test_missing_files_warn_but_render(self):
        rec = record()
        rec["explain"]["visuals"] = [{"kind": "image", "path": "gone.png"}, {"kind": "code", "path": "gone.cs"}]
        self.rec_file.write_text(json.dumps(rec), encoding="utf-8")
        doc, err = self.page()
        self.assertIn("Picture not found", doc)
        self.assertIn("image not found: gone.png", err)
        self.assertIn("code file not found: gone.cs", err)

    def test_a_list_file_without_ids_renders(self):
        items = [{"question": "Which first?", "options": [{"label": "A", "pros": "p", "cons": "c", "recommended": True},
                                                          {"label": "B", "pros": "p", "cons": "c"}]}]
        f = self.run_dir / "shaping.json"
        f.write_text(json.dumps(items), encoding="utf-8")
        code, _, err = run(ex, "page", str(f), "--repo", str(self.repo), "--out", str(self.out))
        self.assertEqual(code, 0, err)
        doc = self.out.read_text(encoding="utf-8")
        self.assertIn('href="#q-q1"', doc)
        self.assertNotIn("mermaid@", doc)
        self.assertNotIn("/deliver answer", doc)

    def test_bad_record_refused(self):
        self.rec_file.write_text(json.dumps(record(question="")), encoding="utf-8")
        code, _, err = run(ex, "page", str(self.rec_file), "--out", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("question is required", err)
        self.assertFalse(self.out.exists())

    def test_link_writes_the_page_into_each_record_and_renders_show_it(self):
        code, _, _ = run(ex, "link", str(self.rec_file), "--url", "https://claude.ai/artifact/abc")
        self.assertEqual(code, 0)
        rec = json.loads(self.rec_file.read_text(encoding="utf-8"))
        self.assertEqual(rec["explain"]["page"], "https://claude.ai/artifact/abc")
        self.assertIn("*Explained, with pictures:* https://claude.ai/artifact/abc", qs.render_md(rec))
        self.assertIn("Explained: https://claude.ai/artifact/abc", qs.ask_question(rec)["question"])
        self.assertIn('href="https://claude.ai/artifact/abc"', qs.render_form([rec]))
        self.assertIn("choose Other and type: page", qs.ask_question(rec)["question"])

    def test_link_with_slug_and_the_declaration(self):
        slug = "a55a63de-2c2b-46c8-982c-b16dceb3df2d"
        self.assertEqual(run(ex, "link", str(self.rec_file), "--url", "https://claude.ai/artifact/x", "--slug", "nope")[0], 1)
        code, _, _ = run(ex, "link", str(self.rec_file), "--url", "https://claude.ai/artifact/x", "--slug", slug)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.rec_file.read_text(encoding="utf-8"))["explain"]["slug"], slug)
        code, out, _ = run(ex, "declaration")
        decl = json.loads(out)
        self.assertEqual(decl["db"]["rules"], [{"path": "answers", "read": "view", "write": "owner"}])
        self.assertIn("user", decl)

    def test_a_record_gets_an_answer_panel_a_list_item_does_not(self):
        doc, _ = self.page()
        self.assertIn('class="ans" data-q="D-93-12" data-key="d-93-12" hidden', doc)
        self.assertIn('data-o="a" data-label="Server only"', doc)
        self.assertIn("db.collection('answers')", doc)
        self.assertIn("user.isOwner()", doc)
        overview = doc.split('id="overview"')[1].split("</section>")[0]
        self.assertLess(overview.index("What needs your decision"), overview.index('class="decided" hidden'))
        self.assertIn("<h2>Your decisions</h2>", overview)
        self.assertIn("document.fonts.ready", doc)
        items = [{"question": "Which first?", "options": [{"label": "A", "pros": "p", "cons": "c"}]}]
        f = self.run_dir / "list.json"
        f.write_text(json.dumps(items), encoding="utf-8")
        run(ex, "page", str(f), "--repo", str(self.repo), "--out", str(self.out))
        self.assertNotIn('class="ans"', self.out.read_text(encoding="utf-8"))

    def test_the_page_and_link_cover_the_whole_round(self):
        qdir = self.run_dir / "questions"
        qdir.mkdir()
        explained = qdir / "D-93-2.json"
        explained.write_text(json.dumps(record(id="D-93-2", status="open")), encoding="utf-8")
        plain = record(id="D-93-10", status="open", question="Which wording?")
        del plain["explain"]
        (qdir / "D-93-10.json").write_text(json.dumps(plain), encoding="utf-8")
        (qdir / "D-93-1.json").write_text(json.dumps(record(id="D-93-1", status="open", question="Older one?")), encoding="utf-8")
        (qdir / "D-93-3.json").write_text(json.dumps(record(id="D-93-3", status="answered", question="Done one?")), encoding="utf-8")
        (qdir / "D-93-4.json").write_text(json.dumps(record(id="D-93-4", status="open", question="Merge?",
                                                            **{"class": "merge_approval"})), encoding="utf-8")
        code, _, err = run(ex, "page", str(explained), "--repo", str(self.repo), "--out", str(self.out))
        self.assertEqual(code, 0, err)
        self.assertIn("D-93-1, D-93-10", err)
        doc = self.out.read_text(encoding="utf-8")
        for q in ("Older one?", "Which wording?", "Where should expired sessions be closed from?"):
            self.assertIn(q, doc)
        for q in ("Done one?", "Merge?"):
            self.assertNotIn(q, doc)
        self.assertLess(doc.index('id="q-d-93-2"'), doc.index('id="q-d-93-10"'))
        self.assertIn('data-q="D-93-10"', doc)
        code, _, _ = run(ex, "page", str(explained), "--only", "--repo", str(self.repo), "--out", str(self.out))
        self.assertNotIn("Which wording?", self.out.read_text(encoding="utf-8"))
        code, _, _ = run(ex, "link", str(explained), "--url", "https://claude.ai/artifact/r")
        self.assertEqual(code, 0)
        page_of = lambda n: (json.loads((qdir / f"D-93-{n}.json").read_text(encoding="utf-8")).get("explain") or {}).get("page")
        self.assertEqual([page_of(n) for n in (1, 2, 10)], ["https://claude.ai/artifact/r"] * 3)
        self.assertIsNone(page_of(3))

    def test_an_answer_from_the_page_is_recorded_with_its_source(self):
        rec_file = self.run_dir / "D-93-12.json"
        rec = record()
        rec_file.write_text(json.dumps(rec), encoding="utf-8")
        code, out, err = run(qs, "answer", str(rec_file), "b", "--source", "page")
        self.assertEqual(code, 0, err)
        saved = json.loads(rec_file.read_text(encoding="utf-8"))
        self.assertEqual((saved["status"], saved["answer"]["source"], saved["answer"]["option"]), ("answered", "page", "b"))
        self.assertEqual(run(ex, "link", str(self.rec_file), "--url", "http://x")[0], 1)

    def test_a_record_written_but_not_yet_checked_is_on_the_page(self):
        qdir = self.run_dir / "questions"
        qdir.mkdir()
        first = qdir / "D-93-39.json"
        first.write_text(json.dumps(record(id="D-93-39", status="open")), encoding="utf-8")
        later = record(id="D-93-40", question="Written, not checked yet?")
        later.pop("status", None)
        (qdir / "D-93-40.json").write_text(json.dumps(later), encoding="utf-8")
        code, _, err = run(ex, "page", str(first), "--repo", str(self.repo), "--out", str(self.out))
        self.assertEqual(code, 0, err)
        self.assertIn("Written, not checked yet?", self.out.read_text(encoding="utf-8"))
        run(ex, "link", str(first), "--url", "https://claude.ai/artifact/r")
        saved = json.loads((qdir / "D-93-40.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["explain"]["page"], "https://claude.ai/artifact/r")


class PageBeforeAsking(unittest.TestCase):
    """render --as ask|form refuses a round whose page is due but not linked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def rec(self, rid, **over):
        r = record(id=rid, **over)
        f = self.dir / f"{rid}.json"
        f.write_text(json.dumps(r), encoding="utf-8")
        return str(f)

    def plain(self, rid, cls="ask_architect"):
        r = record(id=rid, **{"class": cls})
        del r["explain"]
        f = self.dir / f"{rid}.json"
        f.write_text(json.dumps(r), encoding="utf-8")
        return str(f)

    def test_always_needs_the_page_on_every_question(self):
        a = self.plain("D-93-1")
        for fmt in ("ask", "form"):
            code, out, err = run(qs, "render", a, "--as", fmt, "--explainer", "always")
            self.assertEqual(code, 1)
            self.assertIn("D-93-1", err)
            self.assertIn("explain.py page", err)
        self.assertEqual(run(qs, "render", a, "--as", "md", "--explainer", "always")[0], 0)
        linked = self.rec("D-93-2", explain={"page": "https://claude.ai/artifact/x"})
        self.assertEqual(run(qs, "render", linked, "--as", "ask", "--explainer", "always")[0], 0)
        code, _, err = run(qs, "render", linked, a, "--as", "ask", "--explainer", "always")
        self.assertEqual(code, 1)
        self.assertIn("D-93-1", err)
        self.assertNotIn("D-93-2,", err)

    def test_auto_needs_it_for_page_classes_and_explained_questions(self):
        wording = self.plain("D-93-3", cls="copy_and_wording_not_in_design")
        self.assertEqual(run(qs, "render", wording, "--as", "ask", "--explainer", "auto")[0], 0)
        visible = self.plain("D-93-4", cls="user_visible_behaviour_not_in_ac")
        code, _, err = run(qs, "render", wording, visible, "--as", "form", "--explainer", "auto")
        self.assertEqual(code, 1)
        self.assertIn("D-93-3, D-93-4", err)
        explained = self.rec("D-93-5", **{"class": "ask_architect"})
        self.assertEqual(run(qs, "render", explained, "--as", "ask", "--explainer", "auto")[0], 1)
        self.assertEqual(run(qs, "render", visible, "--as", "ask", "--explainer", "off")[0], 0)

    def test_without_page_renders_and_says_why(self):
        a = self.plain("D-93-6")
        code, out, err = run(qs, "render", a, "--as", "ask", "--explainer", "always", "--without-page", "no artifacts tools")
        self.assertEqual(code, 0, err)
        self.assertIn("no artifacts tools", err)
        self.assertIn('"questions"', out)

    def test_merge_approvals_need_no_page(self):
        m = self.plain("D-93-7", cls="merge_approval")
        r = json.loads(Path(m).read_text(encoding="utf-8"))
        r["pr"] = 5
        for o in r["options"]:
            o.pop("recommended", None)
        Path(m).write_text(json.dumps(r), encoding="utf-8")
        self.assertEqual(run(qs, "render", m, "--as", "form", "--explainer", "always")[0], 0)

    def test_the_setting_is_read_from_the_repo_config_upwards(self):
        repo = self.dir / "repo"
        (repo / ".claude").mkdir(parents=True)
        (repo / "a" / "b").mkdir(parents=True)
        self.assertEqual(qs.explainer_mode(repo / "a"), "auto")
        (repo / ".claude" / "implement.config.json").write_text(json.dumps({"explainer": "always"}), encoding="utf-8")
        self.assertEqual(qs.explainer_mode(repo / "a" / "b"), "always")
        (repo / ".claude" / "implement.config.json").write_text(json.dumps({"explainer": "sometimes"}), encoding="utf-8")
        self.assertEqual(qs.explainer_mode(repo), "auto")


if __name__ == "__main__":
    unittest.main()
