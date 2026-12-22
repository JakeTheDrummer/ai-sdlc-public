#!/usr/bin/env python3
"""gather.py: the facts for one development-log chapter, as JSON.

  gather.py --repo O/N (--epic N | --issues N,N,...) [--out FILE]

Reads the repo's usage ledger (<IMPLEMENT_HOME>/<owner>/<name>/usage.csv), decisions.csv and
the pictures kept per slice (<n>/usage/<slice>-img/), plus the issues from GitHub (gh). It
writes nothing but --out. Every figure a chapter shows should come from its "totals"; a
measure no slice recorded is null, never 0.
"""
from __future__ import annotations

import argparse, csv, datetime as dt, json, os, re, shutil, statistics, subprocess, sys
from pathlib import Path

CONFIG = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
HOME = Path(os.environ.get("IMPLEMENT_HOME") or CONFIG / "implement")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
# Design references kept beside a slice's pictures by older runs (`<name>-design.png`): a chapter
# shows what was built, so these are left out (implement's usage.py keeps no new ones).
DESIGN_NAME = re.compile(r"(^|[-_. ])(design|mockup|figma)([-_. ]?\d*)?$", re.I)


def sh(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def total(rows, key, as_int=True):
    vals = [num(r.get(key)) for r in rows if r.get(key) not in (None, "")]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    s = sum(vals)
    return int(s) if as_int else round(s, 2)


def issue_info(repo: str, n: int) -> dict:
    raw = sh("gh", "issue", "view", str(n), "--repo", repo, "--json", "number,title,url,state,closedAt,labels,body")
    if not raw:
        return {"number": n}
    d = json.loads(raw)
    body = d.get("body") or ""
    m = re.search(r"^Part of:\s*#(\d+)", body, re.M)
    return {"number": n, "title": d.get("title", ""), "url": d.get("url", ""), "state": d.get("state", ""),
            "closed_at": d.get("closedAt", ""), "labels": [l["name"] for l in d.get("labels", [])],
            "part_of": int(m.group(1)) if m else None}


# One rule for an epic's children across the skills: the deliver skill's graph.sh (Part of:
# lines and GitHub sub-issues; implement skill's reference/ready.md, "How structure is read").
GRAPH = Path(__file__).resolve().parents[2] / "deliver" / "scripts" / "graph.sh"


def find_bash() -> str:
    """A bash that understands this machine's paths. On Windows, Git Bash, not WSL's bash.exe
    (which System32 puts first on PATH and which cannot read Windows paths)."""
    if os.environ.get("AI_SDLC_BASH"):
        return os.environ["AI_SDLC_BASH"]
    if os.name != "nt":
        return "bash"
    candidates = []
    exec_path = sh("git", "--exec-path")  # <git>/mingw64/libexec/git-core
    if exec_path:
        root = Path(exec_path).parents[2]
        candidates += [root / "bin" / "bash.exe", root / "usr" / "bin" / "bash.exe"]
    candidates += [Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"]
    for c in candidates:
        if c.exists():
            return str(c)
    found = shutil.which("bash")
    if found and "system32" not in found.lower():
        return found
    sys.exit("gather.py: Git Bash not found; set AI_SDLC_BASH to its bash.exe")


def epic_children(repo: str, epic: int) -> list[int]:
    if not GRAPH.exists():
        sys.exit(f"gather.py: needs the deliver skill's graph.sh ({GRAPH}); install ai-sdlc's deliver skill")
    try:
        out = subprocess.run([find_bash(), GRAPH.as_posix(), "--epic", str(epic)], env={**os.environ, "REPO": repo},
                             capture_output=True, text=True, encoding="utf-8", check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        sys.exit(f"gather.py: graph.sh failed for #{epic}: {getattr(e, 'stderr', e)}")
    children = []
    for line in out.splitlines()[1:]:
        cell = line.split("\t", 1)[0]
        if cell.isdigit() and int(cell) != epic:
            children.append(int(cell))
    return children


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repo", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--epic", type=int)
    g.add_argument("--issues")
    p.add_argument("--out", default="")
    a = p.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", a.repo or ""):
        sys.exit(f"error: --repo must be owner/name, not '{a.repo}'")
    root = HOME / a.repo.split("/")[0] / a.repo.split("/")[1]
    if a.epic:
        issues = [a.epic] + [n for n in epic_children(a.repo, a.epic) if n != a.epic]
    else:
        issues = [int(x.strip().lstrip("#")) for x in a.issues.split(",") if x.strip()]
    wanted = {str(n) for n in issues}

    slices = [r for r in read_csv(root / "usage.csv") if r.get("repo") == a.repo and r.get("issue") in wanted]
    slices.sort(key=lambda r: r.get("start", ""))
    decisions = [d for d in read_csv(root / "decisions.csv") if d.get("issue") in wanted]
    pictures = []
    for r in slices:
        d = root / r["issue"] / "usage" / f"{r['slice']}-img"
        for f in sorted(d.glob("*")) if d.exists() else []:
            if f.suffix.lower() in IMAGE_EXT and not DESIGN_NAME.search(f.stem):
                pictures.append({"slice": r["slice"], "file": str(f).replace("\\", "/"),
                                 "caption": re.sub(r"^\d+-", "", f.stem).replace("-", " ").replace("_", " ")})

    starts = [r["start"] for r in slices if r.get("start")]
    ends = [r["end"] for r in slices if r.get("end")]
    fp = [num(r.get("checks_first_pass")) for r in slices if r.get("checks_first_pass") not in (None, "")]
    shares = [num(r.get("test_line_share")) for r in slices if r.get("test_line_share") not in (None, "")]
    owner_ids = {d["id"] for d in decisions if d.get("by") == "owner"}
    agent_ids = {d["id"] for d in decisions if d.get("by") == "agent" and d.get("status") == "taken"}
    elapsed = None
    if starts and ends:
        t0 = dt.datetime.fromisoformat(min(starts).replace("Z", "+00:00"))
        t1 = dt.datetime.fromisoformat(max(ends).replace("Z", "+00:00"))
        elapsed = round((t1 - t0).total_seconds() / 86400, 1)

    # Nothing in the ledger for these issues (work from before it existed): every figure is
    # unrecorded (null), never 0.
    totals = {
        "slices": len(slices) if slices else None,
        "prs": len({r["pr"] for r in slices if r.get("pr")}) if slices else None,
        "cost_usd": total(slices, "total_cost", as_int=False),
        "elapsed_days": elapsed,
        "owner_turns": total(slices, "user_turns"),
        "agent_decisions": len(agent_ids) if decisions else total(slices, "auto_decisions"),
        "owner_decisions": len(owner_ids) if decisions else total(slices, "owner_decisions"),
        "review_bugs": total(slices, "review_confirmed"),
        "suppressions_added": total(slices, "suppressions_added"),
        "todos_added": total(slices, "todos_added"),
        "tests_added": total(slices, "tests_added"),
        "test_line_share": round(statistics.median(shares), 2) if shares else None,
        "warnings_new": total(slices, "warnings_new"),
        "runtime_errors": total(slices, "runtime_errors"),
        "first_pass_rate": round(sum(fp) / len(fp), 2) if fp else None,
    }
    out = {
        "repo": a.repo,
        "period": {"from": min(starts)[:10] if starts else None, "to": max(ends)[:10] if ends else None},
        "issues": [issue_info(a.repo, n) for n in issues],
        "slices": [{k: r.get(k, "") for k in ("issue", "slice", "pr", "pr_url", "pr_title", "summary", "start", "end",
                                              "total_cost", "images")} for r in slices],
        "decisions": [{k: d.get(k, "") for k in ("id", "issue", "class", "by", "status", "note")} for d in decisions],
        "pictures": pictures,
        "totals": totals,
        "not_in_ledger": sorted(wanted - {r["issue"] for r in slices}, key=int),
    }
    text = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(a.out)
    else:
        sys.stdout.reconfigure(errors="replace") if hasattr(sys.stdout, "reconfigure") else None
        print(text)


if __name__ == "__main__":
    main()
