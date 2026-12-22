#!/usr/bin/env python3
"""breakdown.py - raise a /pm ticket breakdown as GitHub issues in one pass.

  breakdown.py check <file>
      Parse the breakdown and list what each ticket lacks for the Definition of Ready
      (reference/ready.md: acceptance criteria, verification, size), its dependencies and the
      order it would be raised in. No GitHub calls. Exit 1 when it cannot be raised (no
      tickets, a dependency on a ticket that is not there, a cycle).

  breakdown.py raise <file> --repo <owner/name> [--parent <n>] [--type feature|bug|chore]
                     [--label <name>]... [--dry-run]
      Raise the parent (or use the existing issue --parent), then each child in dependency
      order, with `Part of:` and `Depends on:` rewritten to the real issue numbers. Each
      issue gets the type label (enhancement, bug, chore) and every --label; a missing label
      is created and said. The parent raised here gets a checklist of its children.
      Progress is kept in <file>.issues.json, so a second run raises only what is missing.
      Prints one TSV line per ticket: key, issue, url, size, priority, title.

The breakdown is /pm's output format:

  ## Parent: <title>
  <summary, scope, out of scope>
  ## Tickets
  ### 1. <title>  (Size: M · Priority: P1 · Depends on: none)
  Implements: FR-1
  Part of: #<parent>
  Depends on: #2, #93 (existing)
  <description>
  **Acceptance criteria**
  - [ ] <criterion>
  **Verification**
  - <how it is proven>

In `Depends on:`, `#k` is ticket k of this breakdown when it has one; `#n (existing)`, or a
number no ticket has, is an issue that already exists and is kept as it is. A ticket may set
its own type with `Type: bug` (or chore) in its heading's brackets or on a line of its own.

Needs gh, authenticated. AI_SDLC_GH=<path to a Python script> replaces gh (tests).
"""
from __future__ import annotations

import argparse, json, os, re, subprocess, sys, tempfile
from pathlib import Path

TYPE_LABEL = {"feature": "enhancement", "bug": "bug", "chore": "chore"}
TYPE_FIELD = {"feature": "Feature", "bug": "Bug", "chore": "Task"}
HEADING = re.compile(r"^###\s+(\d+)\.\s+(.*?)\s*(?:\((.*)\))?\s*$")
SECTION = re.compile(r"^\*\*(.+?)\*\*:?\s*$")
REF = re.compile(r"#(\d+)(\s*\(existing\))?")


# ---------------------------------------------------------------- parsing

def meta_of(text: str) -> dict:
    """'Size: M · Priority: P1 · Depends on: none' -> {'size': 'M', 'priority': 'P1', ...}."""
    out = {}
    for part in re.split(r"\s*[·|;]\s*|\s{2,}", text or ""):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def parse(text: str) -> dict:
    lines = text.replace("\r\n", "\n").split("\n")
    parent_title, parent_lines, tickets, cur, where = "", [], [], None, ""
    for line in lines:
        if re.match(r"^##\s+Parent:", line):
            parent_title, where = line.split(":", 1)[1].strip(), "parent"
            continue
        if re.match(r"^##\s+Tickets\s*$", line):
            where = "tickets"
            continue
        m = HEADING.match(line)
        if m:
            meta = meta_of(m.group(3) or "")
            cur = {"key": int(m.group(1)), "title": m.group(2).strip(), "size": meta.get("size", ""),
                   "priority": meta.get("priority", ""), "type": meta.get("type", "").lower(),
                   "lines": []}
            tickets.append(cur)
            where = "ticket"
            continue
        if where == "parent":
            parent_lines.append(line)
        elif where == "ticket":
            cur["lines"].append(line)
    keys = {t["key"] for t in tickets}
    for t in tickets:
        ticket_fields(t, keys)
    return {"parent": {"title": parent_title, "body": "\n".join(parent_lines).strip()}, "tickets": tickets}


def ticket_fields(t: dict, keys: set[int]):
    desc, sections, cur = [], {}, None
    t.update(implements="", design="", depends=[], existing=[])
    for line in t.pop("lines"):
        s = line.strip()
        low = s.lower()
        if low.startswith("part of:"):
            continue
        if low.startswith("depends on:"):
            for m in REF.finditer(s):
                k = int(m.group(1))
                if m.group(2) or k not in keys:
                    t["existing"].append(k)
                else:
                    t["depends"].append(k)
            continue
        if low.startswith("implements:"):
            t["implements"] = s.split(":", 1)[1].strip()
            continue
        if low.startswith("type:") and cur is None:
            t["type"] = s.split(":", 1)[1].strip().lower()
            continue
        if re.match(r"^(-\s*)?design:", low):
            t["design"] = s.lstrip("- ").strip()
            continue
        m = SECTION.match(s)
        if m:
            cur = m.group(1).strip()
            sections[cur] = []
            continue
        (sections[cur] if cur else desc).append(line)
    t["description"] = "\n".join(desc).strip()
    t["sections"] = {k: "\n".join(v).strip() for k, v in sections.items()}
    t["type"] = t["type"] if t["type"] in TYPE_LABEL else ""


def section(t: dict, name: str) -> str:
    return next((v for k, v in t["sections"].items() if k.lower().startswith(name)), "")


def gaps(t: dict) -> list[str]:
    out = []
    if not re.search(r"^\s*-\s*\[ \]", section(t, "acceptance"), re.M):
        out.append("R1 no '- [ ]' acceptance criterion")
    if not section(t, "verification"):
        out.append("R2 no Verification")
    if not t["size"]:
        out.append("R3 no Size")
    return out


def order(tickets: list[dict]) -> tuple[list[dict], list[str]]:
    """Dependency order (a ticket after everything it depends on), ties by number."""
    by, done, out, errors = {t["key"]: t for t in tickets}, set(), [], []
    for t in tickets:
        for d in t["depends"]:
            if d == t["key"]:
                errors.append(f"#{t['key']} depends on itself")
    pending = sorted(by)
    while pending:
        ready = [k for k in pending if all(d in done or d == k for d in by[k]["depends"])]
        if not ready:
            errors.append("dependency cycle among " + ", ".join(f"#{k}" for k in pending))
            break
        k = ready[0]
        out.append(by[k]); done.add(k); pending.remove(k)
    return out, errors


def problems(b: dict) -> list[str]:
    errs = []
    if not b["tickets"]:
        errs.append("no tickets ('### <k>. <title>' under '## Tickets')")
    if not b["parent"]["title"]:
        errs.append("no '## Parent: <title>' (or pass --parent <n> to raise)")
    keys = [t["key"] for t in b["tickets"]]
    if len(keys) != len(set(keys)):
        errs.append("two tickets share a number")
    errs += order(b["tickets"])[1]
    return errs


# ---------------------------------------------------------------- bodies

def child_body(t: dict, parent: int | str, issue_of: dict[int, int]) -> str:
    parts = ["## Summary", t["description"] or t["title"]]
    if t["implements"]:
        parts += ["", "## Requirements", f"Implements: {t['implements']}"]
    for k, v in t["sections"].items():
        parts += ["", f"## {k}", v]
    notes = " · ".join(x for x in (f"Size: {t['size']}" if t["size"] else "",
                                   f"Priority: {t['priority']}" if t["priority"] else "") if x)
    if notes:
        parts += ["", "## Notes", notes]
    if t["design"]:
        parts += ["", t["design"]]
    deps = [f"#{issue_of[d]}" for d in t["depends"]] + [f"#{e}" for e in t["existing"]]
    parts += ["", f"Part of: #{parent}", f"Depends on: {', '.join(deps) if deps else 'none'}"]
    return "\n".join(parts).strip() + "\n"


def parent_body(b: dict, children: list[tuple[int, str]]) -> str:
    body = b["parent"]["body"]
    if children:
        body += "\n\n## Tickets\n" + "\n".join(f"- [ ] #{n} {title}" for n, title in children)
    return body.strip() + "\n"


# ---------------------------------------------------------------- GitHub

def gh(*args: str, check: bool = True) -> str:
    fake = os.environ.get("AI_SDLC_GH")
    cmd = [sys.executable, fake, *args] if fake else ["gh", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode != 0:
        sys.exit(f"error: gh {' '.join(args[:2])}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip() if r.returncode == 0 else ""


def with_body(body: str, *args: str) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8", newline="\n") as f:
        f.write(body)
        path = f.name
    try:
        return gh(*args, "--body-file", path)
    finally:
        os.unlink(path)


def number_of(url: str) -> int:
    m = re.search(r"/issues/(\d+)\s*$", url)
    if not m:
        sys.exit(f"error: gh did not return an issue URL: {url!r}")
    return int(m.group(1))


def ensure_labels(repo: str, labels: list[str]):
    have = set(gh("label", "list", "--repo", repo, "--limit", "500", "--json", "name", "-q", ".[].name").split("\n"))
    for name in labels:
        if name and name not in have:
            gh("label", "create", name, "--repo", repo)
            print(f"created label {name}", file=sys.stderr)


def create(repo: str, title: str, body: str, kind: str, labels: list[str]) -> tuple[int, str]:
    url = with_body(body, "issue", "create", "--repo", repo, "--title", title,
                    "--label", ",".join([TYPE_LABEL[kind], *labels]))
    n = number_of(url)
    gh("api", "-X", "PATCH", f"repos/{repo}/issues/{n}", "-f", f"type={TYPE_FIELD[kind]}", check=False)
    return n, url


# ---------------------------------------------------------------- commands

def cmd_check(path: Path) -> int:
    b = parse(path.read_text(encoding="utf-8"))
    errs = problems(b)
    seq, _ = order(b["tickets"])
    print(f"parent: {b['parent']['title'] or '(none)'}")
    for t in seq:
        deps = [f"#{d}" for d in t["depends"]] + [f"#{e} (existing)" for e in t["existing"]]
        g = gaps(t)
        print(f"#{t['key']}\t{t['size'] or '-'}\t{t['priority'] or '-'}\tdepends: {', '.join(deps) or 'none'}"
              f"\t{t['title']}\t{'; '.join(g) if g else 'ready'}")
    for e in errs:
        print(f"error: {e}", file=sys.stderr)
    return 1 if errs else 0


def cmd_raise(path: Path, repo: str, parent: int | None, kind: str, labels: list[str], dry: bool) -> int:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or ""):
        sys.exit(f"error: --repo must be owner/name, not '{repo}'")
    b = parse(path.read_text(encoding="utf-8"))
    errs = [e for e in problems(b) if not (parent and e.startswith("no '## Parent"))]
    if errs:
        for e in errs:
            print(f"error: {e}", file=sys.stderr)
        return 1
    seq, _ = order(b["tickets"])
    state_file = path.with_name(path.name + ".issues.json")
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    if state and state.get("repo") != repo:
        sys.exit(f"error: {state_file.name} was raised in {state.get('repo')}, not {repo}")
    state.setdefault("repo", repo)
    raised = {int(k): v for k, v in state.get("tickets", {}).items()}

    def save():
        state["tickets"] = {str(k): v for k, v in sorted(raised.items())}
        if not dry:
            state_file.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8", newline="\n")

    if dry:
        p = parent or state.get("parent") or "<parent>"
        issue_of = {t["key"]: raised.get(t["key"], {}).get("issue", f"<#{t['key']}>") for t in seq}
        print(f"would raise parent: {b['parent']['title']}" if not (parent or state.get("parent"))
              else f"parent: #{p}")
        for t in seq:
            if t["key"] in raised:
                print(f"#{t['key']}\talready #{raised[t['key']]['issue']}\t{t['title']}")
                continue
            print(f"#{t['key']}\twould raise ({t['type'] or kind})\t{t['title']}")
            print("\t" + child_body(t, p, issue_of).replace("\n", "\n\t"))
        return 0

    ensure_labels(repo, sorted({TYPE_LABEL[t["type"] or kind] for t in seq} | {TYPE_LABEL[kind]} | set(labels)))
    made_parent = False
    if parent:
        state["parent"] = parent
    elif not state.get("parent"):
        n, url = create(repo, b["parent"]["title"], parent_body(b, []), kind, labels)
        state.update(parent=n, parent_url=url, parent_raised=True)
        made_parent = True
        save()
    p = state["parent"]
    for t in seq:
        if t["key"] in raised:
            continue
        issue_of = {k: v["issue"] for k, v in raised.items()}
        n, url = create(repo, t["title"], child_body(t, p, issue_of), t["type"] or kind, labels)
        raised[t["key"]] = {"issue": n, "url": url, "title": t["title"], "size": t["size"],
                            "priority": t["priority"]}
        save()
    if made_parent or state.get("parent_raised"):
        with_body(parent_body(b, [(raised[t["key"]]["issue"], t["title"]) for t in seq]),
                  "issue", "edit", str(p), "--repo", repo)
    print(f"parent\t{p}\t{state.get('parent_url', '')}\t\t\t{b['parent']['title']}")
    for t in seq:
        r = raised[t["key"]]
        print(f"#{t['key']}\t{r['issue']}\t{r['url']}\t{r['size']}\t{r['priority']}\t{t['title']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # redirected output on Windows is not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="breakdown.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("file")
    r = sub.add_parser("raise")
    r.add_argument("file")
    r.add_argument("--repo", default=os.environ.get("REPO", ""))
    r.add_argument("--parent", type=lambda s: int(s.lstrip("#")))
    r.add_argument("--type", default="feature", choices=sorted(TYPE_LABEL))
    r.add_argument("--label", action="append", default=[])
    r.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    path = Path(a.file)
    if not path.is_file():
        sys.exit(f"error: no such file: {path}")
    if a.cmd == "check":
        return cmd_check(path)
    return cmd_raise(path, a.repo, a.parent, a.type, a.label, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
