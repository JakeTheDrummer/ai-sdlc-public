#!/usr/bin/env python3
"""ticket.py - a page that says what a ticket delivers and how it is understood.

The owner follows a running ticket from one private page instead of digging through GitHub:
the ticket's goal in plain words, the acceptance criteria, how the agreed plan understands it
(what is in and out, the approach, the areas it touches), the owner's answers and what was
decided for them, the links (issue, branch, PR, question pages) and where it stands now.
It is made from the run's own files (run.md, run.json, brief.md, usage-marks.tsv, the
question records), never re-researched, and re-made at each stage by run.sh's bundled steps.
How it is published and kept current: reference/ticket-page.md.

  ticket.py page RUN_DIR [--out FILE] [--theme THEME.json] [--repo DIR] [--if-enabled]
      write the page (default RUN_DIR/ticket/index.html). --if-enabled: do nothing (exit 0)
      unless implement.config.json (from the current folder upwards) has "ticket_page": "on",
      the page was published before, or an open plan_approval question waits on the brief.
  ticket.py info RUN_DIR
      the page's title, and its slug and version once published (slug: new before that); with
      implement.config.json's humanize_skill, "words: due SOURCE DEST" when the page's own words
      (In short, How it is understood) are waiting to be passed through that skill
  ticket.py link RUN_DIR --url URL --slug UUID [--version V]
      record the published page: run.md State "Ticket page:" and RUN_DIR/ticket/page.json
  ticket.py due RUN_DIR...
      print each run folder whose page was re-made since it was last published (exit 0),
      or nothing (exit 3): the sessions that publish read this, not the files
  ticket.py enabled
      print on or off: implement.config.json's ticket_page, from the current folder upwards
  ticket.py plan-check RUN_DIR [--brief-only]
      before any plan approval ask: print "plan page: URL" (exit 0) only when brief.md is a
      whole plan (Changes, Tests, Verification, Risks) and the published page was made from it;
      otherwise one line per problem (exit 1). --brief-only checks brief.md alone.
  ticket.py artefacts --root ROOT (--goal LABEL | --issue N...)
      the pages a goal's tickets (run.md State Goal:) or the given issues published, one per
      line: kind (ticket|questions), the issues, slug, url; pages already deleted are left out
  ticket.py deleted --root ROOT --slug UUID
      record that the owner deleted that page: ticket/page.json and run.md's Ticket page line,
      or the question records' explain.deleted; nothing then links or republishes it

Needs Python 3.9+. The look is explain.py's (the repo's .claude/explainer-theme.json).
"""
from __future__ import annotations

import argparse, datetime as dt, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import explain  # noqa: E402  (the same folder: theme, Markdown and CSS are shared)
from explain import esc, inline, md  # noqa: E402

RUN_SECTIONS = ("State", "Issue", "Product decisions", "Notes for agents", "Log", "Waiting on the owner")
STAGES = [("picked", "Picked"), ("planned", "Plan agreed"), ("built", "Built"),
          ("checked", "Checks"), ("pr", "Pull request"), ("merged", "Merged")]
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


# ---------------------------------------------------------------- config

def config() -> dict:
    for d in [Path.cwd(), *Path.cwd().parents]:
        f = d / ".claude" / "implement.config.json"
        if f.is_file():
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                return {}
    return {}


def enabled() -> bool:
    return str(config().get("ticket_page", "off")).lower() in ("on", "true", "always")


# ---------------------------------------------------------------- reading the run

def strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def run_sections(text: str) -> dict[str, str]:
    """run.md's own sections. The issue body inside "## Issue" has ## headings of its own, so
    a heading ends a section only when it is one of run.md's (RUN_SECTIONS)."""
    out: dict[str, list[str]] = {}
    cur = None
    for line in strip_comments(text).splitlines():
        m = re.match(r"##\s+(.+?)\s*$", line)
        name = next((s for s in RUN_SECTIONS if m and m.group(1).startswith(s)), None)
        if name:
            cur = name
            out.setdefault(cur, [])
        elif cur:
            out[cur].append(line)
    return {k: "\n".join(v).strip() for k, v in out.items()}


def state_fields(state: str) -> dict[str, str]:
    f = {}
    for line in state.splitlines():
        m = re.match(r"\s*-\s*([^:]+):\s*(.*)$", line)
        if m:
            f[m.group(1).strip()] = m.group(2).strip()
    return f


def md_sections(text: str, level: str) -> tuple[str, dict[str, str]]:
    """Text before the first heading of `level` (## or ###), and each such section's body."""
    head, out, cur = [], {}, None
    for line in text.splitlines():
        m = re.match(rf"{level}\s+(.+?)\s*$", line)
        if m:
            cur = m.group(1)
            out[cur] = []
        elif cur is None:
            head.append(line)
        else:
            out[cur].append(line)
    return "\n".join(head).strip(), {k: "\n".join(v).strip() for k, v in out.items()}


def pick(sections: dict[str, str], *names: str) -> str:
    for n in names:
        for k, v in sections.items():
            if k.lower().startswith(n.lower()) and v:
                return v
    return ""


def issue_parts(body: str) -> tuple[str, dict[str, str]]:
    """The issue body: drop the title and URL lines run.md keeps above it."""
    lines = [l for l in body.splitlines()
             if not re.match(r"\s*(-\s*)?(Title:|URL:)", l) and not re.match(r"\s*https?://\S+\s*$", l)]
    head, secs = md_sections("\n".join(lines), "##")
    return head, secs


META = re.compile(r"\s*\**(Branch|Tier|Status|Commits|Base)\**:", re.I)


def brief_parts(text: str) -> tuple[str, dict[str, str]]:
    """The brief's opening (after its title and Branch/Tier/Status lines) and its sections.
    Briefs come in more than one layout: the planner's (`## Build brief`, then `###` sections,
    `## Slice k` around a split issue's) and Inline plans (`# Plan: …`, then `##` sections), so
    every ## or ### heading starts a section; one named twice (a split issue's Changes) keeps both."""
    lines = strip_comments(text).splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and re.match(r"#{1,3}\s", lines[0]):
        lines.pop(0)
    head, secs, cur, fence = [], {}, None, False
    for line in lines:
        if re.match(r"\s*(```|~~~)", line):
            fence = not fence
        m = None if fence else re.match(r"#{1,3}\s+(.+?)\s*$", line)
        if m:
            cur = m.group(1)
            secs.setdefault(cur, [])
        elif cur is None:
            if not META.match(line):
                head.append(line)
        else:
            secs[cur].append(line)
    return "\n".join(head).strip(), {k: "\n".join(v).strip() for k, v in secs.items()}


def unwrap(text: str) -> str:
    """Hard-wrapped Markdown as the page should read it: a paragraph's lines (and a list item's
    continuation lines) joined with spaces; lists, tables, headings and code blocks kept apart.
    A heading inside the text becomes a bold line of its own."""
    out, fence = [], False
    for line in (text or "").splitlines():
        if re.match(r"\s*(```|~~~)", line):
            fence = not fence
            out.append(line)
            continue
        if fence:
            out.append(line)
            continue
        h = re.match(r"\s*#{1,6}\s+(.+?)\s*#*$", line)
        if h:
            out += ["", f"**{h.group(1)}**", ""]
            continue
        starts = not line.strip() or re.match(r"\s*([-*+]|\d+[.)])\s", line) or line.lstrip().startswith("|")
        prev = out[-1] if out else ""
        if not starts and prev.strip() and not prev.lstrip().startswith(("|", "```", "~~~")):
            out[-1] = prev.rstrip() + " " + line.strip()
        else:
            out.append(line)
    return "\n".join(out)


def prose(text: str) -> str:
    return md(unwrap(text))


PATH = re.compile(r"`([\w.@-]+(?:/[\w.@\[\]+-]+)+\.[\w]+)(?::[\d,-]+)?`")


def touched(changes: str, repo: Path | None = None) -> list[str]:
    """File paths the brief's Changes name, in order, once each. A path given relative to an
    earlier one (`Control/Services/X.cs`) is left out: its first folder is neither in the repo
    nor the first folder of another path."""
    paths = list(dict.fromkeys(m.group(1) for m in PATH.finditer(changes or "")))
    tops = {p.split("/")[0] for p in paths}
    tops = {t for t in tops if sum(p.startswith(t + "/") for p in paths) > 1}
    return [p for p in paths if p.split("/")[0] in tops or (repo is not None and (repo / p.split("/")[0]).exists())]


def area(path: str) -> str:
    parts = path.split("/")[:-1]
    if not parts:
        return "(repo root)"
    if len(parts) > 2 and parts[1] in ("src", "tests", "test", "lib", "packages", "apps"):
        return f"{parts[0]}/{parts[1]}/{parts[2]}"
    return "/".join(parts[:2])


def first_paragraphs(text: str, n: int = 2) -> str:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    return "\n\n".join(paras[:n])


def records(run_dir: Path) -> list[dict]:
    out = []
    for f in sorted((run_dir / "questions").glob("*.json"), key=explain.id_key):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(r, dict) and r.get("id"):
            out.append(r)
    return out


IMG = tuple(explain.IMAGE_TYPES)
MAX_BUILT = 6


def design_refs(issue_text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """From the issue's `Design:` lines: links (label, https url) and image files it names."""
    links, images = [], []
    for line in issue_text.splitlines():
        if not re.match(r"\s*(-\s*)?\**Design\**:", line):
            continue
        links += re.findall(r"\[([^\]]+)\]\((https://[^)\s]+)\)", line)
        for m in re.findall(r"`([^`\s]+)`|\(([^)\s]+)\)", line):
            path = m[0] or m[1]
            if path.lower().endswith(IMG) and not path.startswith("http"):
                images.append(path)
    return list(dict.fromkeys(links)), list(dict.fromkeys(images))


def brief_pictures(text: str) -> list[dict]:
    """The brief's "Pictures" section as explain.py visuals, in order: `#### Title` names the
    next one; `![caption](path)` is a picture (a design export, a screenshot); a ```mermaid
    block a diagram (flow, architecture, database); a line of text right after one is its caption."""
    out, title, i = [], "", 0
    lines = (text or "").splitlines()
    while i < len(lines):
        line = lines[i]
        h = re.match(r"#{4,}\s+(.+)", line)
        img = re.match(r"\s*!\[([^\]]*)\]\(([^)\s]+)\)", line)
        fence = re.match(r"\s*```+\s*mermaid\s*$", line)
        if h:
            title = h.group(1).strip()
        elif img:
            out.append({"kind": "image", "path": img.group(2), "caption": img.group(1), "title": title})
            title = ""
        elif fence:
            body, i = [], i + 1
            while i < len(lines) and not re.match(r"\s*```+\s*$", lines[i]):
                body.append(lines[i]); i += 1
            out.append({"kind": "mermaid", "source": "\n".join(body), "title": title})
            title = ""
        elif line.strip() and out and not out[-1].get("caption") and not re.match(r"\s*[-*#|]", line):
            out[-1]["caption"] = line.strip()
        i += 1
    return out


DESIGN_NAME = re.compile(r"(^|[-_. ])(design|mockup|figma)([-_. ]?\d*)?$", re.I)  # as usage.py


def shots(run_dir: Path) -> tuple[list[tuple[Path, Path | None]], list[Path]]:
    """What was built, each with the design it was compared with: the screenshots skill saves
    that design beside the app picture as <name>-design.<ext>. Pictures come from the slices'
    kept copies (<run>/usage/<slice>-img/, newest slice first), else the folder of the issue's
    latest `screenshots` event; designs from that folder. At most MAX_BUILT pairs, and the
    designs nothing was built against yet."""
    folder = None
    events = run_dir.parent / "events.jsonl"
    if events.is_file():
        for line in events.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if str(e.get("issue")) == run_dir.name and e.get("type") == "screenshots" and e.get("dir"):
                folder = Path(str(e["dir"]))
    found = sorted(f for f in folder.rglob("*") if f.suffix.lower() in IMG) if folder and folder.is_dir() else []
    designs = {DESIGN_NAME.sub("", f.stem): f for f in found if DESIGN_NAME.search(f.stem)}
    folders = sorted((d for d in (run_dir / "usage").glob("*-img") if d.is_dir()),
                     key=lambda d: d.stat().st_mtime, reverse=True)
    built = [f for d in folders for f in sorted(d.iterdir()) if f.suffix.lower() in IMG and not DESIGN_NAME.search(f.stem)] \
        or [f for f in found if not DESIGN_NAME.search(f.stem)]
    pairs = [(b, designs.get(re.sub(r"^\d+-", "", b.stem)) or designs.get(b.stem)) for b in built[:MAX_BUILT]]
    used = {d for _, d in pairs if d}
    return pairs, [d for d in designs.values() if d not in used][:MAX_BUILT]


def words_file(run_dir: Path) -> dict[str, str]:
    """<run>/ticket/words.md (the page's own words passed through the repo's humanize_skill),
    when it is newer than brief.md: its ## In short and ## How it is understood."""
    f, b = run_dir / "ticket" / "words.md", run_dir / "brief.md"
    if not f.is_file() or (b.is_file() and b.stat().st_mtime > f.stat().st_mtime):
        return {}
    return md_sections(f.read_text(encoding="utf-8"), "##")[1]


def marks(run_dir: Path) -> dict[str, str]:
    """When each stage first started (usage-marks.tsv: ts, session, slice, stage, ...)."""
    out = {}
    f = run_dir / "usage-marks.tsv"
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
            c = line.split("\t")
            if len(c) > 3 and not line.startswith("#"):
                out.setdefault(c[3], c[0])
    return out


def load_run(run_dir: Path) -> dict:
    rm = (run_dir / "run.md").read_text(encoding="utf-8") if (run_dir / "run.md").is_file() else ""
    rj = {}
    if (run_dir / "run.json").is_file():
        try:
            rj = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        except ValueError:
            rj = {}
    brief = (run_dir / "brief.md").read_text(encoding="utf-8") if (run_dir / "brief.md").is_file() else ""
    return {"sections": run_sections(rm), "json": rj, "brief": brief, "marks": marks(run_dir),
            "records": records(run_dir), "report": (run_dir / "report.md").is_file()}


# ---------------------------------------------------------------- where it stands

def progress(run: dict, st: dict) -> tuple[dict[str, str], str]:
    """Each stage reached ("" = not yet) with its date, and the current one."""
    rj, log = run["json"], run["sections"].get("Log", "")
    stage = str(rj.get("stage") or st.get("Stage", "plan")).split()[0].lower()
    approved = re.search(r"approved\s*(\d{4}-\d{2}-\d{2})?", st.get("Brief", ""))
    checks = re.findall(r"full checks[^:]*:\s*(\d+) of (\d+) passed", log)
    pr = (rj.get("pr") or {}) if isinstance(rj.get("pr"), dict) else {}
    merged = stage in ("merged", "done") or rj.get("outcome") == "done"
    m = run["marks"]
    reached = {
        "picked": (m.get("plan") or rj.get("stageSince") or "")[:10] or "yes",
        "planned": (approved.group(1) or "yes") if approved else "",
        "built": (m.get("build") or "yes")[:10] if (run["report"] and stage in ("build", "pr", "merged", "done")) else "",
        "checked": f"{checks[-1][0]} of {checks[-1][1]} passed" if checks else "",
        "pr": f"#{pr.get('number')}" if pr.get("number") else "",
        "merged": (m.get("merged") or "yes")[:10] if merged else "",
    }
    if merged:
        reached.update({k: v or "yes" for k, v in reached.items()})
    current = next((k for k, _ in reversed(STAGES) if reached[k]), "picked")
    return reached, current


def stage_strip(reached: dict, current: str, parked: str) -> str:
    items = []
    for k, label in STAGES:
        cls = "now" if k == current else "done" if reached[k] else "todo"
        note = reached[k] if reached[k] not in ("", "yes") else ""
        items.append(f'<li class="{cls}"><span class="dot" aria-hidden="true"></span><b>{esc(label)}</b>'
                     f'{f"<small>{esc(note)}</small>" if note else ""}</li>')
    park = f'<p class="parked">Waiting on you: {esc(parked)}</p>' if parked else ""
    return f'<ol class="stages" aria-label="Where it stands">{"".join(items)}</ol>{park}'


# ---------------------------------------------------------------- page

CSS = """
.stages{list-style:none;display:flex;flex-wrap:wrap;gap:6px;padding:0;margin:18px 0 4px}
.stages li{display:flex;align-items:center;gap:8px;padding:6px 12px;border:1px solid var(--border);border-radius:999px;font-size:14px;color:var(--muted)}
.stages li small{font-size:12px;opacity:.85}
.stages .dot{width:10px;height:10px;border-radius:50%;border:2px solid var(--muted)}
.stages .done{color:var(--ink)}
.stages .done .dot{background:var(--good);border-color:var(--good)}
.stages .now{color:var(--ink);border-color:var(--accent);background:color-mix(in srgb,var(--accent) 12%,transparent)}
.stages .now .dot{background:var(--accent);border-color:var(--accent)}
.parked{margin:8px 0 0;color:var(--bad);font-weight:600}
.links{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 0;padding:0;list-style:none}
.links a,.links span{display:inline-flex;align-items:center;min-height:36px;padding:4px 12px;border:1px solid var(--border);border-radius:999px;text-decoration:none;font-size:14px;background:var(--surface)}
.links span{color:var(--muted)}
section.t{margin:34px 0 0;max-width:52em}
section.t h2{font-size:clamp(20px,2.4vw,26px);margin:0 0 8px}
section.t p{margin:.5em 0}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px 16px}
.card h3{margin:0 0 6px;font-size:16px}
.empty{color:var(--muted);font-style:italic}
.proposed{color:var(--accent);font-weight:600}
section.t h3{margin:1.1em 0 .3em;font-size:17px}
details{margin:.6em 0}
summary{cursor:pointer;color:var(--support);min-height:32px;display:flex;align-items:center}
.areas li{margin:.2em 0}
.areas small{color:var(--muted)}
.log li{font-size:14px;color:var(--muted)}
.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
.visuals h3{margin:10px 0 0;font-size:17px}
"""


# Mermaid drawn in the page's own colours (as explain.py draws it), and pictures that open full size.
SCRIPT = r"""
{
  for(const im of document.querySelectorAll('figure img'))im.addEventListener('click',()=>im.classList.toggle('full'));
  let n=0;const v=k=>getComputedStyle(document.documentElement).getPropertyValue('--'+k).trim();
  const draw=async()=>{if(!window.mermaid)return;try{await document.fonts.ready}catch(e){}
    mermaid.initialize({startOnLoad:false,securityLevel:'strict',theme:'base',fontFamily:v('font'),
      themeVariables:{background:v('surface'),primaryColor:v('surface'),primaryTextColor:v('ink'),primaryBorderColor:v('support'),
        secondaryColor:v('code-bg'),tertiaryColor:v('bg'),lineColor:v('muted'),textColor:v('ink'),noteBkgColor:v('code-bg'),
        noteTextColor:v('ink'),actorBkg:v('surface'),actorBorder:v('support'),signalColor:v('ink'),signalTextColor:v('ink'),
        attributeBackgroundColorOdd:v('surface'),attributeBackgroundColorEven:v('code-bg'),edgeLabelBackground:v('surface'),
        clusterBkg:v('code-bg'),clusterBorder:v('border'),fontFamily:v('font')}});
    for(const d of document.querySelectorAll('.mmd')){const src=d.dataset.src||(d.dataset.src=d.querySelector('.mmd-src')?.textContent||'');
      try{const {svg}=await mermaid.render('m'+(++n),src);d.innerHTML=svg}catch(e){d.innerHTML='<pre class="mmd-src"></pre>';d.firstChild.textContent=src}}};
  new MutationObserver(draw).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change',draw);
  draw();
}
"""


def links_row(run: dict, st: dict, repo: str) -> str:
    rj = run["json"]
    issue = rj.get("issue") or {}
    out = []
    url = issue.get("url") or next(iter(re.findall(r"https://github\.com/\S+/issues/\d+", run["sections"].get("Issue", ""))), "")
    if url:
        out.append(f'<a href="{esc(url)}">Issue #{esc(issue.get("number") or url.rsplit("/", 1)[-1])}</a>')
    branch = rj.get("branch") or st.get("Branch", "").split(" ")[0]
    pr = rj.get("pr") if isinstance(rj.get("pr"), dict) else {}
    if branch and repo and pr.get("number"):
        out.append(f'<a href="https://github.com/{esc(repo)}/tree/{esc(branch)}">Branch {esc(branch)}</a>')
    elif branch:
        out.append(f'<span>Branch {esc(branch)} (local until the PR)</span>')
    if pr.get("number"):
        url = pr.get("url") or (f"https://github.com/{repo}/pull/{pr['number']}" if repo else "")
        state = " (draft)" if pr.get("draft") else ""
        out.append(f'<a href="{esc(url)}">PR #{esc(pr["number"])}{state}</a>' if url else f"<span>PR #{esc(pr['number'])}</span>")
    for label, href in design_refs(run["sections"].get("Issue", ""))[0][:3]:
        out.append(f'<a href="{esc(href)}">Design: {esc(label)}</a>')
    pages = list(dict.fromkeys((r.get("explain") or {}).get("page") for r in run["records"]
                               if (r.get("explain") or {}).get("page") and not (r.get("explain") or {}).get("deleted")))
    for i, p in enumerate(pages):
        if re.match(r"https://", p):
            out.append(f'<a href="{esc(p)}">Questions{f" (round {i + 1})" if len(pages) > 1 else ""}</a>')
    return f'<ul class="links">{"".join(f"<li>{x}</li>" for x in out)}</ul>' if out else ""


def section(title: str, body: str, empty: str = "") -> str:
    if not body.strip():
        if not empty:
            return ""
        body = f'<p class="empty">{esc(empty)}</p>'
    return f'<section class="t"><h2>{esc(title)}</h2>{body}</section>'


def decisions_html(run: dict) -> str:
    page_of = {r["id"]: (r.get("explain") or {}).get("page") for r in run["records"]}
    lines = [l for l in run["sections"].get("Product decisions", "").splitlines() if l.strip().startswith("-")]
    items = []
    for l in lines:
        text = re.sub(r"^\s*-\s*", "", l).replace("->", "→")
        m = re.match(r"(D-[\w-]+)", text)
        h = inline(text)
        if m and page_of.get(m.group(1)) and re.match(r"https://", page_of[m.group(1)]):
            h = h.replace(m.group(1), f'<a href="{esc(page_of[m.group(1)])}#q-{esc(explain.slug(m.group(1)))}">{m.group(1)}</a>', 1)
        items.append(f"<li>{h}</li>")
    waiting = [r for r in run["records"] if r.get("status", "open") == "open" and r.get("asked")]
    for r in waiting:
        page = (r.get("explain") or {}).get("page")
        q = inline(r.get("question", ""))
        link = f' <a href="{esc(page)}#q-{esc(explain.slug(r["id"]))}">answer on its page</a>' if page else ""
        items.append(f'<li><strong>Waiting on you:</strong> {esc(r["id"])} {q}{link}</li>')
    return f"<ul>{''.join(items)}</ul>" if items else ""


def title_of(run_dir: Path) -> str:
    """'#92 Rate limiting for people and AI controllers': the page's and the artifact's title."""
    run = load_run(run_dir)
    issue = run["json"].get("issue") or {}
    title = issue.get("title") or ""
    if not title:
        for l in run["sections"].get("Issue", "").splitlines():
            if l.strip() and not re.match(r"\s*(-\s*)?URL:|\s*https?://", l):
                title = re.sub(r"^\s*-\s*Title:\s*", "", l.strip())
                break
    return f"#{issue.get('number') or run_dir.name} {title}".strip()[:120]


# ---------------------------------------------------------------- the plan, in full

# What a plan the owner approves must say (reference/ticket-page.md, "The plan for approval"):
# each entry is the names a brief's section may start with, in the planner's or an Inline layout.
PLAN_NEEDS = (("Changes", "Files to change", "Files"), ("Tests",), ("Verification",),
              ("Risks",))
WARNINGS: list[str] = []  # the last render's (a diagram whose label was escaped, a missing picture)
SHOWN_ELSEWHERE = ("In short", "Pictures")  # drawn in their own parts of the page
FOLDED = ("Context the implementer needs",)


def plan_body(text: str, pg: "explain.Page", holder: dict) -> str:
    """A brief section as the page shows it: its Markdown, with each ```mermaid block drawn."""
    out, rest, lines, i = [], [], (text or "").splitlines(), 0
    while i < len(lines):
        if re.match(r"\s*```+\s*mermaid\s*$", lines[i]):
            if rest:
                out.append(prose("\n".join(rest))); rest = []
            body, i = [], i + 1
            while i < len(lines) and not re.match(r"\s*```+\s*$", lines[i]):
                body.append(lines[i]); i += 1
            out.append(pg.visual({"kind": "mermaid", "source": "\n".join(body)}, holder))
        else:
            rest.append(lines[i])
        i += 1
    if rest:
        out.append(prose("\n".join(rest)))
    return "".join(out)


def plan_section(bsecs: dict[str, str], approved: bool, pg: "explain.Page", holder: dict) -> str:
    """The whole brief, every section in its order: open and asking for approval before the plan
    is agreed, folded under "The full agreed plan" after."""
    parts = []
    for name, text in bsecs.items():
        if not text.strip() or any(name.lower().startswith(s.lower()) for s in SHOWN_ELSEWHERE):
            continue
        label = re.sub(r"\s*\((?:[^()]*)\)\s*$", "", name).strip() or name
        body = plan_body(text, pg, holder)
        if any(name.lower().startswith(s.lower()) for s in FOLDED):
            parts.append(f"<details><summary>{esc(label)}</summary>{body}</details>")
        else:
            parts.append(f"<h3>{esc(label)}</h3>{body}")
    if not parts:
        return ""
    if approved:
        return section("The plan", f"<details><summary>The full agreed plan</summary>{''.join(parts)}</details>")
    return section("The plan, waiting for your approval",
                   '<p class="proposed">This is the whole plan you are asked to approve: what changes, the tests, '
                   "how it is checked, the decisions, the docs and the risks.</p>" + "".join(parts))


def plan_problems(run_dir: Path) -> list[str]:
    """What keeps brief.md from being a plan the owner can approve (empty when it is one)."""
    f = run_dir / "brief.md"
    if not f.is_file() or not f.read_text(encoding="utf-8").strip():
        return ["no brief.md in the run folder: write the plan there (Inline too) before asking"]
    secs = brief_parts(f.read_text(encoding="utf-8"))[1]
    return [f"brief.md has no {names[0]} section" for names in PLAN_NEEDS if not pick(secs, *names)]


def plan_waiting(run_dir: Path) -> bool:
    """A plan written and not yet approved that a parked question asks the owner to approve."""
    rm = run_dir / "run.md"
    if not (run_dir / "brief.md").is_file() or not rm.is_file():
        return False
    if "approved" in state_fields(run_sections(rm.read_text(encoding="utf-8")).get("State", "")).get("Brief", ""):
        return False
    return any(r.get("class") == "plan_approval" and r.get("status", "open") == "open" for r in records(run_dir))


def plan_check(run_dir: Path) -> tuple[str, list[str]]:
    """The published page's url when it shows the current brief.md, else what is missing."""
    problems = plan_problems(run_dir)
    pj, page = page_json(run_dir), run_dir / "ticket" / "index.html"
    if pj.get("deleted_at"):
        problems.append("the ticket page was deleted: publish a new one (run.sh plan-page)")
    elif not pj.get("url") or not page.is_file():
        problems.append("the plan page is not published: run.sh plan-page, publish it, then --link")
    else:
        brief = run_dir / "brief.md"
        if brief.is_file() and brief.stat().st_mtime > page.stat().st_mtime:
            problems.append("brief.md changed after the page was made: run.sh plan-page and publish again")
        elif pj.get("published_mtime") != int(page.stat().st_mtime):
            problems.append("the page was re-made after it was published: publish it again (run.sh plan-page)")
    return ("" if problems else pj["url"]), problems


def render(run_dir: Path, theme: dict, repo_name: str, repo: Path | None = None) -> str:
    run = load_run(run_dir)
    secs, rj = run["sections"], run["json"]
    st = state_fields(secs.get("State", ""))
    issue = rj.get("issue") or {}
    ihead, isecs = issue_parts(secs.get("Issue", ""))
    bhead, bsecs = brief_parts(run["brief"])
    approved = "approved" in st.get("Brief", "")
    planned = bool(run["brief"].strip())  # shown from the first draft: the owner approves what they can see
    reached, current = progress(run, st)

    what = first_paragraphs(pick(isecs, "Description", "Summary", "Goal", "Context") or ihead, 2)
    reqs = pick(isecs, "Requirements")
    words = words_file(run_dir) if approved else {}
    short = (pick(words, "In short") or pick(bsecs, "In short")) if planned else ""
    what_html = ((f'<div class="lede">{prose(short)}</div><h3>The issue says</h3>' if short else "")
                 + prose(what) + (f"<h3>Requirements</h3>{prose(reqs)}" if reqs else ""))
    ac = pick(isecs, "Acceptance criteria", "Acceptance", "Done when")
    ac_html = prose(re.sub(r"^(\s*[-*]\s*)\[[ xX]\]\s*", r"\1", ac, flags=re.M)) if ac else ""

    opening = bhead or next((v for k, v in bsecs.items() if re.match(r"(summary|goal|approach|understanding|context)\b", k, re.I)
                             and not k.lower().startswith("context the implementer")), "")
    understood = prose(pick(words, "How it is understood") or first_paragraphs(opening, 3)) if opening and planned else ""
    if understood and not approved:
        understood = '<p class="proposed">Proposed: waiting for your approval.</p>' + understood
    pg = explain.Page(repo or Path.cwd())
    holder = {"_dir": str(run_dir)}
    pics = []
    design_imgs = design_refs(secs.get("Issue", ""))[1]
    if design_imgs:
        pics.append("<h3>The design</h3>" + "".join(
            pg.visual({"kind": "image", "path": p, "caption": p}, holder) for p in design_imgs))
    drawn = brief_pictures(pick(bsecs, "Pictures")) if planned else []
    if drawn:
        pics.append("<h3>Designs and diagrams from the plan</h3>" + "".join(pg.visual(v, holder) for v in drawn))
    pairs, lone = shots(run_dir)
    if lone:
        pics.append("<h3>The design</h3>" + "".join(
            pg.visual({"kind": "image", "path": str(f), "caption": f.stem}, holder) for f in lone))
    if pairs:
        rows = []
        for built, design in pairs:
            one = pg.visual({"kind": "image", "path": str(built), "caption": f"As built: {built.stem}"}, holder)
            rows.append(f'<div class="pair">{pg.visual({"kind": "image", "path": str(design), "caption": "Design"}, holder)}{one}</div>'
                        if design else one)
        heading = "As built, beside its design" if any(d for _, d in pairs) else "As built"
        pics.append(f"<h3>{heading}</h3>" + "".join(rows))
    pics_html = f'<div class="visuals">{"".join(pics)}</div>' if pics else ""
    files = touched("\n".join(v for k, v in bsecs.items() if re.match(r"(changes|where)\b", k, re.I)), repo)
    by_area: dict[str, list[str]] = {}
    for f in files:
        by_area.setdefault(area(f), []).append(f)
    areas = ""
    if by_area and planned:
        areas = ('<ul class="areas">' + "".join(
            f"<li><code>{esc(a)}</code> <small>{len(fs)} file{'s' if len(fs) != 1 else ''}</small></li>"
            for a, fs in by_area.items()) + "</ul>"
            + f"<details><summary>Every file the plan names ({len(files)})</summary><ul>"
            + "".join(f"<li><code>{esc(f)}</code></li>" for f in files) + "</ul></details>")
    out_scope = pick(bsecs, "Out of scope", "Not in scope", "Scope") if planned else ""
    inout = ""
    if planned and (areas or out_scope):
        inout = (f'<div class="cols"><div class="card"><h3>In: the areas it touches</h3>{areas or "<p class=empty>None named.</p>"}</div>'
                 f'<div class="card"><h3>Out</h3>{prose(out_scope) if out_scope else "<p class=empty>Nothing named.</p>"}</div></div>')
    decided = pick(bsecs, "Decided for you") if planned else ""
    if decided.strip().lower().rstrip(".") in ("none", "- none"):
        decided = ""
    dec_html = decisions_html(run) + (f"<h3>Decided for you</h3>{prose(decided)}" if decided else "")
    log = [re.sub(r"^\s*-\s*", "", l) for l in secs.get("Log", "").splitlines() if l.strip().startswith("-")]
    log_html = ("<details><summary>The run's latest log lines</summary><ul class=\"log\">"
                + "".join(f"<li>{inline(l)}</li>" for l in log[-6:]) + "</ul></details>") if log else ""

    plan = plan_section(bsecs, approved, pg, holder)
    WARNINGS[:] = pg.warnings
    bits = [st.get("Goal", ""), f"lane {st['Lane']}" if st.get("Lane") else "",
            st.get("Tier", "").split(" ")[0], f"updated {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}"]
    sub = " · ".join(b for b in bits if b)
    parked = st.get("Parked on", "")
    body = (section("What it delivers", what_html, "The issue has no description.")
            + section("Acceptance criteria", ac_html, "The issue lists none.")
            + section("How it is understood", understood + inout,
                      "Not planned yet: the agreed understanding appears here once the plan is approved.")
            + (plan if not approved else "")
            + section("Pictures", pics_html)
            + section("Decisions", dec_html, "None yet.")
            + (plan if approved else "")
            + section("Latest", log_html))
    search = ("A one-page summary of one software ticket being delivered: its goal, acceptance criteria, "
              "the agreed plan's understanding, decisions and where it stands, with links to the issue and PR.")
    fonts = theme["fonts"].get("css") or ""
    head_links = (f'<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="{esc(fonts)}">'
                  if fonts.startswith("https://fonts.googleapis.com/") else "")
    page_title = title_of(run_dir)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(page_title)}</title>
<meta name="claude:search" content="{esc(search)}">
{head_links}<style>{explain.theme_css(theme)}{explain.CSS}{CSS}</style></head><body>
<header class="top"><div class="in"><h1>{esc(page_title)}</h1><p>{esc(sub)}</p>
{stage_strip(reached, current, parked)}{links_row(run, st, repo_name)}<div style="height:14px"></div></div></header>
<main>{body}</main>
<footer>Made from the run's own files (run.md, brief.md, run.json) by ai-sdlc's ticket.py, and re-made at each stage. GitHub stays the record.</footer>
{f'<script src="{explain.MERMAID}"></script>' if pg.uses_mermaid else ""}<script>{SCRIPT}</script>
</body></html>
"""


# ---------------------------------------------------------------- commands

def words_due(run_dir: Path) -> tuple[Path, Path] | None:
    """With humanize_skill set and an approved brief whose page words have not been passed
    through it (or have changed since): write ticket/words-source.md and return (source, dest)."""
    skill = str(config().get("humanize_skill") or "").strip()
    st = state_fields(run_sections((run_dir / "run.md").read_text(encoding="utf-8")).get("State", "")) \
        if (run_dir / "run.md").is_file() else {}
    if not skill or "approved" not in st.get("Brief", "") or not (run_dir / "brief.md").is_file() or words_file(run_dir):
        return None
    head, secs = brief_parts((run_dir / "brief.md").read_text(encoding="utf-8"))
    opening = head or next((v for k, v in secs.items() if re.match(r"(summary|goal|approach|understanding|context)\b", k, re.I)
                            and not k.lower().startswith("context the implementer")), "")
    short, understood = pick(secs, "In short"), first_paragraphs(unwrap(opening), 3)
    if not (short or understood):
        return None
    src, dest = run_dir / "ticket" / "words-source.md", run_dir / "ticket" / "words.md"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(f"## In short\n\n{short}\n\n## How it is understood\n\n{understood}\n", encoding="utf-8")
    return src, dest


def page_json(run_dir: Path) -> dict:
    f = run_dir / "ticket" / "page.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except ValueError:
        return {}


def run_dirs_of(root: Path, goal: str, issues: list[str]) -> list[Path]:
    """The run folders of these issues, or of every run whose run.md State names the goal."""
    if issues:
        return [root / i.lstrip("#") for i in issues if (root / i.lstrip("#") / "run.md").is_file()]
    out = []
    for d in sorted((p for p in root.iterdir() if p.is_dir() and p.name.isdigit()), key=lambda p: int(p.name)):
        if (d / "run.md").is_file():
            st = state_fields(run_sections((d / "run.md").read_text(encoding="utf-8")).get("State", ""))
            if st.get("Goal", "").split(" ")[0] == goal:
                out.append(d)
    return out


def artefacts(root: Path, goal: str, issues: list[str]) -> list[tuple[str, list[str], str, str]]:
    """(kind, issues, slug, url) for each page still published: ticket pages, then question pages
    (one line per page, however many records link it)."""
    found: dict[str, list] = {}
    for d in run_dirs_of(root, goal, issues):
        pj = page_json(d)
        if pj.get("slug") and not pj.get("deleted_at"):
            found.setdefault(pj["slug"], ["ticket", [], pj["slug"], pj.get("url", "")])[1].append(d.name)
        for r in records(d):
            ex = r.get("explain") or {}
            if ex.get("slug") and not ex.get("deleted"):
                row = found.setdefault(ex["slug"], ["questions", [], ex["slug"], ex.get("page", "")])
                if d.name not in row[1]:
                    row[1].append(d.name)
    return [tuple(v) for v in found.values()]


def mark_deleted(root: Path, slug_: str) -> list[str]:
    """Record the owner's deletion of a page wherever a run links it; returns what changed."""
    when = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    marked = []
    for d in sorted(p for p in root.iterdir() if p.is_dir() and (p / "run.md").is_file()):
        pj = page_json(d)
        if pj.get("slug") == slug_ and not pj.get("deleted_at"):
            pj["deleted_at"] = when
            (d / "ticket" / "page.json").write_text(json.dumps(pj, indent=2) + "\n", encoding="utf-8")
            set_state_line(d / "run.md", "Ticket page", f"deleted {when[:10]} (was {pj.get('url', '')})")
            marked.append(f"#{d.name} ticket page")
        for f in sorted((d / "questions").glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            recs = data if isinstance(data, list) else [data]
            changed = False
            for r in recs:
                ex = r.get("explain") if isinstance(r, dict) else None
                if isinstance(ex, dict) and ex.get("slug") == slug_ and not ex.get("deleted"):
                    ex["deleted"] = when
                    changed = True
            if changed:
                with open(f, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
                marked.append(f"#{d.name} {f.stem}")
    return marked


def set_state_line(run_md: Path, key: str, value: str) -> None:
    text = run_md.read_text(encoding="utf-8")
    line = f"- {key}: {value}"
    if re.search(rf"(?m)^- {re.escape(key)}:.*$", text):
        text = re.sub(rf"(?m)^- {re.escape(key)}:.*$", lambda _: line, text, count=1)
    else:
        text = re.sub(r"(?m)^(## State\s*\n(?:- .*\n|<!--.*\n)*)", lambda m: m.group(1) + line + "\n", text, count=1)
    with open(run_md, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # redirected output on Windows is not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="ticket.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("page"); p.add_argument("run_dir", type=Path); p.add_argument("--out", type=Path)
    p.add_argument("--theme", type=Path); p.add_argument("--repo", type=Path)
    p.add_argument("--if-enabled", action="store_true")
    l = sub.add_parser("link"); l.add_argument("run_dir", type=Path)
    l.add_argument("--url", required=True); l.add_argument("--slug", required=True)
    l.add_argument("--version", default="", help="the version the publish returned, for the next republish")
    i = sub.add_parser("info"); i.add_argument("run_dir", type=Path)
    d = sub.add_parser("due"); d.add_argument("run_dirs", nargs="+", type=Path)
    sub.add_parser("enabled")
    pc = sub.add_parser("plan-check"); pc.add_argument("run_dir", type=Path)
    pc.add_argument("--brief-only", action="store_true", help="check brief.md only (before publishing)")
    ar = sub.add_parser("artefacts"); ar.add_argument("--root", required=True, type=Path)
    ar.add_argument("--goal", default=""); ar.add_argument("--issue", nargs="*", default=[])
    de = sub.add_parser("deleted"); de.add_argument("--root", required=True, type=Path)
    de.add_argument("--slug", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "artefacts" and not (a.goal or a.issue):
        ap.error("artefacts needs --goal or --issue")

    if a.cmd == "enabled":
        print("on" if enabled() else "off")
        return 0
    if a.cmd == "plan-check":
        if a.brief_only:
            problems = plan_problems(a.run_dir)
            url = ""
        else:
            url, problems = plan_check(a.run_dir)
        if problems:
            print("\n".join(f"plan-check: {p}" for p in problems), file=sys.stderr)
            return 1
        print(f"plan page: {url}" if url else "plan: ok")
        return 0
    if a.cmd == "info":
        pj = page_json(a.run_dir)
        if pj.get("deleted_at"):
            print(f"title: {title_of(a.run_dir)}")
            print(f"deleted: {pj['deleted_at']} (the owner deleted this page; publish nothing)")
            return 0
        print(f"title: {title_of(a.run_dir)}")
        print(f"slug: {pj.get('slug') or 'new'}")
        if pj.get("version"):
            print(f"version: {pj['version']}")
        due = words_due(a.run_dir)
        if due:
            print(f"words: due {due[0].as_posix()} {due[1].as_posix()} (skill {config().get('humanize_skill')})")
        return 0
    if a.cmd == "artefacts":
        for kind, issues, slug_, url in artefacts(a.root, a.goal, a.issue):
            print(f"{kind}\t{' '.join('#' + i for i in issues)}\t{slug_}\t{url}")
        return 0
    if a.cmd == "deleted":
        if not re.fullmatch(UUID, a.slug):
            print("error: --slug must be the artifact's slug (a UUID)", file=sys.stderr)
            return 1
        marked = mark_deleted(a.root, a.slug)
        print("\n".join(marked) or "nothing links that slug")
        return 0 if marked else 3
    if a.cmd == "due":
        due = []
        for r in a.run_dirs:
            f = r / "ticket" / "index.html"
            if page_json(r).get("deleted_at"):
                continue
            if f.is_file() and page_json(r).get("published_mtime") != int(f.stat().st_mtime):
                due.append(r.as_posix())
        print("\n".join(due))
        return 0 if due else 3
    if a.cmd == "link":
        if not re.match(r"https://", a.url) or not re.fullmatch(UUID, a.slug):
            print("error: --url must be https and --slug the artifact's slug (a UUID)", file=sys.stderr)
            return 1
        f = a.run_dir / "ticket" / "index.html"
        rec = {"url": a.url, "slug": a.slug, "version": a.version, "published_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "published_mtime": int(f.stat().st_mtime) if f.is_file() else None}
        (a.run_dir / "ticket").mkdir(parents=True, exist_ok=True)
        (a.run_dir / "ticket" / "page.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        if (a.run_dir / "run.md").is_file():
            set_state_line(a.run_dir / "run.md", "Ticket page", a.url)
        print(f"linked {a.run_dir.as_posix()} -> {a.url}")
        return 0

    # Off, the page is still made for a plan the owner must approve, and kept once published.
    if a.if_enabled and not (enabled() or page_json(a.run_dir).get("url") or plan_waiting(a.run_dir)):
        return 0
    if not (a.run_dir / "run.md").is_file():
        print(f"error: no run.md in {a.run_dir}", file=sys.stderr)
        return 1
    repo = (a.repo or explain.repo_root()).resolve()
    rj_repo = ""
    try:
        rj_repo = json.loads((a.run_dir / "run.json").read_text(encoding="utf-8")).get("repo", "")
    except (OSError, ValueError):
        pass
    doc = render(a.run_dir, explain.load_theme(a.theme, repo), rj_repo or str(config().get("repo", "")), repo)
    for w in WARNINGS:
        print(f"warning: {w}", file=sys.stderr)
    out = a.out or (a.run_dir / "ticket" / "index.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    # Only the time changed: keep the file, so `due` doesn't ask for a publish that shows nothing new.
    def timeless(s: str) -> str:
        return re.sub(r"updated \d{4}-\d{2}-\d{2} \d{2}:\d{2}", "", s)
    if out.is_file() and timeless(out.read_text(encoding="utf-8")) == timeless(doc):
        print(out.resolve().as_posix() + " (unchanged)")
        return 0
    out.write_text(doc, encoding="utf-8", newline="\n")
    print(out.resolve().as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main())
