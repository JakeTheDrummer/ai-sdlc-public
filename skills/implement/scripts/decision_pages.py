#!/usr/bin/env python3
"""decision_pages.py - keep a repo's decisions on a page each, with the rule in force at the top.

A decision log written as one long table gets read a row at a time by a search, so an old rule
looks as current as the one that replaced it. A repo can keep a page for each decision instead,
with a short row in an index. This script checks that shape. How it is used: reference/docs.md,
"Decision pages".

It is on when implement.config.json has docs.decisions (from the current folder upwards):

  "docs": { "decisions": { "index": "docs/DECISIONS.md", "dir": "docs/decisions",
                           "max_rule_words": 120 } }

A page is <dir>/<number>-<short-name>.md (README.md is left alone) and has, in this order:

  # Decision <number>: <title>
  - **Status:** In force | Open | Replaced by decision N | Replaced in part by ... | Deferred by ...
  ## The rule now
  ## History

with anything between the last two. The index has a row "| <number> | ..." linking the page.

  decision_pages.py check [--base REF]
      exit 0 and print "ok" when every page has that shape and one row in the index, every link
      to a page in the index works, and, against REF (default: where this branch left
      origin/<default_branch>, uncommitted changes included):
        - a page whose rule changed has something new in its History, and loses none of it
        - a new or changed rule is at most max_rule_words long (120 if unset)
        - no page is gone
      else exit 1 and print one line per problem. No docs.decisions: prints "skipped: ...".
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from doc_numbers import config, git, toplevel  # noqa: E402

NAME = re.compile(r"^(\d+)-[^/]+\.md$")
TITLE = re.compile(r"^# Decision (\d+): \S")
STATUS = re.compile(r"^- \*\*Status:\*\* (.+)$", re.M)
STATUSES = re.compile(r"^(In force|Open|Deferred( by decision \d+)?"
                      r"|Replaced (in part )?by decisions? \d+((, | and )\d+)*)$")
ROW = re.compile(r"^\| (\d+) \|", re.M)
RULE, HISTORY = "The rule now", "History"
NO_HISTORY = "No changes since it was decided."


def words(text: str) -> list[str]:
    """The words a reader sees: link targets and marks left out."""
    return re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", re.sub(r"\]\([^)]*\)", "]", text))


def section(page: str, name: str) -> str | None:
    m = re.search(rf"^## {re.escape(name)}[ \t]*\n(.*?)(?=^## |\Z)", page, re.M | re.S)
    return m.group(1).strip() if m else None


def lines_of(history: str) -> set[str]:
    """History's lines, without spacing or the line that says there is none."""
    out = {" ".join(line.split()) for line in history.splitlines()}
    return out - {"", ">", NO_HISTORY}


def shape(path: str, number: int, page: str, numbers: set[int]) -> list[str]:
    out = []
    m = TITLE.match(page)
    if not m:
        out.append(f'{path}: must begin "# Decision {number}: <title>"')
    elif int(m.group(1)) != number:
        out.append(f"{path}: the title says decision {m.group(1)}")
    status = STATUS.search(page)
    if not status:
        out.append(f'{path}: has no "- **Status:** ..." line')
    elif not STATUSES.match(status.group(1).strip()):
        out.append(f'{path}: "{status.group(1).strip()}" is not a status')
    else:
        for n in map(int, re.findall(r"\d+", status.group(1))):
            if n not in numbers or n == number:
                out.append(f"{path}: its status names decision {n}, which has no other page")
    rule, history = section(page, RULE), section(page, HISTORY)
    for name, text in ((RULE, rule), (HISTORY, history)):
        if not text:
            out.append(f'{path}: "## {name}" is missing or empty')
    if rule is not None and history is not None and page.index(f"## {RULE}") > page.index(f"## {HISTORY}"):
        out.append(f'{path}: "## {RULE}" must come before "## {HISTORY}"')
    return out


def changed(path: str, before: str, now: str, limit: int) -> list[str]:
    """Problems of a page against its text at the base ("" for a new page)."""
    out = []
    rule = section(now, RULE) or ""
    old_rule = section(before, RULE) or ""
    if words(rule) == words(old_rule):
        same = True
    else:
        same = False
        if len(words(rule)) > limit:
            out.append(f"{path}: the rule is {len(words(rule))} words, over {limit}: "
                       "keep the rule and move the rest below it")
    if before:
        old, new = lines_of(section(before, HISTORY) or ""), lines_of(section(now, HISTORY) or "")
        if not same and not new - old:
            out.append(f"{path}: the rule changed and History says nothing new: "
                       "add the date, who decided, why, and the wording it replaced")
        if old - new:
            out.append(f"{path}: History lost what it said: {sorted(old - new)[0][:80]}")
    return out


def check(settings: dict, base: str) -> list[str]:
    folder, index = settings["dir"].rstrip("/"), settings["index"]
    limit = int(settings.get("max_rule_words") or 120)
    root, out = toplevel(), []
    files = {p.name: p.read_text(encoding="utf-8") for p in sorted((root / folder).glob("*.md"))
             if p.name != "README.md"}
    pages: dict[int, str] = {}
    for name in files:
        m = NAME.match(name)
        if not m:
            out.append(f"{folder}/{name}: the name must be <number>-<short-name>.md")
        elif int(m.group(1)) in pages:
            out.append(f"{folder}/{name}: decision {int(m.group(1))} already has {pages[int(m.group(1))]}")
        else:
            pages[int(m.group(1))] = name
    for number, name in sorted(pages.items()):
        out += shape(f"{folder}/{name}", number, files[name], set(pages))

    text = (root / index).read_text(encoding="utf-8") if (root / index).is_file() else ""
    if not text:
        return out + [f"{index}: not found"]
    link = Path(folder).relative_to(Path(index).parent).as_posix()
    rows: dict[int, list[str]] = {}
    for line in text.splitlines():
        m = ROW.match(line)
        if m:
            rows.setdefault(int(m.group(1)), []).append(line)
    for number, name in sorted(pages.items()):
        mine = [r for r in rows.get(number, []) if f"]({link}/{name})" in r]
        if len(mine) != 1:
            out.append(f"{index}: decision {number} needs one row linking {link}/{name}")
    for number in sorted(set(rows) - set(pages)):
        out.append(f"{index}: decision {number} has a row and no page")
    for target in sorted(set(re.findall(rf"\]\({re.escape(link)}/([^)#]+)", text))):
        if target != "README.md" and target not in files:
            out.append(f"{index}: links {link}/{target}, which is not there")

    if base:
        listed = git("-c", "core.quotepath=false", "ls-tree", "--name-only", f"{base}:{folder}", check=False).split("\n")
        there = {int(m.group(1)): n for n in listed if (m := NAME.match(n))}
        for number in sorted(set(there) - set(pages)):
            out.append(f"{folder}/{there[number]}: the page is gone: keep it and change its status")
        touched = set(git("-c", "core.quotepath=false", "diff", "--name-only", base, "--", folder, check=False).splitlines())
        for number, name in sorted(pages.items()):
            old = there.get(number)
            if not old:
                out += changed(f"{folder}/{name}", "", files[name], limit)
            elif old != name or f"{folder}/{name}" in touched:
                out += changed(f"{folder}/{name}", git("show", f"{base}:{folder}/{old}"), files[name], limit)
    return out


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # redirected output on Windows is not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check")
    p.add_argument("--base")
    a = ap.parse_args(argv)

    settings = (config().get("docs") or {}).get("decisions") or {}
    if not settings.get("index") or not settings.get("dir"):
        print("skipped: implement.config.json has no docs.decisions")
        return 0
    try:
        if a.base:
            base = git("rev-parse", "--verify", f"{a.base}^{{commit}}").strip()
        else:
            ref = f"origin/{config().get('default_branch') or 'main'}"
            base = git("merge-base", "HEAD", ref, check=False).strip()
            if not base:
                print(f"warning: no common history with {ref}; changes to pages were not checked", file=sys.stderr)
        out = check(settings, base)
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("\n".join(out) if out else "ok")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
