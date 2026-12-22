#!/usr/bin/env python3
"""questions.py: owner questions as records, and every way of showing them.

An owner question is one JSON record, <root>/<n>/questions/<id>.json (layout:
reference/questions.md, "The record"). Lanes and the director write the record; this script
checks it and renders it, so run.md, inbox.md, the GitHub comment, the radio dialog, the
chat form and Bridge's inbox all show the same words. Models fill in fields; they never
re-type the question in their own prose.

  questions.py check FILE...                 validate; stamp `asked` and `status: open` if missing
  questions.py render FILE... --as md|inbox|github|ask|form [--without-page REASON]
      md      the question block for run.md's "Waiting on the owner"
      inbox   md headed for <root>/deliver/inbox.md, with how to answer
      github  the issue comment body ("Question for the owner (<id>)")
      ask     JSON rounds for AskUserQuestion: a list of {"questions": [...]} of at most 4
      form    an HTML form for show_widget (elicitation), one group per question
      ask, form and inbox refuse a plan_approval question until its plan page (the ticket page,
      run.sh plan-page) is published from the current brief.md, and carry its link; md does
      when it can; github never (the page is private).
      ask and form are what the owner is asked with, so they refuse a round whose explainer
      page is due (the repo's `explainer` setting, see page_due) but not yet linked into every
      record: make, publish and link the page first. --without-page REASON renders anyway (a
      session with no artifacts tools) and says so on stderr.
  questions.py open (--root DIR | --run-dir DIR) [--class C] [--not-class C] [--slice S]
      paths of open records, most held first, then oldest; --slice keeps the records of slice S
      and those with no slice
  questions.py answer FILE ANSWER [--source chat|bridge|github|lane|design] [--by owner]
      record the owner's answer in the record; "a", "2", an option's label or own words.
      Prints the answer in full words, for run.md and `run.sh decision … owner answered`.
  questions.py withdraw FILE --reason TEXT [--by WHO]
      close an open record nobody needs answered any more (its PR merged, the question went
      stale): status `withdrawn`, the reason in `history`. Refuses an answered record; a
      second withdraw changes nothing. --by defaults to "director".
  questions.py parse-form LINE [--root DIR]  a form reply line -> one "<id> <answer>" per line
  questions.py sync-run RUN_DIR              rewrite run.md's "## Waiting on the owner" from open records

Exit 1 with one line per problem when a record is invalid. Needs Python 3.9+.
"""
from __future__ import annotations

import argparse, datetime as dt, html, importlib.util, json, re, sys
from pathlib import Path

KEYS = "abcd"
ID_RE = re.compile(r"^[A-Z][A-Za-z]*-\d+-\d+$")
CLASS_RE = re.compile(r"^[a-z][a-z0-9_]*$")
STATUSES = ("open", "answered", "withdrawn")
SOURCES = ("chat", "bridge", "github", "lane", "design", "page")
MODES = ("auto", "always", "off")
# With explainer: auto, a round with one of these gets a page (reference/questions.md, "When").
PAGE_CLASSES = ("new_pattern", "new_dependency", "api_contract_or_migration", "security_or_permissions",
                "user_visible_behaviour_not_in_ac")
MAX = {"header": 12, "question": 200, "context_lines": 4, "context": 600, "label_words": 5,
       "label": 40, "line": 160}


def stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, text: str) -> None:
    """Write with LF endings on every platform (run.md is also read by bash and awk)."""
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def save(path: Path, rec: dict) -> None:
    write(path, json.dumps(rec, indent=2, ensure_ascii=False) + "\n")


def context_lines(rec: dict) -> list[str]:
    c = rec.get("context", "")
    lines = c if isinstance(c, list) else str(c).splitlines()
    return [l.strip() for l in lines if str(l).strip()]


def problems(rec: dict, path: Path | None = None) -> list[str]:
    """Everything wrong with a record, one line each (empty when it is valid)."""
    p: list[str] = []
    rid = rec.get("id", "")
    if not ID_RE.match(str(rid)):
        p.append(f"id '{rid}' must look like D-<n>-<k>")
    elif path is not None and path.stem != rid:
        p.append(f"file name {path.name} must be {rid}.json")
    if not isinstance(rec.get("issue"), int):
        p.append("issue must be the issue number (an integer)")
    if not CLASS_RE.match(str(rec.get("class", ""))):
        p.append("class must be a decision class from autonomy.yaml, plan_approval, merge_approval or budget")
    h = str(rec.get("header", "")).strip()
    if not h or len(h) > MAX["header"]:
        p.append(f"header must be 1-{MAX['header']} characters (the chip on the dialog)")
    q = str(rec.get("question", "")).strip()
    if not q.endswith("?") or len(q) > MAX["question"]:
        p.append(f"question must be one question ending in '?', at most {MAX['question']} characters")
    cl = context_lines(rec)
    if not cl:
        p.append("context is required: what exists today, what is open, why it matters now")
    elif len(cl) > MAX["context_lines"] or sum(len(l) for l in cl) > MAX["context"]:
        p.append(f"context must be at most {MAX['context_lines']} lines and {MAX['context']} characters")
    if not str(rec.get("holds", "")).strip():
        p.append("holds is required: what cannot proceed until this is answered")
    opts = rec.get("options")
    if not isinstance(opts, list) or not 2 <= len(opts) <= 4:
        p.append("options must be a list of 2 to 4 options")
        opts = []
    labels = set()
    for i, o in enumerate(opts):
        k = KEYS[i] if i < len(KEYS) else str(i)
        if not isinstance(o, dict):
            p.append(f"option {k} must be an object"); continue
        lab = str(o.get("label", "")).strip()
        if not lab or len(lab) > MAX["label"] or len(lab.split()) > MAX["label_words"]:
            p.append(f"option {k}: label must be 1-{MAX['label_words']} words, at most {MAX['label']} characters")
        if lab.lower() in labels:
            p.append(f"option {k}: label '{lab}' is used twice")
        labels.add(lab.lower())
        if "(recommended)" in lab.lower():
            p.append(f"option {k}: mark it with \"recommended\": true, not in the label")
        for f in ("pros", "cons"):
            v = str(o.get(f, "")).strip()
            if not v:
                p.append(f"option {k}: {f} is required (one line; what the owner gains / gives up)")
            elif len(v) > MAX["line"] or "\n" in v:
                p.append(f"option {k}: {f} must be one line of at most {MAX['line']} characters")
    rec_ix = [i for i, o in enumerate(opts) if isinstance(o, dict) and o.get("recommended") is True]
    if rec.get("class") != "merge_approval":
        if len(rec_ix) != 1:
            p.append("exactly one option must have \"recommended\": true")
        elif rec_ix[0] != 0:
            p.append("the recommended option must be the first (option a)")
    if rec.get("class") == "merge_approval" and not isinstance(rec.get("pr"), int):
        p.append("a merge_approval needs pr (the PR number)")
    if rec.get("status", "open") not in STATUSES:
        p.append(f"status must be one of {', '.join(STATUSES)}")
    if rec.get("status") == "answered" and not isinstance(rec.get("answer"), dict):
        p.append("an answered record needs answer {text, option, by, source, at}")
    return p + explain_problems(rec)


def explain_problems(rec: dict) -> list[str]:
    """The optional explain block (the explainer page), checked by explain.py's own rules."""
    if "explain" not in rec:
        return []
    spec = importlib.util.spec_from_file_location("explain", Path(__file__).with_name("explain.py"))
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    page = rec["explain"].get("page") if isinstance(rec["explain"], dict) else None
    extra = [] if page is None or re.match(r"https://", str(page)) else ["explain.page must be the page's https link"]
    return [x.split(": ", 1)[-1] for x in ex.problems(rec)] + extra


def page_of(rec: dict) -> str:
    ex = rec.get("explain")
    return str(ex.get("page") or "") if isinstance(ex, dict) else ""


def explainer_mode(start: Path | None = None) -> str:
    """The repo's `explainer` setting from .claude/implement.config.json, found from the
    current folder upwards (a lane's worktree has the same file); `auto` when unset."""
    here = (start or Path.cwd()).resolve()
    for d in (here, *here.parents):
        f = d / ".claude" / "implement.config.json"
        if f.is_file():
            try:
                v = json.loads(f.read_text(encoding="utf-8")).get("explainer", "auto")
            except (OSError, ValueError, AttributeError):
                return "auto"
            return v if v in MODES else "auto"
    return "auto"


def plan_of(rec: dict) -> str:
    """The plan page a plan_approval question is asked with (set by attach_plans)."""
    return str(rec.get("_plan") or "")


def attach_plans(pairs: list[tuple[Path, dict]]) -> list[str]:
    """Give each plan_approval record the link to the page that shows its whole plan (the run's
    ticket page, reference/ticket-page.md "The plan for approval"); return, per record whose page
    is missing or older than brief.md, what is wrong."""
    bad = []
    for f, rec in pairs:
        if rec.get("class") != "plan_approval":
            continue
        spec = importlib.util.spec_from_file_location("ticket", Path(__file__).with_name("ticket.py"))
        tk = importlib.util.module_from_spec(spec); spec.loader.exec_module(tk)
        url, problems = tk.plan_check(f.resolve().parent.parent)
        if url:
            rec["_plan"] = url
        else:
            bad.append(f"{rec['id']}: " + "; ".join(problems))
    return bad


def page_due(recs: list[dict], mode: str) -> bool:
    """Whether this round is asked with an explainer page. `always`: every round, whoever
    raised it. `auto`: a round with a question of a PAGE_CLASSES class, or one that carries an
    explain block (someone already judged it needs more than four lines)."""
    asked = [r for r in recs if r.get("class") != "merge_approval"]
    if mode == "off" or not asked:
        return False
    if mode == "always":
        return True
    return any(r.get("class") in PAGE_CLASSES or
               isinstance(r.get("explain"), dict) and any(k != "page" and k != "slug" for k in r["explain"])
               for r in asked)


def missing_page(recs: list[dict], mode: str) -> list[str]:
    """Ids in a round whose page is due but not linked into them (empty when all is well)."""
    if not page_due(recs, mode):
        return []
    return [r["id"] for r in recs if r.get("class") != "merge_approval" and not page_of(r)]


def option_key(i: int) -> str:
    return KEYS[i]


def holds_weight(rec: dict) -> int:
    h = str(rec.get("holds", "")).lower()
    return len(re.findall(r"lane", h)) * 100 + len(re.findall(r"#\d+", h))


# ---------- rendering ----------

def render_md(rec: dict) -> str:
    out = [f"**{rec['id']}. {rec['question']}**"]
    out.append("*Context:* " + " ".join(context_lines(rec)))
    if plan_of(rec):
        out.append(f"*The full plan:* {plan_of(rec)}")
    if page_of(rec):
        out.append(f"*Explained, with pictures:* {page_of(rec)}")
    for i, o in enumerate(rec["options"]):
        tag = " (recommended)" if o.get("recommended") else ""
        out.append(f"- **{option_key(i)}) {o['label']}**{tag}")
        out.append(f"  - ➕ {o['pros']}")
        out.append(f"  - ➖ {o['cons']}")
    if rec.get("other", True) and rec.get("class") != "merge_approval":
        out.append("- *Other:* answer in your own words")
    if rec.get("reversing"):
        out.append(f"*If you don't mind:* {rec['reversing']}")
    if rec.get("needs_drawing"):
        out.append(f"*Needs drawing:* {rec['needs_drawing']}")
    out.append(f"*Holds:* {rec['holds']}")
    return "\n".join(out)


def how_to_answer(rec: dict) -> str:
    if rec.get("class") == "merge_approval":
        return (f"Answer: merge PR #{rec['pr']} yourself, or `/deliver answer {rec['id']} changes: "
                f"<what to change>`, or reply `changes: <what to change>` on #{rec['issue']}.")
    return (f"Answer: in Bridge, `/deliver answer {rec['id']} a` (or your own words), "
            f"or reply on #{rec['issue']}.")


def render_inbox(rec: dict) -> str:
    head = f"### {rec['id']} · #{rec['issue']} · {rec['class']} · asked {rec.get('asked', '?')}"
    tail = [how_to_answer(rec)]
    if rec.get("design_session"):
        tail.insert(0, f"Design session: {rec['design_session']}")
    return "\n".join([head, render_md(rec), *tail])


def render_github(rec: dict) -> str:
    return "\n\n".join([f"### Question for the owner ({rec['id']})", render_md(rec),
                        "Reply with the option's letter (e.g. `a`) or your own words. " + how_to_answer(rec)])


def ask_question(rec: dict) -> dict:
    more = (f"\nExplained: {page_of(rec)} (answered there? choose Other and type: page)"
            if page_of(rec) else "")
    plan = f"\nThe full plan: {plan_of(rec)}" if plan_of(rec) else ""
    text = f"{rec['id']} · {rec['question']}\n{' '.join(context_lines(rec))}{plan}{more}\nHolds: {rec['holds']}"
    opts = []
    for o in rec["options"]:
        label = o["label"] + (" (Recommended)" if o.get("recommended") else "")
        opts.append({"label": label, "description": f"+ {o['pros']}  − {o['cons']}"})
    return {"question": text, "header": rec["header"], "multiSelect": False, "options": opts}


def render_ask(recs: list[dict]) -> str:
    qs = [ask_question(r) for r in recs if r.get("class") != "merge_approval"]
    rounds = [{"questions": qs[i:i + 4]} for i in range(0, len(qs), 4)]
    return json.dumps(rounds, indent=2, ensure_ascii=False)


FORM_ICON = ('<svg viewBox="0 0 20 20" fill="currentColor"><path d="M11.586 2a1.5 1.5 0 0 1 1.06.44l2.914 2.914a1.5 1.5 0 0 1 .44 1.06V16.5a1.5 1.5 0 0 1-1.5 1.5h-9a1.5 1.5 0 0 1-1.492-1.347L4 16.5v-13A1.5 1.5 0 0 1 5.5 2zM5.5 3a.5.5 0 0 0-.5.5v13a.5.5 0 0 0 .5.5h9a.5.5 0 0 0 .5-.5V7h-2.5A1.5 1.5 0 0 1 11 5.5V3zm7.04 10.304a.5.5 0 0 1 .92.392c-.295.69-.871 1.304-1.66 1.304-.487 0-.892-.234-1.2-.574-.309.34-.713.574-1.2.574-.486 0-.892-.233-1.2-.574-.31.34-.714.574-1.2.574a.5.5 0 0 1 0-1c.212 0 .52-.18.74-.696l.034-.067a.5.5 0 0 1 .886.067c.221.516.528.696.74.696.213 0 .52-.18.74-.696l.035-.067a.5.5 0 0 1 .885.067c.22.516.527.696.74.696s.519-.18.74-.696m0-4a.5.5 0 0 1 .92.392c-.295.69-.871 1.304-1.66 1.304-.487 0-.892-.234-1.2-.574-.309.34-.713.574-1.2.574-.486 0-.892-.233-1.2-.574-.31.34-.714.574-1.2.574a.5.5 0 0 1 0-1c.212 0 .52-.18.74-.696l.034-.067a.5.5 0 0 1 .886.067c.221.516.528.696.74.696.213 0 .52-.18.74-.696l.035-.067a.5.5 0 0 1 .885.067c.22.516.527.696.74.696s.519-.18.74-.696M12 5.5a.5.5 0 0 0 .5.5h2.293L12 3.207z"/></svg>')
CARD = ("border-radius:12px; padding:12px 14px; display:flex; flex-direction:column; gap:4px; "
        "text-align:left; min-width:200px; flex:1 1 200px; box-shadow:0 1px 2px rgba(0,0,0,0.04)")


def form_name(rid: str) -> str:
    return rid.replace("-", "_").lower()


def render_form(recs: list[dict]) -> str:
    e = html.escape
    groups = []
    for r in recs:
        if r.get("class") == "merge_approval":
            continue
        name = form_name(r["id"])
        cards = []
        for i, o in enumerate(r["options"]):
            tag = (' <span style="font-size:11px; color:var(--text-accent)">recommended</span>'
                   if o.get("recommended") else "")
            cards.append(
                f'<button type="button" class="elicit-pill" data-value="{option_key(i)}) {e(o["label"])}" style="{CARD}">'
                f'<span style="font-size:13px; font-weight:500">{option_key(i)}) {e(o["label"])}{tag}</span>'
                f'<span style="font-size:12px; color:var(--text-secondary)">+ {e(o["pros"])}</span>'
                f'<span style="font-size:12px; color:var(--text-secondary)">− {e(o["cons"])}</span></button>')
        if r.get("other", True):
            cards.append(f'<button type="button" class="elicit-pill" data-value="Other" data-other>Other</button>')
        extra = f' · if you don\'t mind: {e(r["reversing"])}' if r.get("reversing") else ""
        groups.append(
            '<div class="elicit-group">'
            f'<label class="elicit-question">{e(r["id"])} · #{r["issue"]}: {e(r["question"])}</label>'
            f'<p style="font-size:13px; line-height:1.6; color:var(--text-secondary); margin:0 0 8px">'
            f'{e(" ".join(context_lines(r)))}'
            + (f' <a href="{e(plan_of(r))}">The full plan</a>' if plan_of(r) else "")
            + (f' <a href="{e(page_of(r))}">Explained, with pictures</a>' if page_of(r) else "")
            + f'<br><span style="color:var(--text-muted)">Holds: {e(r["holds"])}{extra}</span></p>'
            f'<div class="elicit-pills" data-name="{name}" data-multi="false" style="display:flex; flex-wrap:wrap; gap:8px">'
            + "".join(cards) + '</div>'
            + (f'<input type="text" class="elicit-other" data-for="{name}" placeholder="Your answer, in your words" hidden>'
               if r.get("other", True) else "")
            + '</div>')
    if not groups:
        return ""
    return ('<h2 class="sr-only">Owner decisions waiting for an answer, one group per question.</h2>'
            '<form class="elicit"><div class="elicit-header">' + FORM_ICON + '<span>Decision details</span></div>'
            '<div class="elicit-body">' + "".join(groups) + '</div>'
            '<div class="elicit-footer"><button type="button" class="elicit-skip">Later</button>'
            '<button type="button" class="elicit-submit">Send answers</button></div></form>')


# ---------- answers ----------

def resolve(rec: dict, answer: str) -> tuple[str, str]:
    """(option key or 'other', the answer in full words). Raises ValueError when ambiguous."""
    a = answer.strip()
    if not a:
        raise ValueError("empty answer")
    if rec.get("class") == "merge_approval":
        if not a.lower().startswith("changes:") or not a[8:].strip():
            raise ValueError("a merge approval is answered only by 'changes: <note>'; to approve, merge the PR")
        return "changes", a
    opts = rec["options"]
    m = re.match(r"^\(?([a-dA-D1-4])\)?(?:[).:\s-]+(.*))?$", a)
    if m and not (m.group(2) or "").strip() or (m and len(a) <= 3):
        c = m.group(1).lower()
        i = int(c) - 1 if c.isdigit() else KEYS.index(c)
        if i >= len(opts):
            raise ValueError(f"there is no option {c}")
        return option_key(i), f"{option_key(i)}) {opts[i]['label']}"
    m = re.match(r"^([a-d])\)\s*(.+)$", a)  # a form value such as "a) Allow both"
    if m and KEYS.index(m.group(1)) < len(opts) and opts[KEYS.index(m.group(1))]["label"].lower() == m.group(2).strip().lower():
        i = KEYS.index(m.group(1))
        return option_key(i), f"{option_key(i)}) {opts[i]['label']}"
    for i, o in enumerate(opts):
        if a.lower() == o["label"].lower():
            return option_key(i), f"{option_key(i)}) {o['label']}"
    if not rec.get("other", True):
        raise ValueError("this question takes one of its options only")
    return "other", a


def cmd_answer(path: Path, answer: str, source: str, by: str) -> int:
    rec = load(path)
    p = problems(rec, path)
    if p:
        print("\n".join(f"{path.name}: {x}" for x in p), file=sys.stderr); return 1
    try:
        key, words = resolve(rec, answer)
    except ValueError as exc:
        print(f"{rec['id']}: {exc}", file=sys.stderr); return 1
    prev = rec.get("answer")
    if rec.get("status") == "answered" and prev:
        rec.setdefault("history", []).append(prev)  # a change of mind is a reversal, kept
    rec["status"] = "answered"
    rec["answer"] = {"option": key, "text": words, "by": by, "source": source, "at": stamp()}
    save(path, rec)
    print(words)
    return 0


def cmd_withdraw(path: Path, reason: str, by: str) -> int:
    rec = load(path)
    p = problems(rec, path)
    if p:
        print("\n".join(f"{path.name}: {x}" for x in p), file=sys.stderr); return 1
    reason = " ".join(reason.split())
    if rec.get("status") == "answered":
        at = (rec.get("answer") or {}).get("at", "")
        print(f"{rec['id']}: answered at {at}; an answered question can't be withdrawn", file=sys.stderr); return 1
    if rec.get("status") == "withdrawn":
        print(f"{rec['id']}: already withdrawn"); return 0
    if not reason:
        print(f"{rec['id']}: --reason must not be empty", file=sys.stderr); return 1
    rec["status"] = "withdrawn"
    rec.setdefault("history", []).append({"status": "withdrawn", "reason": reason, "by": by, "at": stamp()})
    save(path, rec)
    print(f"withdrawn {rec['id']}")
    return 0


def find_record(root: Path, rid: str) -> Path | None:
    m = re.match(r"^[A-Z][A-Za-z]*-(\d+)-\d+$", rid)
    if m:
        f = root / m.group(1) / "questions" / f"{rid}.json"
        if f.exists():
            return f
    hits = list(root.glob(f"*/questions/{rid}.json"))
    return hits[0] if hits else None


def cmd_parse_form(line: str, root: Path | None) -> int:
    body = line.split("—", 1)[1] if "—" in line.split(":", 1)[0] else line
    if "Skipped the form" in line:
        print("# skipped: nothing is answered; owner decisions never default"); return 0
    parts = [s.strip() for s in body.split("·") if s.strip()]
    found: dict[str, str] = {}
    other: dict[str, str] = {}
    for part in parts:
        if ":" not in part:
            continue
        label, val = (s.strip() for s in part.split(":", 1))
        is_other = label.lower().endswith("(other)")
        label = re.sub(r"\s*\(other\)$", "", label, flags=re.I)
        m = re.match(r"^([a-z]+)[\s_-]*(\d+)[\s_-]+(\d+)$", label, re.I)
        if not m:
            continue
        rid = f"{m.group(1).upper()}-{m.group(2)}-{m.group(3)}"
        (other if is_other else found)[rid] = val.strip().strip('"')
    for rid, val in found.items():
        if val.lower() == "other":
            val = other.get(rid, "")
        if not val:
            continue
        if root is not None and find_record(root, rid) is None:
            print(f"# {rid}: no record found under {root}", file=sys.stderr)
        print(f"{rid} {val}")
    return 0


# ---------- run.md ----------

SECTION = "## Waiting on the owner"


def open_in(paths) -> list[tuple[Path, dict]]:
    out = []
    for f in paths:
        try:
            rec = load(f)
        except (OSError, ValueError):
            continue
        if rec.get("status", "open") == "open":
            out.append((f, rec))
    out.sort(key=lambda fr: (-holds_weight(fr[1]), fr[1].get("asked", "")))
    return out


def cmd_sync_run(run_dir: Path) -> int:
    f = run_dir / "run.md"
    if not f.exists():
        print(f"no run.md in {run_dir}", file=sys.stderr); return 1
    recs = open_in(sorted((run_dir / "questions").glob("*.json")))
    block = ""
    if recs:
        block = SECTION + "\n<!-- written by questions.py sync-run from questions/*.json; edit the records, not this -->\n\n" + \
            "\n\n".join(render_md(r) for _, r in recs) + "\n\n"
    text = f.read_text(encoding="utf-8")
    pat = re.compile(r"^## Waiting on the owner\n.*?(?=^## |\Z)", re.S | re.M)
    if pat.search(text):
        text = pat.sub(block, text, count=1)
    elif block:
        m = re.search(r"^## Log\b", text, re.M)
        text = text[:m.start()] + block + text[m.start():] if m else text.rstrip("\n") + "\n\n" + block
    write(f, text)
    print(f"{len(recs)} open question(s) in {f}")
    return 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # redirected output on Windows is not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="questions.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("files", nargs="+", type=Path)
    r = sub.add_parser("render"); r.add_argument("files", nargs="+", type=Path)
    r.add_argument("--as", dest="fmt", required=True, choices=["md", "inbox", "github", "ask", "form"])
    r.add_argument("--without-page", dest="without_page", default="",
                   help="ask without the explainer page that is due, and why (no artifacts tools)")
    r.add_argument("--explainer", choices=MODES, help="override the repo's explainer setting")
    o = sub.add_parser("open"); g = o.add_mutually_exclusive_group(required=True)
    g.add_argument("--root", type=Path); g.add_argument("--run-dir", type=Path)
    o.add_argument("--class", dest="only"); o.add_argument("--not-class", dest="skip")
    o.add_argument("--slice", dest="slice")
    a = sub.add_parser("answer"); a.add_argument("file", type=Path); a.add_argument("answer")
    a.add_argument("--source", default="chat", choices=SOURCES); a.add_argument("--by", default="owner")
    w = sub.add_parser("withdraw"); w.add_argument("file", type=Path); w.add_argument("--reason", required=True)
    w.add_argument("--by", default="director")
    pf = sub.add_parser("parse-form"); pf.add_argument("line"); pf.add_argument("--root", type=Path)
    s = sub.add_parser("sync-run"); s.add_argument("run_dir", type=Path)
    args = ap.parse_args(argv)

    if args.cmd == "check":
        bad = 0
        for f in args.files:
            try:
                rec = load(f)
            except (OSError, ValueError) as exc:
                print(f"{f.name}: cannot read: {exc}", file=sys.stderr); bad += 1; continue
            p = problems(rec, f)
            if p:
                print("\n".join(f"{f.name}: {x}" for x in p), file=sys.stderr); bad += 1; continue
            if "asked" not in rec or "status" not in rec:
                rec.setdefault("asked", stamp()); rec.setdefault("status", "open"); save(f, rec)
            print(f"ok {rec['id']}")
        return 1 if bad else 0
    if args.cmd == "render":
        recs, pairs = [], []
        for f in args.files:
            rec = load(f); p = problems(rec, f)
            if p:
                print("\n".join(f"{f.name}: {x}" for x in p), file=sys.stderr); return 1
            recs.append(rec); pairs.append((f, rec))
        # A private page never goes on GitHub; everywhere else a plan approval carries its page.
        no_plan = attach_plans(pairs) if args.fmt != "github" else []
        if no_plan and args.fmt in ("ask", "form", "inbox"):
            if not args.without_page.strip():
                print("a plan is never put to the owner without the page that shows all of it:\n"
                      + "\n".join(no_plan) + "\nFirst: run.sh plan-page <n>, publish it, run.sh plan-page <n> --link "
                      "<url> <slug> <version>; then render again. No artifacts tools in this session? "
                      "--without-page \"<why>\" (said to the owner).", file=sys.stderr)
                return 1
            print(f"note: plan asked without its page: {args.without_page.strip()}", file=sys.stderr)
        if args.fmt in ("ask", "form"):
            mode = args.explainer or explainer_mode()
            missing = missing_page(recs, mode)
            if missing and not args.without_page.strip():
                print(f"no explainer page linked into {', '.join(missing)} (explainer: {mode}); this round is "
                      "asked with its page. First, for the whole round: explain.py page <records> --out "
                      "<run dir>/questions/page-<k>.html, publish it, explain.py link <records> --url <url> "
                      "--slug <slug>; then render again. No artifacts tools in this session? "
                      "--without-page \"<why>\" (said to the owner).", file=sys.stderr)
                return 1
            if missing:
                print(f"note: asked without the explainer page ({', '.join(missing)}): {args.without_page.strip()}",
                      file=sys.stderr)
        if args.fmt == "ask":
            print(render_ask(recs))
        elif args.fmt == "form":
            print(render_form(recs))
        else:
            fn = {"md": render_md, "inbox": render_inbox, "github": render_github}[args.fmt]
            print("\n\n".join(fn(x) for x in recs))
        return 0
    if args.cmd == "open":
        paths = sorted(args.root.glob("*/questions/*.json")) if args.root else sorted((args.run_dir / "questions").glob("*.json"))
        for f, rec in open_in(paths):
            if args.only and rec.get("class") != args.only:
                continue
            if args.skip and rec.get("class") == args.skip:
                continue
            if args.slice and str(rec.get("slice") or args.slice) != args.slice:
                continue
            print(f.as_posix())
        return 0
    if args.cmd == "answer":
        return cmd_answer(args.file, args.answer, args.source, args.by)
    if args.cmd == "withdraw":
        return cmd_withdraw(args.file, args.reason, args.by)
    if args.cmd == "parse-form":
        return cmd_parse_form(args.line, args.root)
    if args.cmd == "sync-run":
        return cmd_sync_run(args.run_dir)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
