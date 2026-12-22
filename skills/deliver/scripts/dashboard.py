#!/usr/bin/env python3
"""dashboard.py: the mechanical steps of a /deliver dashboard refresh (reference/dashboard.md).

  dashboard.py refresh --repo O/N [--checkout DIR] [--checks-passed G1=<k>]... [--no-audit]
      goals.csv with its check counts; the director's own usage; the rollup; the ledger audit;
      the pictures to upload and images-up.csv; staging. Prints what to upload. Only the
      artifact calls are left.
  dashboard.py pictures --repo O/N NAME=URL...    record uploaded pictures, rewrite images-up.csv, restage
  dashboard.py goals --repo O/N [--checks-passed G1=<k>]...    goals.csv alone
  dashboard.py clean --repo O/N                   remove the staged copy

A goal's checks met = its "#<n> closed" entries whose issue is closed (read with gh), plus the
number of its "check:" entries you ran and saw pass this tick (--checks-passed; never run here).
A done goal has all of them. --repo defaults to $REPO. Needs Python 3.9+, bash and gh.
"""
from __future__ import annotations

import argparse, hashlib, importlib.util, json, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ai_sdlc_deliver_state", HERE / "state.py")
state = importlib.util.module_from_spec(spec)
spec.loader.exec_module(state)
usage = state.usage
spec = importlib.util.spec_from_file_location("ai_sdlc_deliver_goals", HERE / "goals.py")
goals_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(goals_mod)
read_goals = goals_mod.read_goals

RUN_SH = state.USAGE.parent / "run.sh"
PAGE = HERE.parent / "dashboard" / "index.html"
GOAL_FIELDS = state.usage.GOAL_FIELDS   # ... uid, then lanes_running, lanes_parked, lanes_waiting, lanes_done
LANE_COUNTS = {"lanes_running": ("running", "handover"), "lanes_parked": ("parked",),
               "lanes_waiting": ("waiting-merge",), "lanes_done": ("done",)}
PICTURE_FIELDS = ["repo", "issue", "slice", "url", "caption"]
UPLOADS = ["slices.csv", "director.csv", "decisions.csv", "goals.csv", "lanes.csv", "images-up.csv"]
SLICES_WITH_PICTURES, PICTURES_PER_SLICE = 60, 2


def warn(msg: str):
    print(f"warning: {msg}")


# ---------- goals.csv ----------

def as_list(v) -> list[str]:
    return v if isinstance(v, list) else ([v] if v else [])


def issue_closed(repo: str, number: str) -> bool | None:
    """None when gh could not say."""
    try:
        p = subprocess.run(["gh", "issue", "view", number, "--repo", repo, "--json", "state", "--jq", ".state"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout.strip().upper() == "CLOSED" if p.returncode == 0 else None


def goal_rows(repo: str, goals: list[dict], old: list[dict], passed: dict[str, int], closed=None,
              lanes: list[dict] | None = None) -> list[dict]:
    """One row per goal; with `lanes` (state.all_lanes), each goal's lanes counted by status, so
    goals delivered side by side show their own progress."""
    closed = closed or issue_closed
    before = {r.get("id"): r for r in old}
    seen: dict[str, bool | None] = {}
    rows = []
    for g in goals:
        gid, status = str(g["id"]), str(g.get("status") or "")
        was = before.get(gid, {})
        checks = as_list(g.get("done_when"))
        if status == "done":
            met = len(checks)
        elif status == "dropped":
            met = was.get("checks_met") or 0
        else:
            met, commands, unknown = 0, 0, False
            for c in checks:
                m = re.match(r"#(\d+)\s+closed\b", str(c).strip())
                if m:
                    n = m.group(1)
                    if n not in seen:
                        seen[n] = closed(repo, n)
                    unknown = unknown or seen[n] is None
                    met += bool(seen[n])
                elif str(c).strip().startswith("check:"):
                    commands += 1
                else:
                    warn(f"{gid}: done_when entry is neither \"#<n> closed\" nor \"check: …\": {c}")
            met += min(passed.get(gid, 0), commands)
            if unknown:
                met = was.get("checks_met") or ""
                warn(f"{gid}: gh could not read an issue's state; checks_met kept as {met or 'blank'}")
        epics = " ".join(f"#{str(e).lstrip('#')}" for e in as_list(g.get("epics")))
        row = {"repo": repo, "id": gid, "outcome": " ".join(str(g.get("outcome") or "").split()),
               "status": status, "epics": epics, "checks_met": str(met), "checks_total": str(len(checks))}
        if g.get("uid"):
            row["uid"] = str(g["uid"])
        same = all(was.get(k) == v for k, v in row.items())
        row["updated"] = was.get("updated") if same and was.get("updated") else state.stamp()
        if lanes is not None:   # counts, not part of the goal's definition: they never move `updated`
            mine = [r for r in lanes if r.get("goal") == gid]
            row.update({k: str(sum(r.get("status") in v for r in mine)) for k, v in LANE_COUNTS.items()})
        rows.append(row)
    return rows


def write_goals(repo: str, checkout: Path, passed: dict[str, int]) -> bool:
    source = goals_mod.goals_file(repo, checkout)   # <root>/goals/, or the repo's before the move
    path = state.deliver_dir(repo) / "goals.csv"
    if not source.is_file():
        print(f"goals.csv: left as it is (no {source})")
        return False
    try:
        goals = read_goals(source.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        warn(f"goals.csv left as it is: {source}: {e}")
        return False
    unknown = sorted(set(passed) - {str(g["id"]) for g in goals})
    if unknown:
        warn(f"--checks-passed names no goal: {', '.join(unknown)}")
    _, old, eol = state.read_rows(path)
    rows = goal_rows(repo, goals, old, passed, lanes=state.all_lanes(repo, state.current_doc(repo)))
    state.write_rows(path, rows, GOAL_FIELDS, eol)
    counts = ", ".join(f"{r['id']} {r['checks_met'] or '?'}/{r['checks_total']}"
                       + (f" ({r['lanes_running']} running)" if r.get("lanes_running", "0") != "0" else "")
                       for r in rows)
    print(f"goals.csv: {counts or 'no goals'}")
    return True


# ---------- pictures ----------

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def kept_pictures(out: Path) -> list[dict]:
    """At most 2 pictures of each of the 60 newest slices that have any, with their sha256."""
    _, rows, _ = state.read_rows(out / "images.csv")   # the rollup lists the newest slices first
    per_slice: dict[tuple, int] = {}
    kept = []
    for r in rows:
        key = (r.get("repo"), r.get("issue"), r.get("slice"))
        if key not in per_slice and len(per_slice) >= SLICES_WITH_PICTURES:
            continue
        if per_slice.get(key, 0) >= PICTURES_PER_SLICE:
            continue
        path = Path(usage.local_path(r.get("file", "")))
        if not path.is_file():
            warn(f"picture missing, left out: {r.get('file')}")
            continue
        per_slice[key] = per_slice.get(key, 0) + 1
        sha = sha256(path)
        kept.append(dict(r, sha=sha, name=sha[:12] + path.suffix.lower()))
    return kept


def uploaded(repo: str) -> dict[str, str]:
    """sha256 -> url, from <root>/dashboard-assets.tsv."""
    text, _ = state.read_text(usage.run_root(repo) / "dashboard-assets.tsv")
    return {p[0]: p[1] for p in (l.split("\t") for l in text.splitlines()) if len(p) >= 2 and p[0]}


def pictures_csv(repo: str, out: Path) -> list[dict]:
    """Write images-up.csv from the cache; return the kept pictures still to upload."""
    kept, urls = kept_pictures(out), uploaded(repo)
    rows = [dict(p, url=urls[p["sha"]]) for p in kept if p["sha"] in urls]
    state.write_rows(out / "images-up.csv", rows, PICTURE_FIELDS)
    pending = {p["sha"]: p for p in kept if p["sha"] not in urls}
    print(f"pictures: {len(rows)} in images-up.csv, {len(pending)} to upload")
    return list(pending.values())


def blob_url(value: str) -> str:
    # Git Bash rewrites an argument holding "/_blob/..." into a Windows path: take the tail back.
    if value.startswith("https://"):
        return value
    m = re.search(r"_blob/[A-Za-z0-9_-]+$", value)
    if not m:
        sys.exit(f"pictures: not an uploaded asset's url: {value!r}")
    return "/" + m.group(0)


def record_uploads(repo: str, out: Path, pairs: list[str]):
    kept = kept_pictures(out)
    by_name = {}
    for p in kept:
        by_name[p["name"]] = by_name[p["name"].rsplit(".", 1)[0]] = p
    path = usage.run_root(repo) / "dashboard-assets.tsv"
    have = uploaded(repo)
    add = []
    for pair in pairs:
        name, eq, url = pair.partition("=")
        picture = by_name.get(re.split(r"[\\/]", name)[-1])
        if not eq or not picture:
            sys.exit(f"pictures: takes <staged name>=<url>; no picture to upload is called {name!r}")
        if picture["sha"] not in have:
            have[picture["sha"]] = blob_url(url)
            add.append(f"{picture['sha']}\t{have[picture['sha']]}\t{picture['file']}")
    if add:
        text, eol = state.read_text(path)
        text += "" if not text or text.endswith("\n") else "\n"
        state.write_text(path, text + "\n".join(add) + "\n", eol)
    print(f"pictures: {len(add)} recorded in {path.name}")


# ---------- staging ----------

def find_bash() -> str:
    if os.name == "nt":   # not System32's WSL bash: take the one Git ships
        git = shutil.which("git")
        for up in Path(git).resolve().parents if git else []:
            if (up / "bin" / "bash.exe").is_file():
                return str(up / "bin" / "bash.exe")
    bash = shutil.which("bash")
    if not bash:
        sys.exit("bash not found")
    return bash


def run_sh(repo: str, checkout: Path, *args: str) -> str:
    p = subprocess.run([find_bash(), RUN_SH.as_posix(), *args], cwd=checkout,
                       env=dict(os.environ, REPO=repo), capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        sys.exit(f"run.sh {args[0]} failed: {(p.stderr or p.stdout).strip()}")
    return p.stdout.strip()


def stage(repo: str, checkout: Path, out: Path, pending: list[dict]):
    staged = Path(run_sh(repo, checkout, "stage", out.as_posix(), "dashboard").splitlines()[-1])
    if pending:
        (staged / "pictures").mkdir(exist_ok=True)
        for p in pending:
            shutil.copy2(usage.local_path(p["file"]), staged / "pictures" / p["name"])
    print(f"staged: {staged.as_posix()}")
    if pending:
        print("upload these pictures first, then record them with `dashboard.py pictures` "
              f"(--repo {repo} <name>=<url> …):")
        for p in pending:
            print(f"  {(staged / 'pictures' / p['name']).as_posix()}")
        print("then upload the data files:")
    else:
        print("upload:")
    for name in UPLOADS:
        if (staged / name).is_file():
            print(f"  {(staged / name).as_posix()}")


# ---------- commands ----------

def usage_step(checkout: Path, *args: str, required: bool = False):
    p = subprocess.run([sys.executable, str(state.USAGE), *args], cwd=checkout, capture_output=True,
                       text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    if p.stdout.strip():
        print(p.stdout.strip())
    if p.returncode:
        why = (p.stderr.strip().splitlines() or ["no message"])[-1]
        if required:
            sys.exit(f"usage {args[0]} failed, nothing staged: {why}")
        warn(f"usage {args[0]} failed (carrying on): {why}")


def page_version(text: str | None = None) -> str:
    """The page's version and a hash of its text, so a page changed without a new version
    still counts as changed."""
    text = PAGE.read_text(encoding="utf-8") if text is None else text
    m = re.search(r'<meta name="ai-sdlc-dashboard-page" content="([^"]+)"', text)
    return f"{m.group(1) if m else 'unknown'}+{hashlib.sha256(text.encode('utf-8')).hexdigest()[:8]}"


def builds_a_slice(repo: str) -> bool:
    """This session marked a slice's stage and is no registered director. Registering it now
    would move its calls out of the slice."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not session or session in usage.director_sessions(repo):
        return False
    return any(mark["session"] == session
               for f in usage.run_root(repo).glob("*/usage-marks.tsv")
               for mark in usage.read_marks(f.parent))


def refresh(a, checkout: Path):
    out = usage.run_root(a.repo) / "dashboard"
    write_goals(a.repo, checkout, a.passed)   # before the rollup, which copies goals.csv
    if builds_a_slice(a.repo):
        print("usage director: skipped, this session's calls belong to the slice it built")
    else:
        usage_step(checkout, "director", "--repo", a.repo)
    usage_step(checkout, "rollup", "--repo", a.repo, "--out", out.as_posix(), required=True)
    if not a.no_audit:
        usage_step(checkout, "audit", "--repo", a.repo)
    stage(a.repo, checkout, out, pictures_csv(a.repo, out))
    print(f"page_version: {page_version()}")
    print(f"updated.at: {state.stamp()}")


def checks_passed(pairs: list[str]) -> dict[str, int]:
    out = {}
    for pair in pairs:
        gid, eq, k = pair.partition("=")
        if not eq or not k.isdigit():
            sys.exit(f"--checks-passed takes <goal id>=<number>, got {pair!r}")
        out[gid] = int(k)
    return out


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="dashboard.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=os.environ.get("REPO", ""))
    common.add_argument("--checkout", default="", help="the repo's checkout (default: the current one)")
    for name in ("refresh", "goals"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("--checks-passed", action="append", default=[])
        if name == "refresh":
            p.add_argument("--no-audit", action="store_true")
    pictures = sub.add_parser("pictures", parents=[common])
    pictures.add_argument("pairs", nargs="+")
    sub.add_parser("clean", parents=[common])
    return ap


def main(argv: list[str] | None = None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    a = parser().parse_args(argv)
    if a.repo.count("/") != 1:
        sys.exit("--repo owner/name is required")
    checkout = Path(usage.local_path(a.checkout) if a.checkout else usage.sh("git", "rev-parse", "--show-toplevel").strip()
                    or os.getcwd())
    if a.cmd in ("refresh", "goals"):
        a.passed = checks_passed(a.checks_passed)
    if a.cmd == "refresh":
        refresh(a, checkout)
    elif a.cmd == "goals":
        write_goals(a.repo, checkout, a.passed)
    elif a.cmd == "pictures":
        out = usage.run_root(a.repo) / "dashboard"
        record_uploads(a.repo, out, a.pairs)
        stage(a.repo, checkout, out, pictures_csv(a.repo, out))
        print(f"updated.at: {state.stamp()}")
    else:
        print(run_sh(a.repo, checkout, "stage", "--clean", "dashboard"))


if __name__ == "__main__":
    main()
