#!/usr/bin/env python3
"""doc_numbers.py - keep numbered doc entries (decisions, questions) unique across branches.

A repo may number its decisions or questions by hand (docs/DECISIONS.md rows 1, 2, 3...).
Parallel branches each take "the next number" from their own copy, so two of them can take
the same one, and an epic branch can hold numbers for weeks that the default branch never
sees. This script reads every branch the clone knows (pushed ones on origin and local ones,
for lanes in worktrees on the same machine) so a new entry takes a number free everywhere,
and a branch finds a clash before it is raised or merged. How it is used: reference/docs.md,
"Numbered entries".

The files and what counts as a number come from implement.config.json's docs.numbered
(from the current folder upwards):

  "docs": { "numbered": [
    { "path": "docs/DECISIONS.md", "patterns": ["^\\\\| (\\\\d+) \\\\|", "^(\\\\d+)\\\\. "] }
  ] }

Each pattern is a regular expression matched per line whose first group is the number.
Every file's patterns share one sequence (a question and a decision never take the same number).

  doc_numbers.py next [--no-fetch] [--path P]
      print "<path> <n>": the lowest number above every number used on any branch
  doc_numbers.py check [--no-fetch] [--path P]
      exit 0 and print "ok" when no number this branch adds is also added by another branch
      (since the two diverged) or used twice in this checkout (a duplicate the default branch
      already had is left alone); else exit 1 and print one line
      per problem, then "free: ..." with numbers to renumber this branch's entries to
  doc_numbers.py used REF [--path P]
      print the numbers used in the file at REF (WORKTREE for the checkout), one per line

Both next and check read the working tree for this branch, so uncommitted entries count.
They run `git fetch --prune origin` first unless --no-fetch; a failed fetch is reported and
the refs already known are used. No docs.numbered: prints "skipped: ..." and exits 0.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

WORKTREE = "WORKTREE"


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


def numbered(only: str | None) -> list[dict]:
    docs = config().get("docs") or {}
    entries = [e for e in (docs.get("numbered") or []) if e.get("path") and e.get("patterns")]
    if only:
        entries = [e for e in entries if e["path"] == only]
    for e in entries:
        e["_res"] = [re.compile(p) for p in e["patterns"]]
    return entries


# ---------------------------------------------------------------- git

def git(*args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout if r.returncode == 0 else ""


def toplevel() -> Path:
    return Path(git("rev-parse", "--show-toplevel").strip())


def text_at(ref: str, path: str) -> str:
    if ref == WORKTREE:
        f = toplevel() / path
        return f.read_text(encoding="utf-8") if f.is_file() else ""
    return git("show", f"{ref}:{path}", check=False)


def other_refs() -> list[str]:
    """Every branch but this one: origin's and the local ones (other worktrees' lanes)."""
    current = git("symbolic-ref", "--quiet", "--short", "HEAD", check=False).strip()
    upstream = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", check=False).strip()
    skip = {"origin/HEAD", "origin", current, upstream, f"origin/{current}" if current else ""}
    out = git("for-each-ref", "--format=%(refname:short)", "refs/remotes/origin", "refs/heads")
    return [r for r in out.split() if r and r not in skip]


def fetch(no_fetch: bool) -> None:
    if no_fetch:
        return
    r = subprocess.run(["git", "fetch", "--quiet", "--prune", "origin"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(f"warning: git fetch failed, using the branches already known: {r.stderr.strip()}",
              file=sys.stderr)


# ---------------------------------------------------------------- numbers

def found(text: str, res: list[re.Pattern]) -> list[tuple[int, int]]:
    """(number, line) for every match, in file order."""
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        for rx in res:
            m = rx.search(line)
            if m:
                hits.append((int(m.group(1)), i))
                break
    return hits


def used(ref: str, entry: dict) -> set[int]:
    return {n for n, _ in found(text_at(ref, entry["path"]), entry["_res"])}


def next_free(entry: dict, refs: list[str]) -> int:
    nums = used(WORKTREE, entry)
    for r in refs:
        nums |= used(r, entry)
    return max(nums, default=0) + 1


def merging() -> str:
    """The commit being merged in while the merge is not committed yet, else ""."""
    return git("rev-parse", "--quiet", "--verify", "MERGE_HEAD", check=False).strip()


def base_counts(entry: dict) -> dict[int, int]:
    """How often each number appears where this branch left the default branch, or in a merge
    under way, whichever is more."""
    ref = f"origin/{config().get('default_branch') or 'main'}"
    most: dict[int, int] = {}
    for commit in filter(None, (git("merge-base", "HEAD", ref, check=False).strip(), merging())):
        counts: dict[int, int] = {}
        for n, _ in found(text_at(commit, entry["path"]), entry["_res"]):
            counts[n] = counts.get(n, 0) + 1
        for n, k in counts.items():
            most[n] = max(k, most.get(n, 0))
    return most


def problems(entry: dict, refs: list[str]) -> tuple[list[str], int]:
    """Problem lines for one file, and how many of this branch's entries need a new number."""
    path, out = entry["path"], []
    hits = found(text_at(WORKTREE, path), entry["_res"])
    lines: dict[int, list[int]] = {}
    for n, i in hits:
        lines.setdefault(n, []).append(i)
    mine = set(lines)
    if merging():  # what an uncommitted merge brings in is the other side's, not this branch's
        mine -= used(merging(), entry) - used("HEAD", entry)
    renumber: set[int] = set()
    clashes: dict[int, list[str]] = {}
    start = base_counts(entry)
    for n, ls in sorted(lines.items()):
        if len(ls) > 1 and len(ls) > start.get(n, 0):  # a duplicate the default branch already has is not this branch's
            out.append(f"duplicate {path} {n}: lines {', '.join(map(str, ls))}")
            renumber.add(n)
    for ref in refs:
        base = git("merge-base", "HEAD", ref, check=False).strip()
        if not base:  # a shallow clone, or unrelated history: nothing to compare against
            print(f"warning: no common history with {ref}; it was not checked "
                  "(git fetch --unshallow, or fetch that branch in full)", file=sys.stderr)
            continue
        if not git("diff", "--name-only", base, ref, "--", path, check=False).strip():
            continue  # the other branch has not touched the file since the two diverged
        before = used(base, entry)
        theirs = used(ref, entry) - before
        for n in (mine - before) & theirs:
            clashes.setdefault(n, []).append(ref)
    for n, where in sorted(clashes.items()):
        out.append(f"clash {path} {n}: also added on {', '.join(where)} (here: line {lines[n][0]})")
        renumber.add(n)
    return out, len(renumber)


# ---------------------------------------------------------------- main

def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # redirected output on Windows is not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("next", "check"):
        p = sub.add_parser(name)
        p.add_argument("--no-fetch", action="store_true")
        p.add_argument("--path")
    p = sub.add_parser("used")
    p.add_argument("ref")
    p.add_argument("--path")
    a = ap.parse_args(argv)

    entries = numbered(a.path)
    if not entries:
        print("skipped: implement.config.json has no docs.numbered" + (f" entry for {a.path}" if a.path else ""))
        return 0
    try:
        if a.cmd == "used":
            for e in entries:
                for n in sorted(used(a.ref, e)):
                    print(n)
            return 0
        fetch(a.no_fetch)
        refs = other_refs()
        if a.cmd == "next":
            for e in entries:
                print(f"{e['path']} {next_free(e, refs)}")
            return 0
        bad = False
        for e in entries:
            out, count = problems(e, refs)
            if out:
                bad = True
                print("\n".join(out))
                start = next_free(e, refs)
                print(f"free: {e['path']} " + " ".join(str(start + k) for k in range(count)))
        if not bad:
            print("ok")
        return 1 if bad else 0
    except (RuntimeError, re.error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
