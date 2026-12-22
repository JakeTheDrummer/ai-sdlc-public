#!/usr/bin/env python3
"""explain.py - a page that explains the owner's questions, one tab per question.

A question's `context` is at most four lines so a dialog stays quick to answer. When a choice
needs more (a flow, a data model, a screen, the code it touches), the record carries an
optional `explain` block and this script renders one round of questions as a self-contained
HTML page: an Overview tab, then a tab per question with the explanation, diagrams, pictures,
code excerpts and each option's consequences. The page's link then goes into each question's
context (`link`), so the dialog, the GitHub comment and the inbox all point at it.
Shape of `explain`: reference/questions.md, "The explainer page".

  explain.py check FILE...                       validate the explain blocks (and the basics)
  explain.py page FILE... --out PAGE.html [--title T] [--theme THEME.json] [--repo DIR] [--only]
      FILE is a question record, or a JSON list of them (shaping and design sessions, which
      have no run). A record in a run's questions/ folder brings the folder's other open
      questions with it (not merge approvals), and those not yet checked (no status: written
      for this round), so the page shows the whole round the owner is asked, whatever order
      the records were written and checked in; a question with no explain block gets a tab
      with its context and options.
      --only takes just the files given. Images and code paths are read relative to --repo
      (default: the current git checkout) and the record's folder. The theme is --theme, else
      <repo>/.claude/explainer-theme.json, else the default.
  explain.py link FILE... --url URL [--slug UUID] [--only]
      write explain.page (and explain.slug) into each record, the same round as page
  explain.py declaration                         the capabilities to declare on the published page,
      so the owner can answer on it (answers/<key>, written only by the artifact's owner)

Needs Python 3.9+. Exit 1 with one line per problem.
"""
from __future__ import annotations

import argparse, base64, datetime as dt, html, json, re, subprocess, sys
from pathlib import Path

MERMAID = "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.min.js"
HLJS = "https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/highlight.min.js"
KINDS = ("mermaid", "svg", "image", "code")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp", ".svg": "image/svg+xml"}
MAX_IMAGE = 3 * 1024 * 1024
LANGS = {".cs": "csharp", ".ts": "typescript", ".tsx": "typescript", ".js": "javascript", ".jsx": "javascript",
         ".mjs": "javascript", ".py": "python", ".sql": "sql", ".json": "json", ".yaml": "yaml", ".yml": "yaml",
         ".sh": "bash", ".md": "markdown", ".css": "css", ".html": "xml", ".xml": "xml", ".go": "go",
         ".rs": "rust", ".java": "java", ".kt": "kotlin", ".rb": "ruby", ".swift": "swift", ".diff": "diff"}

DEFAULT_THEME = {
    "name": "default",
    "fonts": {"body": "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif",
              "mono": "'JetBrains Mono', ui-monospace, 'Cascadia Code', Consolas, monospace",
              "css": "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap"},
    "light": {"bg": "#fbfaf7", "surface": "#ffffff", "ink": "#1f1e1d", "muted": "#6b6862", "border": "#e6e2d9",
              "accent": "#c96442", "accent_ink": "#ffffff", "support": "#2e6f8e", "good": "#2f7d4f",
              "bad": "#b3261e", "code_bg": "#f4f2ec"},
    "dark": {"bg": "#1f1e1d", "surface": "#2a2926", "ink": "#f0eee6", "muted": "#a6a29a", "border": "#3a3833",
             "accent": "#d97757", "accent_ink": "#1f1e1d", "support": "#6fb3d2", "good": "#6cc08b",
             "bad": "#f2827a", "code_bg": "#252421"},
}
COLOURS = list(DEFAULT_THEME["light"])
# What the published page declares so the owner can answer on it: only the artifact's owner
# writes answers/<question key>; anyone who can open the page reads them.
DECLARATION = {"db": {"rules": [{"path": "answers", "read": "view", "write": "owner"}]}, "user": {}}


# ---------------------------------------------------------------- input

def id_key(path: Path) -> tuple:
    """D-212-10 sorts after D-212-9."""
    return tuple(int(n) if n.isdigit() else n for n in re.split(r"(\d+)", path.stem))


def the_round(files: list[Path], only: bool) -> tuple[list[Path], list[str]]:
    """The given files plus every other open question in the same run's questions/ folder.

    A page covers the whole round the owner is asked, so each question the dialog or form
    shows is on the page too, not only the ones with an explain block. A record with no
    status yet was written for this round and not checked yet (questions.py check stamps
    it), so it is taken too: making the page before checking the rest must not drop them.
    Merge approvals are not questions on a page. List files (shaping) and --only are taken
    as given."""
    if only:
        return files, []
    seen = {f.resolve() for f in files}
    added: list[Path] = []
    for folder in dict.fromkeys(f.resolve().parent for f in files if f.resolve().parent.name == "questions"):
        for f in sorted(folder.glob("*.json"), key=id_key):
            if f.resolve() in seen:
                continue
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(rec, dict) and rec.get("id") and rec.get("status", "open") == "open" \
                    and rec.get("class") != "merge_approval":
                added.append(f); seen.add(f.resolve())
    every = sorted(files + added, key=lambda f: (str(f.resolve().parent), id_key(f))) if added else files
    return every, [f.stem for f in added]


def load_items(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data if isinstance(data, list) else [data]
    for it in items:
        if isinstance(it, dict):
            it.setdefault("_dir", str(path.parent))
            it.setdefault("_file", str(path))
    return items


def visual_problems(v, where: str) -> list[str]:
    if not isinstance(v, dict) or v.get("kind") not in KINDS:
        return [f"{where}: kind must be one of {', '.join(KINDS)}"]
    k, p = v["kind"], []
    if k == "mermaid" and not str(v.get("source", "")).strip():
        p.append(f"{where}: a mermaid visual needs source")
    if k == "svg" and not str(v.get("svg", "")).lstrip().startswith("<svg"):
        p.append(f"{where}: an svg visual needs svg starting with <svg")
    if k == "image":
        ext = Path(str(v.get("path", ""))).suffix.lower()
        if ext not in IMAGE_TYPES:
            p.append(f"{where}: an image needs a path ending {', '.join(IMAGE_TYPES)}")
    if k == "code" and not (str(v.get("code", "")).strip() or v.get("path")):
        p.append(f"{where}: a code excerpt needs code, or path (with lines)")
    if k == "code" and v.get("lines") and not re.fullmatch(r"\d+(-\d+)?", str(v["lines"])):
        p.append(f"{where}: lines must look like 40-62")
    return p


def problems(rec: dict) -> list[str]:
    """What stops a question from going on the page (the record's own rules are questions.py's)."""
    rid = rec.get("id") or "question"
    p = []
    if not str(rec.get("question", "")).strip():
        p.append(f"{rid}: question is required")
    opts = rec.get("options")
    if not isinstance(opts, list) or not opts or not all(isinstance(o, dict) and o.get("label") for o in opts):
        p.append(f"{rid}: options must be a list of objects with a label")
        opts = []
    if unclosed_fence(rec.get("context")):
        p.append(f"{rid}: context: a ``` code block is never closed")
    ex = rec.get("explain")
    if ex is None:
        return p
    if not isinstance(ex, dict):
        return p + [f"{rid}: explain must be an object"]
    if unclosed_fence(ex.get("summary")):
        p.append(f"{rid}: explain.summary: a ``` code block is never closed")
    for i, v in enumerate(ex.get("visuals") or []):
        p += visual_problems(v, f"{rid}: explain.visuals[{i}]")
    eo = ex.get("options") or []
    if not isinstance(eo, list) or len(eo) > len(opts):
        p.append(f"{rid}: explain.options must be a list, one entry per option at most")
        eo = []
    for i, o in enumerate(eo):
        if not isinstance(o, dict):
            p.append(f"{rid}: explain.options[{i}] must be an object"); continue
        for k in ("detail", "changes", "rules_out"):
            if unclosed_fence(o.get(k)):
                p.append(f"{rid}: explain.options[{i}].{k}: a ``` code block is never closed")
        for j, v in enumerate(o.get("visuals") or []):
            p += visual_problems(v, f"{rid}: explain.options[{i}].visuals[{j}]")
    for i, l in enumerate(ex.get("links") or []):
        if not (isinstance(l, dict) and re.match(r"https?://", str(l.get("href", "")))):
            p.append(f"{rid}: explain.links[{i}] needs an http(s) href")
    return p


def repo_root() -> Path:
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True)
        return Path(out.stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        return Path.cwd()


def find_file(rel: str, rec: dict, repo: Path) -> Path | None:
    p = Path(rel)
    for c in ([p] if p.is_absolute() else [repo / p, Path(rec.get("_dir", ".")) / p]):
        if c.is_file():
            return c
    return None


def load_theme(path: Path | None, repo: Path) -> dict:
    theme = json.loads(json.dumps(DEFAULT_THEME))
    src = path or (repo / ".claude" / "explainer-theme.json")
    if not src.is_file():
        return theme
    mine = json.loads(src.read_text(encoding="utf-8"))
    theme["name"] = mine.get("name", theme["name"])
    for k in ("fonts", "light", "dark"):
        if isinstance(mine.get(k), dict):
            theme[k].update({a: str(b) for a, b in mine[k].items() if a in theme[k]})
    if isinstance(mine.get("fonts"), dict) and "css" in mine["fonts"]:
        theme["fonts"]["css"] = str(mine["fonts"]["css"] or "")
    return theme


# ---------------------------------------------------------------- text

def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def inline(s: str) -> str:
    codes: list[str] = []

    def keep(m):
        codes.append(f"<code>{m.group(1)}</code>")
        return f"\x00{len(codes) - 1}\x00"
    s = re.sub(r"`([^`]+)`", keep, esc(s))
    s = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r'<a href="\2">\1</a>', s)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], s)


FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w.+#-]*)\s*$")
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def cells(line: str) -> list[str]:
    """A pipe-table row's cells: outer pipes dropped, split on | that is not escaped as \\|."""
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def md_table(rows: list[str]) -> str:
    head, rule, body = cells(rows[0]), cells(rows[1]), [cells(r) for r in rows[2:]]
    align = ["center" if c.startswith(":") and c.endswith(":") else "right" if c.endswith(":") else ""
             for c in rule]
    align += [""] * (len(head) - len(align))

    def row(cs: list[str], tag: str) -> str:
        cs = (cs + [""] * len(head))[:len(head)]
        styles = [f' style="text-align:{a}"' if a else "" for a in align]
        return "<tr>" + "".join(f"<{tag}{st}>{inline(c)}</{tag}>" for c, st in zip(cs, styles)) + "</tr>"
    return (f'<div class="mdtable"><table><thead>{row(head, "th")}</thead>'
            f'<tbody>{"".join(row(r, "td") for r in body)}</tbody></table></div>')


def md_code(text: str, lang: str, pg=None) -> str:
    """A fenced block, laid out like a code excerpt (line numbers, Copy, highlighting)."""
    if pg is not None:
        pg.uses_code = True
    cls = f' class="language-{esc(lang.lower())}"' if lang else ' class="nohighlight"'
    gutter = "\n".join(str(n) for n in range(1, max(1, len(text.splitlines())) + 1))
    return (f'<div class="code md-code"><div class="codehead"><span>{esc(lang or "code")}</span>'
            f'<button type="button" class="copy">Copy</button></div><pre><span class="gut" aria-hidden="true">'
            f'{gutter}</span><code{cls}>{esc(text)}</code></pre></div>')


def unclosed_fence(text) -> bool:
    if isinstance(text, list):
        text = "\n".join(map(str, text))
    open_ = None
    for line in str(text or "").splitlines():
        m = FENCE.match(line)
        if m and open_ is None:
            open_ = m.group(1)
        elif m and not m.group(2) and m.group(1)[0] == open_[0] and len(m.group(1)) >= len(open_):
            open_ = None
    return open_ is not None


def md(text, pg=None) -> str:
    """Paragraphs, '- ' and '1. ' lists, `code`, **bold**, *italic*, [links](https://...), pipe tables
    (a header row, then | --- | --- |) and fenced code blocks (```yaml ... ```); everything else
    is text."""
    if isinstance(text, list):
        text = "\n".join(map(str, text))
    lines = str(text or "").strip().splitlines()
    out, block = [], []

    def flush():
        if not block:
            return
        if all(re.match(r"\s*[-*] ", l) for l in block):
            out.append("<ul>" + "".join(f"<li>{inline(re.sub(r'^\s*[-*] ', '', l))}</li>" for l in block) + "</ul>")
        elif re.match(r"\s*\d+[.)] ", block[0]) and all(re.match(r"\s*(\d+[.)]|[-*]) ", l) for l in block):
            # A numbered list (its sub-items, if any, become items of their own).
            out.append("<ol>" + "".join(f"<li>{inline(re.sub(r'^\s*(\d+[.)]|[-*]) ', '', l))}</li>" for l in block) + "</ol>")
        else:
            out.append("<p>" + "<br>".join(inline(l) for l in block) + "</p>")
        block.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        fence = FENCE.match(line)
        if fence:
            flush()
            mark, body, i = fence.group(1), [], i + 1
            while i < len(lines):
                close = FENCE.match(lines[i])
                if close and not close.group(2) and close.group(1)[0] == mark[0] and len(close.group(1)) >= len(mark):
                    i += 1
                    break
                body.append(lines[i])
                i += 1
            out.append(md_code("\n".join(body), fence.group(2), pg))
            continue
        if line.lstrip().startswith("|") and i + 1 < len(lines) and TABLE_RULE.match(lines[i + 1]) \
                and "|" in lines[i + 1]:
            flush()
            rows = [line, lines[i + 1]]
            i += 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append(md_table(rows))
            continue
        if line.strip():
            block.append(line)
        else:
            flush()
        i += 1
    flush()
    return "".join(out)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", str(s).lower()).strip("-") or "q"


MERMAID_KEEP = ("%%", "classDef ", "style ", "linkStyle ", "click ", "class ")
MERMAID_PAIRS = {"[": "]", "(": ")", "{": "}"}


def mermaid_safe(src: str) -> str:
    """Mermaid ends a statement at `;`, so a semicolon in a label (`A[load; save]`, an edge's
    `|a; b|`, a quoted label, or the text after a `:` in a sequence message, note or erDiagram
    relation) breaks the whole diagram. Each such one becomes Mermaid's `#59;`; a `;` that ends
    a statement, one between statements (`A-->B; B-->C`) and entity codes already there are
    kept. Style lines and comments are left as they are."""
    out = []
    for line in str(src or "").splitlines():
        if line.strip().startswith(MERMAID_KEEP):
            out.append(line)
            continue
        end = re.search(r";\s*$", line)
        body, tail = (line[:end.start()], line[end.start():]) if end and not re.search(r"#\w+;\s*$", line) else (line, "")
        res, stack, quote, pipe, text, i = [], [], False, False, False, 0
        while i < len(body):
            ent = re.match(r"#\w+;", body[i:])
            if ent:
                res.append(ent.group(0)); i += len(ent.group(0)); continue
            c = body[i]
            if c == ";" and (stack or quote or pipe or text):
                res.append("#59;"); i += 1; continue
            if c == '"':
                quote = not quote
            elif not quote:
                if c in MERMAID_PAIRS:
                    stack.append(MERMAID_PAIRS[c])
                elif stack and c == stack[-1]:
                    stack.pop()
                elif c == "|" and not stack:
                    pipe = not pipe
                elif c == ":" and not stack and not pipe and body[i + 1:i + 2] != ":" and body[i - 1:i] != ":":
                    text = True
            res.append(c); i += 1
        out.append("".join(res) + tail)
    return "\n".join(out)


def safe_svg(svg: str) -> str:
    svg = re.sub(r"(?is)<(script|foreignObject)\b.*?</\1\s*>", "", svg)
    svg = re.sub(r"(?i)\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", svg)
    return re.sub(r"(?i)(href\s*=\s*[\"'])\s*javascript:[^\"']*", r"\1#", svg)


# ---------------------------------------------------------------- visuals

class Page:
    def __init__(self, repo: Path):
        self.repo, self.n, self.uses_mermaid, self.uses_code, self.warnings = repo, 0, False, False, []

    def visual(self, v: dict, rec: dict) -> str:
        self.n += 1
        k, cap = v["kind"], v.get("caption") or ""
        title = f'<h4>{esc(v["title"])}</h4>' if v.get("title") else ""
        if k == "mermaid":
            self.uses_mermaid = True
            src = mermaid_safe(v["source"])
            if src != str(v["source"]):
                self.warnings.append(f"mermaid: ';' in a label escaped as #59; in {v.get('title') or cap or 'diagram ' + str(self.n)}")
            body = (f'<div class="mmd" id="mmd{self.n}" role="img" aria-label="{esc(cap or v.get("title") or "diagram")}">'
                    f'<pre class="mmd-src">{esc(src)}</pre></div>')
        elif k == "svg":
            body = f'<div class="svg">{safe_svg(str(v["svg"]))}</div>'
        elif k == "image":
            f = find_file(str(v["path"]), rec, self.repo)
            if not f:
                self.warnings.append(f"image not found: {v['path']}")
                body = f'<p class="missing">Picture not found: <code>{esc(v["path"])}</code></p>'
            elif f.stat().st_size > MAX_IMAGE:
                self.warnings.append(f"image over 3 MB left out: {v['path']}")
                body = f'<p class="missing">Picture too large to embed: <code>{esc(v["path"])}</code></p>'
            else:
                data = base64.b64encode(f.read_bytes()).decode("ascii")
                body = (f'<img loading="lazy" src="data:{IMAGE_TYPES[f.suffix.lower()]};base64,{data}" '
                        f'alt="{esc(cap or f.name)}">')
        else:
            body = self.code(v, rec)
        figcap = f"<figcaption>{inline(cap)}</figcaption>" if cap else ""
        return f'<figure class="v v-{k}">{title}{body}{figcap}</figure>'

    def code(self, v: dict, rec: dict) -> str:
        self.uses_code = True
        path, lines, text = v.get("path"), str(v.get("lines") or ""), v.get("code")
        start = 1
        if text is None and path:
            f = find_file(str(path), rec, self.repo)
            if not f:
                self.warnings.append(f"code file not found: {path}")
                return f'<p class="missing">File not found: <code>{esc(path)}</code></p>'
            all_lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            a, _, b = lines.partition("-")
            start = int(a) if a else 1
            end = int(b) if b else (int(a) if a else len(all_lines))
            text = "\n".join(all_lines[start - 1:end])
        elif lines:
            start = int(lines.split("-")[0])
        lang = v.get("lang") or LANGS.get(Path(str(path or "")).suffix.lower(), "")
        if v.get("diff"):
            lang = "diff"
        head = ""
        if path:
            where = f"{path}:{lines.replace('-', '–')}" if lines else str(path)
            head = f'<div class="codehead"><span>{esc(where)}</span><button type="button" class="copy">Copy</button></div>'
        else:
            head = '<div class="codehead"><span>excerpt</span><button type="button" class="copy">Copy</button></div>'
        cls = f' class="language-{esc(lang)}"' if lang else ' class="nohighlight"'
        count = max(1, len(str(text).splitlines()))
        gutter = "\n".join(str(n) for n in range(start, start + count))
        return (f'<div class="code">{head}<pre><span class="gut" aria-hidden="true">{gutter}</span>'
                f'<code{cls}>{esc(text)}</code></pre></div>')


# ---------------------------------------------------------------- page

def option_blocks(rec: dict, pg: Page) -> str:
    detail = (rec.get("explain") or {}).get("options") or []
    out = []
    for i, o in enumerate(rec["options"]):
        d = detail[i] if i < len(detail) and isinstance(detail[i], dict) else {}
        key = "abcd"[i] if i < 4 else str(i + 1)
        tag = '<span class="tag">Recommended</span>' if o.get("recommended") else ""
        rows = []
        if o.get("pros"):
            rows.append(f'<li class="pro"><span aria-hidden="true">+</span>{inline(o["pros"])}</li>')
        if o.get("cons"):
            rows.append(f'<li class="con"><span aria-hidden="true">−</span>{inline(o["cons"])}</li>')
        more = ""
        if d.get("detail"):
            more += md(d["detail"], pg)
        if d.get("changes"):
            more += f'<h5>What changes</h5>{md(d["changes"], pg)}'
        if d.get("rules_out"):
            more += f'<h5>What it rules out</h5>{md(d["rules_out"], pg)}'
        more += "".join(pg.visual(v, rec) for v in d.get("visuals") or [])
        out.append(f'<article class="opt{" rec" if o.get("recommended") else ""}">'
                   f'<header><span class="key">{key}</span><h3>{esc(o["label"])}</h3>{tag}</header>'
                   f'<ul class="pc">{"".join(rows)}</ul>{more}</article>')
    return "".join(out)


def question_section(rec: dict, pg: Page, idx: int) -> tuple[str, str, str]:
    rid = str(rec.get("id") or f"Q{idx + 1}")
    sid = "q-" + slug(rid)
    ex = rec.get("explain") or {}
    meta = [f'<span class="id">{esc(rid)}</span>']
    if rec.get("issue"):
        meta.append(f'<span>#{esc(rec["issue"])}</span>')
    if rec.get("class"):
        meta.append(f'<span>{esc(str(rec["class"]).replace("_", " "))}</span>')
    ctx = rec.get("context")
    ctx_html = md(ctx, pg) if ctx else ""
    visuals = "".join(pg.visual(v, rec) for v in ex.get("visuals") or [])
    links = "".join(f'<li><a href="{esc(l["href"])}">{esc(l.get("label") or l["href"])}</a></li>'
                    for l in ex.get("links") or [])
    facts = []
    if rec.get("reversing"):
        facts.append(f'<div><dt>If you don\'t mind</dt><dd>{inline(rec["reversing"])}</dd></div>')
    if rec.get("holds"):
        facts.append(f'<div><dt>Holds</dt><dd>{inline(rec["holds"])}</dd></div>')
    body = (f'<section class="q" id="{sid}" data-tab="{sid}" hidden>'
            f'<div class="meta">{"".join(meta)}</div>'
            f'<h2>{esc(rec["question"])}</h2>'
            f'<div class="lede">{ctx_html}</div>'
            + (f'<div class="explain">{md(ex["summary"], pg)}</div>' if ex.get("summary") else "")
            + (f'<div class="visuals">{visuals}</div>' if visuals else "")
            + f'<h3 class="sub">The options</h3><div class="opts">{option_blocks(rec, pg)}</div>'
            + (f'<dl class="facts">{"".join(facts)}</dl>' if facts else "")
            + (f'<h3 class="sub">Read more</h3><ul class="links">{links}</ul>' if links else "")
            + "</section>")
    picks = "".join(
        f'<button type="button" class="pick" data-o="{"abcd"[i] if i < 4 else i + 1}" data-label="{esc(o["label"])}" aria-pressed="false">'
        f'<span class="key">{"abcd"[i] if i < 4 else i + 1}</span>{esc(o["label"])}</button>'
        for i, o in enumerate(rec["options"]))
    answer = (f'<div class="ans" data-q="{esc(rid)}" data-key="{esc(slug(rid))}" hidden>'
              f'<h3 class="sub">Your answer</h3><div class="picks">{picks}</div>'
              f'<label class="own">Or in your own words<textarea rows="2" maxlength="2000"></textarea></label>'
              f'<div class="row"><button type="button" class="save">Save answer</button><p class="status" role="status"></p></div></div>')
    body = body.replace("</section>", answer + "</section>") if rec.get("id") else body
    recd = next((o["label"] for o in rec["options"] if o.get("recommended")), "")
    row = (f'<tr><td><a href="#{sid}">{esc(rid)}</a></td><td>{esc(rec["question"])}</td>'
           f'<td>{esc(recd)}</td><td>{inline(rec.get("holds", ""))}</td></tr>')
    tab = f'<a class="tab" href="#{sid}" data-for="{sid}">{esc(rec.get("header") or rid)}</a>'
    return body, row, tab


def theme_css(t: dict) -> str:
    def block(c):
        return ";".join(f"--{k.replace('_', '-')}:{v}" for k, v in c.items())
    f = t["fonts"]
    return (f":root{{color-scheme:light;{block(t['light'])};--font:{f['body']};--mono:{f['mono']}}}"
            f"@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{color-scheme:dark;{block(t['dark'])}}}}}"
            f":root[data-theme=dark]{{color-scheme:dark;{block(t['dark'])}}}")


CSS = """
/* VOICE: a calm decision brief: what is being decided, shown, then the choices side by side.
   IDEA: an engineering review packet, one tabbed sheet per decision.
   PICTURE: each question's own diagram or screenshot, full width, under the question.
   COLOUR and TYPE: the project's theme tokens; accent only for the recommended option.
   LAYOUT: sticky title and tabs; one reading column; options as a grid of cards. */
*{box-sizing:border-box;min-width:0}
html{scroll-padding-top:120px}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 var(--font);overflow-x:clip}
a{color:var(--support)}
code{font-family:var(--mono);font-size:.88em;background:var(--code-bg);padding:.1em .35em;border-radius:4px;overflow-wrap:anywhere}
.top{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--border)}
.top .in{max-width:1080px;margin:0 auto;padding:18px max(4vw,16px) 0}
.top h1{margin:0;font-size:clamp(22px,3vw,30px);line-height:1.15;font-weight:650;text-wrap:balance}
.top p{margin:4px 0 0;color:var(--muted);font-size:14px}
nav{display:flex;gap:4px;overflow-x:auto;margin-top:14px;scrollbar-width:thin}
.tab{flex:none;padding:10px 14px;border-radius:8px 8px 0 0;color:var(--muted);text-decoration:none;font-weight:550;font-size:15px;border-bottom:2px solid transparent;min-height:44px;display:flex;align-items:center}
.tab:hover{color:var(--ink)}
.tab[aria-current=page]{color:var(--ink);border-bottom-color:var(--accent)}
.tab:focus-visible,button:focus-visible,a:focus-visible{outline:2px solid var(--support);outline-offset:2px}
main{max-width:1080px;margin:0 auto;padding:clamp(20px,3vw,40px) max(4vw,16px) 64px}
.meta{display:flex;flex-wrap:wrap;gap:8px;font-size:13px;color:var(--muted)}
.meta span{border:1px solid var(--border);border-radius:999px;padding:2px 10px}
.meta .id{color:var(--ink);font-weight:600}
h2{font-size:clamp(24px,3.2vw,34px);line-height:1.15;margin:14px 0 10px;text-wrap:balance;max-width:28em}
.lede{font-size:17px;max-width:44em}
.explain{max-width:44em;margin-top:8px}
.lede p,.explain p{margin:.5em 0}
.visuals{display:grid;gap:18px;margin:26px 0}
figure{margin:0;background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:16px;overflow:hidden}
figure h4{margin:0 0 10px;font-size:15px}
figcaption{margin-top:10px;color:var(--muted);font-size:14px}
figure img{display:block;max-width:100%;max-height:70vh;width:auto;height:auto;margin:0 auto;border-radius:6px;cursor:zoom-in}
figure img.full{max-height:none;cursor:zoom-out}
.mmd,.svg{overflow-x:auto;text-align:center}
.mmd svg,.svg svg{max-width:100%;height:auto}
.mmd-src{text-align:left;white-space:pre-wrap;font-family:var(--mono);font-size:13px;color:var(--muted)}
.code{border:1px solid var(--border);border-radius:8px;overflow:hidden;background:var(--code-bg);text-align:left}
.codehead{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:6px 10px;border-bottom:1px solid var(--border);font:13px var(--mono);color:var(--muted)}
.codehead span{overflow-wrap:anywhere}
.copy{font:13px var(--font);background:var(--surface);color:var(--ink);border:1px solid var(--border);border-radius:6px;padding:6px 12px;min-height:32px;cursor:pointer}
.code pre{margin:0;overflow-x:auto;padding:12px 0;font:13px/1.55 var(--mono);display:grid;grid-template-columns:auto minmax(max-content,1fr)}
.code .gut{white-space:pre;text-align:right;padding:0 12px 0 14px;color:var(--muted);opacity:.65;user-select:none;border-right:1px solid var(--border);margin-right:12px}
.code pre code{background:none;padding:0 14px 0 0;white-space:pre;display:block;font-size:inherit;line-height:inherit}
.hljs-addition{background:color-mix(in srgb,var(--good) 16%,transparent)}
.hljs-deletion{background:color-mix(in srgb,var(--bad) 16%,transparent)}
.hljs-keyword,.hljs-built_in,.hljs-type{color:var(--support)}
.hljs-string,.hljs-attr{color:var(--good)}
.hljs-number,.hljs-literal{color:var(--accent)}
.hljs-comment{color:var(--muted);font-style:italic}
.hljs-title,.hljs-function{font-weight:600}
.sub{font-size:13px;font-weight:600;letter-spacing:.02em;color:var(--muted);margin:34px 0 12px}
.opts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:14px;align-items:start}
.opt{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:16px 18px}
.opt.rec{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
.opt header{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.opt h3{margin:0;font-size:18px;line-height:1.25}
.key{display:inline-grid;place-items:center;width:26px;height:26px;border-radius:50%;border:1px solid var(--border);font-weight:600;font-size:14px;flex:none}
.opt.rec .key{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
.tag{font-size:12px;font-weight:600;color:var(--accent);border:1px solid var(--accent);border-radius:999px;padding:1px 8px}
.pc{list-style:none;padding:0;margin:12px 0 0;display:grid;gap:6px}
.pc li{display:grid;grid-template-columns:18px 1fr;gap:6px}
.pc .pro span{color:var(--good);font-weight:700}.pc .con span{color:var(--bad);font-weight:700}
.opt h5{margin:14px 0 4px;font-size:14px}
.opt p,.opt ul{margin:.4em 0}
.opt figure{margin-top:12px;padding:12px}
.facts{display:grid;gap:10px;margin:28px 0 0;max-width:44em}
.facts div{display:grid;grid-template-columns:minmax(0,10em) 1fr;gap:12px;border-top:1px solid var(--border);padding-top:10px}
.facts dt{color:var(--muted);font-size:14px}.facts dd{margin:0}
.links{padding-left:1.2em}
table{width:100%;border-collapse:collapse;font-size:15px;margin-top:8px}
.mdtable{overflow-x:auto;margin:.75em 0}.mdtable table{margin:0;font-size:14px}
.mdtable th,.mdtable td{padding:8px 12px;border:1px solid var(--border)}.mdtable th{background:var(--code-bg);color:var(--ink)}
.md-code{margin:.75em 0}
th,td{text-align:left;vertical-align:top;padding:10px 12px 10px 0;border-bottom:1px solid var(--border)}
th{font-size:13px;color:var(--muted);font-weight:600}
.answer{margin-top:28px;background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px 18px;max-width:44em}
.answer p{margin:.3em 0}
.missing{color:var(--bad)}
.ans{margin-top:30px;background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:4px 18px 16px;max-width:44em}
.ans .sub{margin-top:14px}
.picks{display:flex;flex-wrap:wrap;gap:8px}
.pick{display:flex;align-items:center;gap:8px;min-height:44px;padding:8px 14px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--ink);font:500 15px var(--font);cursor:pointer;text-align:left}
.pick[aria-pressed=true]{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
.pick[aria-pressed=true] .key{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}
.own{display:grid;gap:6px;margin-top:14px;font-size:14px;color:var(--muted)}
.own textarea{font:16px/1.5 var(--font);color:var(--ink);background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 10px;resize:vertical}
.ans .row{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin-top:12px}
.save{min-height:44px;padding:8px 18px;border-radius:10px;border:0;background:var(--accent);color:var(--accent-ink);font:600 15px var(--font);cursor:pointer}
.save:disabled{opacity:.55;cursor:default}
.status{margin:0;font-size:14px;color:var(--muted)}
.decided{margin-top:34px}
.decided h2{font-size:clamp(20px,2.4vw,26px);margin:0 0 6px}
.tally{margin:0 0 12px;color:var(--muted);font-size:14px}
.dlist{list-style:none;padding:0;margin:0;display:grid;gap:10px;max-width:56em}
.dlist li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 16px;padding:12px 16px;background:var(--surface);border:1px solid var(--border);border-left:3px solid var(--border);border-radius:10px}
.dlist li.yes{border-left-color:var(--good)}
.dlist .dq{font-size:14px;color:var(--muted)}.dlist .dq a{color:inherit}
.dlist .da{grid-column:1;font-weight:600}
.dlist .dw{grid-column:2;grid-row:1 / span 2;align-self:center;font-size:13px;color:var(--muted);text-align:right;white-space:nowrap}
.dlist li.no .da{font-weight:400;color:var(--muted)}
@media(max-width:600px){.dlist li{grid-template-columns:1fr}.dlist .dw{grid-column:1;grid-row:auto;text-align:left;white-space:normal}}
.tab.done::after{content:"";width:7px;height:7px;border-radius:50%;background:var(--good);margin-left:8px}
footer{max-width:1080px;margin:0 auto;padding:0 max(4vw,16px) 40px;color:var(--muted);font-size:13px}
@media(max-width:600px){.facts div{grid-template-columns:1fr;gap:2px}
table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px}.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:8.5em}.stack td::before{content:attr(data-l);float:inline-start;width:8em;margin-inline-start:-8.5em;color:var(--muted)}}
@media(prefers-reduced-motion:no-preference){.q{animation:in .18s ease-out}@keyframes in{from{opacity:0;transform:translateY(4px)}}}
"""

SCRIPT = r"""
{
  const tabs=[...document.querySelectorAll('.tab')], secs=[...document.querySelectorAll('[data-tab]')];
  const show=()=>{const want=(location.hash||'#overview').slice(1);const id=secs.some(s=>s.id===want)?want:'overview';
    secs.forEach(s=>s.hidden=s.id!==id);tabs.forEach(t=>t.toggleAttribute('aria-current',t.dataset.for===id));
    window.scrollTo(0,0);drawAll();};
  addEventListener('hashchange',show);
  for(const td of document.querySelectorAll('.stack td')){let i=0,p=td;while(p=p.previousElementSibling)i++;td.dataset.l=td.closest('table').rows[0].cells[i]?.textContent||''}
  if(window.hljs)for(const c of document.querySelectorAll('.code code:not(.nohighlight)')){try{hljs.highlightElement(c)}catch(e){}}
  for(const im of document.querySelectorAll('figure img'))im.addEventListener('click',()=>im.classList.toggle('full'));
  for(const b of document.querySelectorAll('.copy'))b.addEventListener('click',async()=>{const t=b.closest('.code').querySelector('code').innerText;
    try{await navigator.clipboard.writeText(t);b.textContent='Copied'}catch(e){b.textContent='Select and copy'}setTimeout(()=>b.textContent='Copy',1600)});
  let n=0;const v=k=>getComputedStyle(document.documentElement).getPropertyValue('--'+k).trim();
  const drawAll=async()=>{if(!window.mermaid)return;try{await document.fonts.ready}catch(e){}
    mermaid.initialize({startOnLoad:false,securityLevel:'strict',theme:'base',fontFamily:v('font'),
      themeVariables:{background:v('surface'),primaryColor:v('surface'),primaryTextColor:v('ink'),primaryBorderColor:v('support'),
        secondaryColor:v('code-bg'),tertiaryColor:v('bg'),lineColor:v('muted'),textColor:v('ink'),noteBkgColor:v('code-bg'),
        noteTextColor:v('ink'),actorBkg:v('surface'),actorBorder:v('support'),signalColor:v('ink'),signalTextColor:v('ink'),
        attributeBackgroundColorOdd:v('surface'),attributeBackgroundColorEven:v('code-bg'),edgeLabelBackground:v('surface'),
        clusterBkg:v('code-bg'),clusterBorder:v('border'),fontFamily:v('font')}});
    for(const d of document.querySelectorAll('.mmd')){if(d.closest('[hidden]'))continue;const src=d.dataset.src||(d.dataset.src=d.querySelector('.mmd-src')?.textContent||'');
      try{const {svg}=await mermaid.render('m'+(++n),src);d.innerHTML=svg}catch(e){d.innerHTML='<pre class="mmd-src"></pre>';d.firstChild.textContent=src}}};
  new MutationObserver(drawAll).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change',drawAll);
  show();
  const panels=[...document.querySelectorAll('.ans')];
  const fmt=t=>{try{return new Date(t).toLocaleString([], {dateStyle:'medium',timeStyle:'short'})}catch(e){return ''}};
  const saved={};
  const summary=()=>{const box=document.querySelector('.decided');if(!box)return;box.hidden=false;
    const list=box.querySelector('.dlist');list.textContent='';let n=0,rec=0;
    for(const w of panels){const d=saved[w.dataset.key];const li=document.createElement('li');li.className=d?'yes':'no';
      const q=document.createElement('span');q.className='dq';const a=document.createElement('a');a.href='#q-'+w.dataset.key;
      a.textContent=w.dataset.q+' · '+(document.querySelector('#q-'+w.dataset.key+' h2')?.textContent||'');q.append(a);
      const ans=document.createElement('span');ans.className='da';
      ans.textContent=d?(d.option?d.option+') '+(d.label||''):'“'+(d.text||'')+'”'):'Not answered yet';
      const when=document.createElement('span');when.className='dw';
      if(d){n++;if(d.recorded_at)rec++;when.textContent=(d.recorded_at?'Recorded':'Saved')+' '+fmt(d.recorded_at||d.at);}
      li.append(q,ans,when);list.append(li);}
    box.querySelector('.tally').textContent=n+' of '+panels.length+' answered'+(n?' · '+rec+' recorded by the session':'');};
  const paint=(w,d)=>{saved[w.dataset.key]=d;summary();for(const b of w.querySelectorAll('.pick'))b.setAttribute('aria-pressed',String(b.dataset.o===d.option));
    if(!d.option)w.querySelector('textarea').value=d.text||'';
    const tab=document.querySelector('.tab[data-for="q-'+w.dataset.key+'"]');if(tab)tab.classList.add('done');
    w.querySelector('.status').textContent=(d.option?'Your answer: '+d.option+') '+(d.label||''):'Your answer, in your words')+' · saved '+fmt(d.at)
      +(d.recorded_at?' · recorded by the session':' · the session records it at its next check');};
  const answering=async()=>{
    if(!panels.length||typeof claude==='undefined'||!claude.use)return;
    let db=null,user=null;try{[db,user]=await Promise.all([claude.use('db'),claude.use('user')])}catch(e){return}
    if(!db||!user)return;
    let owner=false;try{owner=(await user.isOwner())??false}catch(e){}
    const how=document.querySelector('.answer');
    if(!owner){if(how)how.insertAdjacentHTML('beforeend','<p>Only the project’s owner can answer on this page.</p>');return}
    let me='';try{me=await user.id()}catch(e){}
    if(how){how.textContent='';how.insertAdjacentHTML('beforeend','<p><strong>Answer here:</strong> each question’s tab ends with its own answer, and what you save shows under Your decisions. The session records it at its next check, or at once if you tell it you answered on the page.</p><p>Or answer where you were asked: the dialog in the session, or a reply on the issue.</p>')}
    const col=db.collection('answers');
    summary();
    for(const w of panels){w.hidden=false;let pick=null;const ta=w.querySelector('textarea'),save=w.querySelector('.save'),st=w.querySelector('.status');
      for(const b of w.querySelectorAll('.pick'))b.addEventListener('click',()=>{pick=b.dataset.o===pick?null:b.dataset.o;
        for(const x of w.querySelectorAll('.pick'))x.setAttribute('aria-pressed',String(x.dataset.o===pick));});
      save.addEventListener('click',async()=>{const text=ta.value.trim();if(!pick&&!text){st.textContent='Choose an option, or write your answer.';return}
        const b=pick?w.querySelector('.pick[data-o="'+pick+'"]'):null;
        const doc={id:w.dataset.q,option:pick,label:b?b.dataset.label:'',text:text,by:me,at:new Date().toISOString()};
        save.disabled=true;st.textContent='Saving…';
        try{await col.doc(w.dataset.key).set(doc);paint(w,doc)}catch(e){st.textContent='Not saved: '+(e&&e.message||'refused')+'. Answer where you were asked instead.'}
        save.disabled=false;});}
    try{col.onSnapshot(s=>{for(const d of s.docs){const w=panels.find(p=>p.dataset.key===d.id);if(w)paint(w,d.data())}},()=>{})}catch(e){}
  };
  answering();
}
"""


def render_page(items: list[dict], title: str, theme: dict, repo: Path) -> tuple[str, list[str]]:
    pg = Page(repo)
    secs, rows, tabs = [], [], []
    for i, rec in enumerate(items):
        s, r, t = question_section(rec, pg, i)
        secs.append(s); rows.append(r); tabs.append(t)
    issues = sorted({str(r["issue"]) for r in items if r.get("issue")})
    sub = f"{len(items)} question{'s' if len(items) != 1 else ''}"
    if issues:
        sub += " · " + ", ".join(f"#{i}" for i in issues)
    sub += f" · {dt.date.today().isoformat()}"
    ids = [str(r.get("id") or "") for r in items if r.get("id")]
    how = ("<p>Answer where you were asked: the dialog in the session, or "
           + (f"<code>/deliver answer {esc(ids[0])} a</code> (the option's letter, or your own words), " if ids else "")
           + "or a reply on the issue. This page only explains; nothing here is recorded.</p>")
    overview = (f'<section id="overview" data-tab="overview" hidden><h2>What needs your decision</h2>'
                f'<table class="stack"><thead><tr><th>Id</th><th>Question</th><th>Recommended</th><th>Holds</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table>'
                f'<div class="decided" hidden><h2>Your decisions</h2><p class="tally"></p><ol class="dlist"></ol></div>'
                f'<div class="answer">{how}</div></section>')
    fonts = theme["fonts"].get("css") or ""
    head_links = (f'<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="{esc(fonts)}">'
                  if fonts.startswith("https://fonts.googleapis.com/") else "")
    libs = ""
    if pg.uses_code:
        libs += f'<script src="{HLJS}"></script>'
    if pg.uses_mermaid:
        libs += f'<script src="{MERMAID}"></script>'
    search = ("A tabbed page explaining the decisions an owner is asked to make on a software project: "
              "for each question, the context, diagrams, screenshots and code excerpts, and the options side by side "
              "with what each gains, costs and changes. A decision brief, like an architecture review packet.")
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="claude:search" content="{esc(search)}">
{head_links}<style>{theme_css(theme)}{CSS}</style></head><body>
<header class="top"><div class="in"><h1>{esc(title)}</h1><p>{esc(sub)}</p>
<nav aria-label="Questions"><a class="tab" href="#overview" data-for="overview">Overview</a>{"".join(tabs)}</nav></div></header>
<main>{overview}{"".join(secs)}</main>
<footer>Rendered from the question records by ai-sdlc's explain.py. The records are the source; answer where you were asked.</footer>
{libs}<script>{SCRIPT}</script></body></html>
"""
    return doc, pg.warnings


# ---------------------------------------------------------------- commands

def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # redirected output on Windows is not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="explain.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("files", nargs="+", type=Path)
    p = sub.add_parser("page"); p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--out", required=True, type=Path); p.add_argument("--title", default="")
    p.add_argument("--theme", type=Path); p.add_argument("--repo", type=Path)
    l = sub.add_parser("link"); l.add_argument("files", nargs="+", type=Path); l.add_argument("--url", required=True)
    l.add_argument("--slug", default="", help="the artifact's slug, so sessions can read answers given on the page")
    for s in (p, l):
        s.add_argument("--only", action="store_true",
                       help="just these files, not the other open questions in their questions/ folder")
    sub.add_parser("declaration")
    a = ap.parse_args(argv)

    if a.cmd in ("page", "link"):
        a.files, added = the_round(a.files, a.only)
        if added:
            print(f"note: the round's other open questions are included: {', '.join(added)}", file=sys.stderr)

    if a.cmd == "declaration":
        print(json.dumps(DECLARATION))
        return 0
    if a.cmd == "link":
        if not re.match(r"https://", a.url):
            print("error: --url must be https", file=sys.stderr); return 1
        if a.slug and not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", a.slug):
            print("error: --slug must be the artifact's slug (a UUID)", file=sys.stderr); return 1
        for f in a.files:
            data = json.loads(f.read_text(encoding="utf-8"))
            for rec in data if isinstance(data, list) else [data]:
                rec.setdefault("explain", {})["page"] = a.url
                if a.slug:
                    rec["explain"]["slug"] = a.slug
            with open(f, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        print(f"linked {len(a.files)} file(s)")
        return 0

    items, bad = [], []
    for f in a.files:
        try:
            items += load_items(f)
        except (OSError, ValueError) as exc:
            bad.append(f"{f.name}: cannot read: {exc}")
    for rec in items:
        bad += problems(rec) if isinstance(rec, dict) else ["an item is not an object"]
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 1
    if a.cmd == "check":
        print(f"ok {len(items)} question(s)")
        return 0
    repo = (a.repo or repo_root()).resolve()
    title = a.title or ("Decision: " + items[0]["question"] if len(items) == 1 else "Decisions waiting on you")
    doc, warnings = render_page(items, title[:120], load_theme(a.theme, repo), repo)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(doc, encoding="utf-8", newline="\n")
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    print(a.out.resolve().as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main())
