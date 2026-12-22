"""Tests for ticket.py (the ticket page) and run.sh's ticket-page and issue --load steps."""
import importlib.util, io, json, os, shutil, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
spec = importlib.util.spec_from_file_location("ticket", HERE.parent / "ticket.py")
tk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tk)
RUN = HERE.parent / "run.sh"
BASH = shutil.which("bash")

RUN_MD = """# Run — Owner/app #7

## State
- Stage: build    <!-- prepare | plan | build | pr | done -->
- Tier: Standard (one area)
- Branch: feat/app-7
- Brief: brief.md (status: approved 2026-12-10)
- Goal: G1
- Lane: 2
- Parked on:

## Issue
<!-- title, url, and the body verbatim -->
- Title: Limit how fast requests come in
- URL: https://github.com/Owner/app/issues/7

## Description

Requests are limited per sender.

## Acceptance criteria

- [ ] Over-limit requests are refused
- [x] Health checks are never limited

## Product decisions (answered by the user)
<!-- decision -> answer -->
- D-7-1 default limits -> a) Generous (confirmed, page, 2026-12-10)

## Notes for agents

## Log
- 2026-12-10 plan: brief written
- 2026-12-10 build: full checks: 5 of 6 passed; failed: e2e (logs in checks/)
"""

BRIEF = """## Build brief — #7 Limit how fast requests come in
Branch: feat/app-7    Tier: Standard

A token bucket per sender, taken before the request reaches the handler.

### In short (plain words, for the owner's ticket page)
Nobody can flood the service with requests. Health checks always get through.

### Pictures (for the owner's ticket page; or "none")
#### The new check
```mermaid
sequenceDiagram
  App->>Api: request
  Api->>Bucket: take %% new
```
The bucket is the new step.
![The approved screen](design/limit.png)

### Changes, in order
1. `api/src/Requests/Limit.cs` (new) — the bucket
2. `api/src/Requests/Gate.cs:10-20` — call it
3. `Requests/Other.cs` — a path given relative to the one above

### Tests
- `api/tests/LimitTests.cs` — over the limit refused; health checks always pass

### Verification
- `dotnet test api`
- Acceptance criteria → how each is met: AC1 → LimitTests

### Context the implementer needs (beyond repo-context.md)
- `api/src/Requests/Gate.cs:10` — where requests enter

### Out of scope / do not touch
- The app.

### Risks / where to stop and report instead of improvising
- A flow with a semicolon in it:
```mermaid
flowchart LR
  A[take; refill] --> B
```

### Decided for you (steps 3 and 4 of "Who decides"; or "none")
- Lua script — principle P2 — instead of: a lock — to change: the store
"""


def tk_brief() -> str:
    return BRIEF


def write_run(d: Path, brief=True, approved=True, pr=None):
    d.mkdir(parents=True, exist_ok=True)
    text = RUN_MD if approved else RUN_MD.replace("status: approved 2026-12-10", "status: none")
    (d / "run.md").write_text(text, encoding="utf-8")
    if brief:
        (d / "brief.md").write_text(BRIEF, encoding="utf-8")
    (d / "report.md").write_text("STATUS: DONE\n", encoding="utf-8")
    rj = {"repo": "Owner/app", "issue": {"number": 7, "title": "Limit how fast requests come in",
                                          "url": "https://github.com/Owner/app/issues/7"},
          "stage": "pr" if pr else "build", "branch": "feat/app-7", "pr": pr, "outcome": None}
    (d / "run.json").write_text(json.dumps(rj), encoding="utf-8")
    (d / "usage-marks.tsv").write_text("# ts\tsession\tslice\tstage\n2026-12-09T10:00:00Z\ts\t7\tplan\n"
                                       "2026-12-10T10:00:00Z\ts\t7\tbuild\n", encoding="utf-8")
    q = d / "questions"
    q.mkdir(exist_ok=True)
    (q / "D-7-1.json").write_text(json.dumps({
        "id": "D-7-1", "question": "Which limits?", "status": "answered", "asked": "x",
        "options": [{"label": "Generous"}], "explain": {"page": "https://claude.ai/artifact/QPAGE"}}), encoding="utf-8")


class Page(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.run_dir = self.tmp / "7"
        (self.tmp / "api").mkdir()

    def page(self, **kw):
        write_run(self.run_dir, **kw)
        return tk.render(self.run_dir, tk.explain.load_theme(None, self.tmp), "Owner/app", self.tmp)

    def test_shows_what_it_delivers_and_how_it_is_understood(self):
        doc = self.page()
        self.assertIn("<title>#7 Limit how fast requests come in</title>", doc)
        self.assertIn("Nobody can flood the service with requests.", doc)         # In short first
        self.assertLess(doc.index("Nobody can flood"), doc.index("Requests are limited per sender."))
        self.assertIn("Over-limit requests are refused", doc)                 # acceptance criteria
        self.assertNotIn("[ ]", doc)
        self.assertIn("A token bucket per sender", doc)                       # the brief's understanding
        self.assertIn("<code>api/src/Requests</code>", doc)                    # the area it touches
        self.assertIn("api/src/Requests/Limit.cs", doc)
        self.assertIn("Every file the plan names (2)", doc)                   # a relative path is left out
        self.assertIn("The app.", doc)                                        # out of scope
        self.assertIn("Lua script", doc)                                      # decided for you
        self.assertIn('href="https://claude.ai/artifact/QPAGE#q-d-7-1"', doc)  # answer links to its page
        self.assertIn("Issue #7", doc)
        self.assertIn("5 of 6 passed", doc)                                   # the checks stage
        self.assertNotIn("Every file the plan names (3)", doc)

    def test_before_any_plan_it_shows_only_the_issue(self):
        doc = self.page(brief=False, approved=False)
        self.assertIn("Not planned yet", doc)
        self.assertNotIn("The plan", doc)
        self.assertIn("Over-limit requests are refused", doc)

    def test_a_plan_waiting_for_approval_is_shown_whole(self):
        doc = self.page(approved=False)
        self.assertNotIn("Not planned yet", doc)
        self.assertIn("Proposed: waiting for your approval.", doc)
        self.assertIn("The plan, waiting for your approval", doc)
        self.assertIn("Nobody can flood", doc)                                # In short, before approval
        for part in ("<h3>Changes, in order</h3>", "<h3>Tests</h3>", "LimitTests.cs", "<h3>Verification</h3>",
                     "dotnet test api", "<h3>Risks / where to stop and report instead of improvising</h3>",
                     "<h3>Decided for you</h3>", "<h3>Out of scope / do not touch</h3>"):
            self.assertIn(part, doc)
        self.assertIn("<details><summary>Context the implementer needs</summary>", doc)
        self.assertIn("take#59; refill", doc)                                 # its diagram, made safe
        self.assertIn("Api-&gt;&gt;Bucket", doc)                              # the Pictures diagram too
        self.assertLess(doc.index("The plan, waiting"), doc.index("<h2>Decisions</h2>"))

    def test_an_agreed_plan_stays_on_the_page_folded(self):
        doc = self.page()
        self.assertNotIn("waiting for your approval", doc)
        self.assertIn("<details><summary>The full agreed plan</summary>", doc)
        self.assertIn("LimitTests.cs", doc)
        self.assertLess(doc.index("<h2>Decisions</h2>"), doc.index("<h2>The plan</h2>"))

    def test_stages_and_links_follow_the_pr(self):
        doc = self.page(pr={"number": 12, "draft": True})
        self.assertIn('class="now"><span class="dot" aria-hidden="true"></span><b>Pull request</b>', doc)
        self.assertIn('href="https://github.com/Owner/app/pull/12">PR #12 (draft)', doc)
        self.assertIn('href="https://github.com/Owner/app/tree/feat/app-7"', doc)

    def test_text_is_escaped(self):
        write_run(self.run_dir)
        md = self.run_dir / "run.md"
        md.write_text(md.read_text(encoding="utf-8").replace("Requests are limited", "<script>x()</script> limited"),
                      encoding="utf-8")
        doc = tk.render(self.run_dir, tk.explain.load_theme(None, self.tmp), "Owner/app", self.tmp)
        self.assertNotIn("<script>x()", doc)


class Layouts(unittest.TestCase):
    INLINE = """# Plan: #7 Limit how fast requests come in (Inline)

Tier: Inline. Branch: `feat/app-7`

## Context
Requests are counted per sender, and a
sender over the limit is refused.

## Changes
1. `api/src/Requests/Limit.cs` - the bucket,
   taken first
2. `api/src/Requests/Gate.cs` - call it

## Out of scope
- The app.
"""

    def test_an_inline_plan_reads_like_a_planner_brief(self):
        head, secs = tk.brief_parts(self.INLINE)
        self.assertEqual(head, "")
        self.assertIn("Context", secs)
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        run_dir = Path(td.name) / "7"
        write_run(run_dir)
        (run_dir / "brief.md").write_text(self.INLINE, encoding="utf-8")
        doc = tk.render(run_dir, tk.explain.load_theme(None, Path(td.name)), "Owner/app", Path(td.name))
        self.assertIn("<p>Requests are counted per sender, and a sender over the limit is refused.</p>", doc)
        self.assertNotIn("# Plan", doc)
        self.assertNotIn("Tier: Inline", doc)
        self.assertIn("Every file the plan names (2)", doc)

    def test_unwrap_joins_paragraphs_and_keeps_lists_tables_and_code(self):
        text = "One line\nwrapped here.\n\n1. first\n   continued\n2. second\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n\n```sh\nx\ny\n```\n### Sub\nafter"
        out = tk.unwrap(text)
        self.assertIn("One line wrapped here.", out)
        self.assertIn("1. first continued\n2. second", out)
        self.assertIn("| a | b |\n| --- | --- |", out)
        self.assertIn("```sh\nx\ny\n```", out)
        self.assertIn("**Sub**", out)
        html = tk.prose(text)
        self.assertIn("<ol><li>first continued</li><li>second</li></ol>", html)
        self.assertIn("<table>", html)


class Pictures(unittest.TestCase):
    PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
           b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.run_dir = self.tmp / "7"
        write_run(self.run_dir)
        (self.tmp / "design").mkdir()
        (self.tmp / "design" / "limit.png").write_bytes(self.PNG)

    def render(self):
        return tk.render(self.run_dir, tk.explain.load_theme(None, self.tmp), "Owner/app", self.tmp)

    def test_the_plans_diagrams_and_design_are_drawn(self):
        doc = self.render()
        self.assertIn("<h4>The new check</h4>", doc)
        self.assertIn('class="mmd"', doc)
        self.assertIn("Api-&gt;&gt;Bucket", doc)
        self.assertIn("The bucket is the new step.", doc)
        self.assertIn("data:image/png;base64,", doc)
        self.assertIn("mermaid.min.js", doc)

    def test_the_issue_design_line_links_and_embeds(self):
        md = self.run_dir / "run.md"
        md.write_text(md.read_text(encoding="utf-8").replace(
            "## Acceptance criteria",
            "Design: [the canvas](https://claude.ai/artifact/CANVAS) and `design/limit.png` (approved 2026-12-01)\n\n"
            "## Acceptance criteria"), encoding="utf-8")
        doc = self.render()
        self.assertIn('href="https://claude.ai/artifact/CANVAS">Design: the canvas</a>', doc)
        self.assertIn("<h3>The design</h3>", doc)

    def test_the_build_is_shown_beside_its_design(self):
        shots = self.tmp / "shots"
        shots.mkdir()
        (shots / "limit-dark-390.png").write_bytes(self.PNG)
        (shots / "limit-dark-390-design.png").write_bytes(self.PNG)
        (shots / "other-390.png").write_bytes(self.PNG)
        (self.tmp / "events.jsonl").write_text(json.dumps(
            {"issue": 7, "type": "screenshots", "dir": shots.as_posix()}) + "\n", encoding="utf-8")
        doc = self.render()
        self.assertIn("As built, beside its design", doc)
        self.assertEqual(doc.count('class="pair"'), 1)
        self.assertIn("As built: other-390", doc)
        self.assertNotIn("As built: limit-dark-390-design", doc)


class Words(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.run_dir = self.tmp / "7"
        write_run(self.run_dir)
        self.cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, self.cwd)

    def info(self):
        out = io.StringIO()
        with redirect_stdout(out):
            tk.main(["info", str(self.run_dir)])
        return out.getvalue()

    def test_words_go_through_the_named_skill_once_per_brief(self):
        self.assertNotIn("words:", self.info())                               # no humanize_skill
        (self.tmp / ".claude").mkdir()
        (self.tmp / ".claude" / "implement.config.json").write_text(
            '{"ticket_page": "on", "humanize_skill": "humanizer:humanizer"}', encoding="utf-8")
        out = self.info()
        self.assertIn("words: due", out)
        self.assertIn("(skill humanizer:humanizer)", out)
        src = (self.run_dir / "ticket" / "words-source.md").read_text(encoding="utf-8")
        self.assertIn("Nobody can flood the service", src)
        self.assertIn("A token bucket per sender", src)
        (self.run_dir / "ticket" / "words.md").write_text(
            "## In short\n\nThe service cannot be flooded.\n\n## How it is understood\n\nEach sender gets a bucket.\n",
            encoding="utf-8")
        self.assertNotIn("words:", self.info())
        doc = tk.render(self.run_dir, tk.explain.load_theme(None, self.tmp), "Owner/app", self.tmp)
        self.assertIn("The service cannot be flooded.", doc)
        self.assertIn("Each sender gets a bucket.", doc)
        self.assertNotIn("Nobody can flood", doc)
        # A revised brief asks again, and the page goes back to the brief's words meanwhile.
        later = (self.run_dir / "ticket" / "words.md").stat().st_mtime + 5
        os.utime(self.run_dir / "brief.md", (later, later))
        self.assertIn("words: due", self.info())


class Commands(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.run_dir = self.tmp / "7"
        write_run(self.run_dir)
        self.cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, self.cwd)

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = tk.main(list(args))
        return rc, out.getvalue()

    def test_if_enabled_reads_the_config(self):
        self.assertEqual(self.cli("page", str(self.run_dir), "--if-enabled"), (0, ""))
        self.assertFalse((self.run_dir / "ticket" / "index.html").exists())
        (self.tmp / ".claude").mkdir()
        (self.tmp / ".claude" / "implement.config.json").write_text('{"ticket_page": "on"}', encoding="utf-8")
        self.assertEqual(self.cli("enabled"), (0, "on\n"))
        rc, out = self.cli("page", str(self.run_dir), "--if-enabled")
        self.assertEqual(rc, 0)
        self.assertTrue((self.run_dir / "ticket" / "index.html").is_file())
        self.assertIn("(unchanged)", self.cli("page", str(self.run_dir))[1])

    def test_plan_check_wants_a_whole_plan_published_from_the_current_brief(self):
        rd = str(self.run_dir)
        (self.run_dir / "brief.md").unlink()
        self.assertEqual(self.cli("plan-check", rd, "--brief-only")[0], 1)       # no brief
        (self.run_dir / "brief.md").write_text("## Plan\n\nA change.\n\n### Changes\n- x\n", encoding="utf-8")
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(tk.main(["plan-check", rd, "--brief-only"]), 1)
        self.assertIn("no Tests section", err.getvalue())
        self.assertIn("no Risks section", err.getvalue())
        (self.run_dir / "brief.md").write_text(tk_brief(), encoding="utf-8")
        self.assertEqual(self.cli("plan-check", rd, "--brief-only"), (0, "plan: ok\n"))
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.cli("plan-check", rd)[0], 1)                   # not published
        self.cli("page", rd)
        url, slug = "https://claude.ai/artifact/TPAGE", "e7bc032a-1485-457f-81c4-61db8591a5c1"
        self.cli("link", rd, "--url", url, "--slug", slug, "--version", "v1")
        self.assertEqual(self.cli("plan-check", rd), (0, f"plan page: {url}\n"))
        page = self.run_dir / "ticket" / "index.html"
        later = page.stat().st_mtime + 5
        os.utime(self.run_dir / "brief.md", (later, later))                       # the plan changed since
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(self.cli("plan-check", rd)[0], 1)
        self.assertIn("brief.md changed after the page was made", err.getvalue())

    def test_off_the_page_is_still_made_for_a_plan_to_approve(self):
        rd = str(self.run_dir)
        md = self.run_dir / "run.md"
        md.write_text(md.read_text(encoding="utf-8").replace("status: approved 2026-12-10", "status: awaiting approval"),
                      encoding="utf-8")
        self.assertEqual(self.cli("page", rd, "--if-enabled"), (0, ""))          # off, nothing asked
        (self.run_dir / "questions" / "D-7-2.json").write_text(json.dumps({
            "id": "D-7-2", "class": "plan_approval", "status": "open", "question": "Approve the plan?",
            "options": [{"label": "Approve"}]}), encoding="utf-8")
        self.assertEqual(self.cli("page", rd, "--if-enabled")[0], 0)
        self.assertIn("The plan, waiting for your approval", (self.run_dir / "ticket" / "index.html").read_text(encoding="utf-8"))

    def test_link_records_the_page_and_due_follows_changes(self):
        self.cli("page", str(self.run_dir))
        self.assertEqual(self.cli("due", str(self.run_dir))[0], 0)            # never published
        url, slug = "https://claude.ai/artifact/TPAGE", "e7bc032a-1485-457f-81c4-61db8591a5c1"
        self.assertEqual(self.cli("link", str(self.run_dir), "--url", url, "--slug", slug, "--version", "v1")[0], 0)
        self.assertIn(f"- Ticket page: {url}\n", (self.run_dir / "run.md").read_text(encoding="utf-8"))
        self.assertEqual(self.cli("due", str(self.run_dir))[0], 3)
        rc, out = self.cli("info", str(self.run_dir))
        self.assertIn(f"slug: {slug}", out)
        self.assertIn("version: v1", out)
        # A second link replaces the State line instead of adding one.
        self.cli("link", str(self.run_dir), "--url", url + "2", "--slug", slug)
        self.assertEqual((self.run_dir / "run.md").read_text(encoding="utf-8").count("- Ticket page:"), 1)
        self.assertEqual(self.cli("link", str(self.run_dir), "--url", "http://x", "--slug", slug)[0], 1)


class CleanUp(unittest.TestCase):
    TICKET = "e7bc032a-1485-457f-81c4-61db8591a5c1"
    QPAGE = "11111111-2222-4333-8444-555555555555"

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        for n, goal in (("7", "G1"), ("8", "G1"), ("9", "G2")):
            d = self.root / n
            write_run(d)
            md = d / "run.md"
            md.write_text(md.read_text(encoding="utf-8").replace("- Goal: G1", f"- Goal: {goal}"), encoding="utf-8")
            rec = json.loads((d / "questions" / "D-7-1.json").read_text(encoding="utf-8"))
            rec["explain"]["slug"] = self.QPAGE if n in ("7", "8") else "99999999-2222-4333-8444-555555555555"
            (d / "questions" / "D-7-1.json").write_text(json.dumps(rec), encoding="utf-8")
        (self.root / "7" / "ticket").mkdir()
        (self.root / "7" / "ticket" / "index.html").write_text("x", encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            tk.main(["link", str(self.root / "7"), "--url", "https://claude.ai/artifact/T7", "--slug", self.TICKET])

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = tk.main(list(args))
        return rc, out.getvalue()

    def test_a_goals_pages_are_listed_once_each(self):
        rows = tk.artefacts(self.root, "G1", [])
        self.assertEqual([(k, i, s_) for k, i, s_, _ in rows],
                         [("ticket", ["7"], self.TICKET), ("questions", ["7", "8"], self.QPAGE)])
        self.assertEqual(len(tk.artefacts(self.root, "", ["9"])), 1)
        rc, out = self.cli("artefacts", "--root", str(self.root), "--goal", "G1")
        self.assertIn(f"questions\t#7 #8\t{self.QPAGE}\thttps://claude.ai/artifact/QPAGE", out)

    def test_a_deleted_page_is_recorded_and_never_listed_linked_or_republished(self):
        rc, out = self.cli("deleted", "--root", str(self.root), "--slug", self.TICKET)
        self.assertEqual(rc, 0)
        self.assertIn("#7 ticket page", out)
        self.assertIn("- Ticket page: deleted ", (self.root / "7" / "run.md").read_text(encoding="utf-8"))
        self.assertIn("deleted:", self.cli("info", str(self.root / "7"))[1])
        self.assertEqual(self.cli("due", str(self.root / "7"))[0], 3)
        usage = importlib.util.module_from_spec(importlib.util.spec_from_file_location("usage", HERE.parent / "usage.py"))
        usage.__spec__.loader.exec_module(usage)
        self.assertEqual(usage.ticket_page_url(self.root, 7), "")
        rc, out = self.cli("deleted", "--root", str(self.root), "--slug", self.QPAGE)
        self.assertEqual(out.split(), ["#7", "D-7-1", "#8", "D-7-1"])
        self.assertEqual(tk.artefacts(self.root, "G1", []), [])
        doc = tk.render(self.root / "8", tk.explain.load_theme(None, self.root), "Owner/app", self.root)
        self.assertNotIn(">Questions<", doc)
        self.assertEqual(self.cli("deleted", "--root", str(self.root), "--slug", self.QPAGE)[0], 3)


@unittest.skipUnless(BASH, "bash not found")
class RunSh(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)
        self.home = self.tmp / "home"
        gh = self.tmp / "gh.sh"
        gh.write_text("#!/usr/bin/env bash\ncase \"$1 $2\" in\n"
                      "  'issue view') printf -- '- Title: Limit how fast\\n- URL: https://github.com/Owner/app/issues/7\\n\\n"
                      "## Acceptance criteria\\n\\n- [ ] Refused over the limit\\n' ;;\n"
                      "  *) exit 1 ;;\nesac\n", encoding="utf-8", newline="\n")
        gh.chmod(0o755)
        self.env = dict(os.environ, REPO="Owner/app", IMPLEMENT_HOME=str(self.home), ROLE="lane",
                        CLAUDE_CODE_SESSION_ID="s-1", GH=gh.as_posix(), AI_SDLC_STAGING=str(self.tmp / "staging"))
        self.run_dir = self.home / "Owner" / "app" / "7"

    def run_sh(self, *args):
        p = subprocess.run([BASH, str(RUN), *args], cwd=self.tmp, env=self.env, capture_output=True,
                           text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_load_fills_the_issue_once(self):
        self.run_sh("issue", "7", "--load")
        md = (self.run_dir / "run.md").read_text(encoding="utf-8")
        self.assertIn("## Issue\n<!--", md)
        self.assertIn("- Title: Limit how fast\n- URL: https://github.com/Owner/app/issues/7\n\n## Acceptance criteria", md)
        self.assertLess(md.index("Refused over the limit"), md.index("## Product decisions"))
        self.run_sh("issue", "7", "--load")
        self.assertEqual((self.run_dir / "run.md").read_text(encoding="utf-8"), md)

    def test_bundled_steps_remake_the_page_when_on(self):
        self.run_sh("issue", "7", "--load")
        out = self.run_sh("begin", "7", "-", "plan")
        self.assertNotIn("ticket page", out)                                  # off by default
        (self.tmp / ".claude").mkdir()
        (self.tmp / ".claude" / "implement.config.json").write_text('{"ticket_page": "on"}', encoding="utf-8")
        out = self.run_sh("park", "7", "-", "D-7-1")
        self.assertIn("ticket page: re-made (publish: run.sh ticket-page 7)", out)
        self.assertIn("Limit how fast", (self.run_dir / "ticket" / "index.html").read_text(encoding="utf-8"))
        out = self.run_sh("ticket-page", "7")
        self.assertIn("slug: new", out)
        staged = Path(out.split("file: ", 1)[1].splitlines()[0])
        self.assertTrue(staged.is_file())
        self.assertIn("title: #7 Limit how fast", out)
        self.run_sh("ticket-page", "7", "--link", "https://claude.ai/artifact/T", "e7bc032a-1485-457f-81c4-61db8591a5c1", "v9")
        self.assertFalse(staged.exists())
        self.assertIn("- Ticket page: https://claude.ai/artifact/T", (self.run_dir / "run.md").read_text(encoding="utf-8"))
        self.assertIn("version: v9", self.run_sh("ticket-page", "7"))

    def test_plan_page_is_made_with_the_page_off_and_checked(self):
        self.run_sh("issue", "7", "--load")
        self.run_sh("begin", "7", "-", "plan")
        p = subprocess.run([BASH, str(RUN), "plan-page", "7"], cwd=self.tmp, env=self.env, capture_output=True,
                           text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 1)                                       # no brief yet
        self.assertIn("no brief.md", p.stderr)
        (self.run_dir / "brief.md").write_text(BRIEF, encoding="utf-8")
        out = self.run_sh("plan-page", "7")                                      # ticket_page is off
        self.assertIn("slug: new", out)
        staged = Path(out.split("file: ", 1)[1].splitlines()[0])
        self.assertIn("The plan, waiting for your approval", staged.read_text(encoding="utf-8"))
        out = self.run_sh("plan-page", "7", "--link", "https://claude.ai/artifact/P",
                          "e7bc032a-1485-457f-81c4-61db8591a5c1", "v1")
        self.assertIn("plan page: https://claude.ai/artifact/P", out)
        self.assertIn("plan page: https://claude.ai/artifact/P", self.run_sh("plan-check", "7"))


if __name__ == "__main__":
    unittest.main()
