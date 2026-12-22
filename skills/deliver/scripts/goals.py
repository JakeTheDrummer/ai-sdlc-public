#!/usr/bin/env python3
"""goals.py: the owner's goals, kept outside the repository, and their history (reference/goals.md).

  goals.py sync --repo O/N --source WHO [--checkout DIR] [--dry-run]
      give each goal without one a uid, then record what changed in <root>/goals/goals.yaml
      since the last run: one history event per goal that changed. Refuses, changing nothing,
      a label already used by another goal or a uid that is not one.
  goals.py backfill --repo O/N [--checkout DIR] [--apply]
      bring a repository's goals and records up to date: uids, history rebuilt from git while
      the goals were in the repository, the delivered tickets of finished goals, and goal_uid
      filled in the ledgers and run.md files. Without --apply it only shows the plan. Also
      moves .claude/product/goals.yaml to <root>/goals/ the first time.
  goals.py resolve --repo O/N <label|uid>      print "<uid> <label>"
  goals.py active --repo O/N [--checkout DIR]  the active goals in priority order, one a line (TSV):
      label, uid, slots (its harness slot pins, e.g. 2; blank: any), epics, outcome. Several may be
      active at once; each runs side by side with its own lanes (reference/goals.md).
  goals.py where --repo O/N [--checkout DIR]   print the goals file the skills read

Files under <root>/goals/: goals.yaml (the current goals), history.jsonl (append-only, one
event per line), ids.tsv (uid, label, created). Times come from the clock, or from git for
rebuilt events. --repo defaults to $REPO. Needs Python 3.9+ (and git, for backfill's history).
"""
from __future__ import annotations

import argparse, csv, datetime as dt, importlib.util, io, json, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ai_sdlc_deliver_state", HERE / "state.py")
state = importlib.util.module_from_spec(spec)
spec.loader.exec_module(state)
usage = state.usage

REPO_FILE = Path(".claude") / "product" / "goals.yaml"
STATUS_EVENT = {"active": "activated", "paused": "paused", "done": "done", "dropped": "dropped"}
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
UID = re.compile(r"[0-9A-HJKMNP-TV-Z]{26}")
LIMIT_KEYS = ("wip_limit", "budget")


def warn(msg: str):
    print(f"warning: {msg}")


def goals_dir(repo: str) -> Path:
    return usage.run_root(repo) / "goals"


def goals_file(repo: str, checkout: Path | None = None) -> Path:
    """The file the skills read: <root>/goals/goals.yaml, or before the move the repository's."""
    moved = goals_dir(repo) / "goals.yaml"
    if moved.is_file() or checkout is None:
        return moved
    return Path(checkout) / REPO_FILE


def new_uid(at: dt.datetime | None = None) -> str:
    """A ULID: 48 bits of milliseconds, 80 random bits, in Crockford's base 32."""
    ms = int((at or dt.datetime.now(dt.timezone.utc)).timestamp() * 1000)
    n = (ms << 80) | int.from_bytes(os.urandom(10), "big")
    return "".join(CROCKFORD[(n >> (5 * i)) & 31] for i in reversed(range(26)))


def label_of(goal: str) -> str:
    """A ledger's goal value as a label: "G1 (barebones app)" -> "G1"."""
    return (goal or "").split()[0] if (goal or "").split() else ""


# ---------- goals.yaml (the few fields the scripts need; no YAML library assumed) ----------

QUOTED = r'"(?:[^"\\]|\\.)*"|\'(?:[^\']|\'\')*\''


def scalar(text: str) -> str:
    s = text.strip()
    m = re.match(QUOTED, s)
    if m:
        q = m.group(0)
        if q[0] == "'":
            return q[1:-1].replace("''", "'")
        try:
            return json.loads(q)
        except ValueError:
            return q[1:-1]
    return "" if s.startswith("#") else re.split(r"\s+#", s)[0].strip()


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def flow_list(text: str) -> list[str]:
    items, i = [], text.index("[") + 1
    token = re.compile(r"\s*(" + QUOTED + r"|[^,\[\]\"'#][^,\[\]]*)?\s*([,\]])")
    while True:
        m = token.match(text, i)
        if not m:
            raise ValueError(f"cannot read the list: {text.strip()}")
        if m.group(1):
            items.append(scalar(m.group(1)))
        if m.group(2) == "]":
            return items
        i = m.end()


def value_of(rest: str, children: list[str]):
    """One key's value: a scalar (plain, quoted, | or >) or a list (flow or block)."""
    rest = rest.strip()
    if rest.startswith("#"):
        rest = ""
    body = [c for c in children if c.strip() and not c.lstrip().startswith("#")]
    if rest[:1] in ("|", ">"):
        return " ".join(c.strip() for c in children if c.strip())
    if rest.startswith("[") or (not rest and body and body[0].lstrip().startswith("[")):
        return flow_list("\n".join([rest] + body))
    if not rest and body and body[0].lstrip().startswith("-"):
        items: list[str] = []
        at = indent_of(body[0])
        for c in body:
            if indent_of(c) == at and c.lstrip().startswith("-"):
                items.append(c.lstrip()[1:].strip())
            else:
                items[-1] += " " + c.strip()
        return [scalar(i) for i in items]
    return scalar(" ".join([rest] + [c.strip() for c in body]))


def lines_of(text: str) -> list[str]:
    return text.replace("\r\n", "\n").expandtabs(2).split("\n")


def spans(lines: list[str]) -> tuple[list[tuple[int, int]], int]:
    """Each goal's (first line, end) in `lines`, and the column its "- " sits at."""
    start = next((i for i, l in enumerate(lines) if re.match(r"goals:(\s|$)", l)), None)
    if start is None:
        raise ValueError("no top-level `goals:` key")
    inline = lines[start][len("goals:"):].strip()
    if inline and not inline.startswith("#"):
        if flow_list(inline) == []:
            return [], 0
        raise ValueError("`goals:` must be a block list or []")
    end = start + 1
    while end < len(lines) and not (lines[end].strip() and indent_of(lines[end]) == 0
                                    and not lines[end].startswith(("-", "#"))):
        end += 1
    body = [l for l in lines[start + 1:end] if l.strip() and not l.lstrip().startswith("#")]
    if not body:
        return [], 0
    item_at = indent_of(body[0])
    firsts = [i for i in range(start + 1, end)
              if indent_of(lines[i]) == item_at and lines[i].lstrip().startswith("-")]
    out = []
    for k, first in enumerate(firsts):
        last = firsts[k + 1] if k + 1 < len(firsts) else end
        while last > first + 1 and not lines[last - 1].strip():
            last -= 1
        out.append((first, last))
    return out, item_at


def read_goals(text: str) -> list[dict]:
    """The goals in order: uid, id, outcome, status, epics, done_when, plus `_span` (its lines)
    and `_definition` (its block, word for word, from the "- ")."""
    lines = lines_of(text)
    found, item_at = spans(lines)
    goals = []
    for first, last in found:
        item = [lines[first].replace("-", " ", 1)] + lines[first + 1:last]
        head = next((l for l in item if l.strip() and not l.lstrip().startswith("#")), "")
        key_at = indent_of(head)
        goal, key, rest, children = {}, None, "", []
        for line in item + [" " * key_at + "end_of_goal:"]:
            m = re.match(r"([A-Za-z_][\w-]*):(?:\s+|$)(.*)$", line[key_at:]) if indent_of(line) == key_at else None
            if m:
                if key in ("uid", "id", "outcome", "status", "epics", "done_when", "slots"):
                    goal[key] = value_of(rest, children)
                key, rest, children = m.group(1), m.group(2), []
            else:
                children.append(line)
        if not goal.get("id"):
            raise ValueError("a goal has no id")
        goal["id"], goal["uid"] = str(goal["id"]), str(goal.get("uid") or "")
        goal["_span"] = (first, last)
        goal["_definition"] = "\n".join(l[item_at:].rstrip() for l in lines[first:last])
        goals.append(goal)
    return goals


def comparable(definition: str) -> str:
    """A definition without full-line comments or blank lines, for spotting real changes."""
    return "\n".join(l.rstrip() for l in definition.split("\n")
                     if l.strip() and not l.lstrip().startswith("#"))


def status_in(definition: str) -> str:
    m = re.search(r"^\s+status:\s*(\S+)", definition or "", re.M)
    return scalar(m.group(1)) if m else ""


def with_uids(text: str, uids: dict[int, str]) -> str:
    """The file's text with `uid:` added as the first key of the goals at those positions."""
    lines = lines_of(text)
    found, item_at = spans(lines)
    for k in sorted(uids, reverse=True):
        first = found[k][0]
        rest = lines[first][item_at + 1:].lstrip()
        new = [" " * item_at + f"- uid: {uids[k]}"]
        if rest:
            new.append(" " * (item_at + 2) + rest)
        lines[first:first + 1] = new
    return "\n".join(lines)


def without_limits(text: str) -> tuple[str, list[str]]:
    """The file without its top-level wip_limit and budget keys, and the lines taken out."""
    lines, kept, taken, inside = lines_of(text), [], [], False
    for line in lines:
        top = bool(line.strip()) and indent_of(line) == 0 and not line.startswith("#")
        if top:
            inside = any(re.match(rf"{k}:(\s|$)", line) for k in LIMIT_KEYS)
        (taken if inside else kept).append(line)
    while taken and not taken[-1].strip():
        kept.append(taken.pop())
    return "\n".join(kept), taken


# ---------- history ----------

def read_history(repo: str) -> list[dict]:
    path = goals_dir(repo) / "history.jsonl"
    out = []
    for line in state.read_text(path)[0].splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("uid"):
            out.append(e)
    return sorted(out, key=lambda e: e.get("ts", ""))


def latest(history: list[dict]) -> dict[str, dict]:
    out = {}
    for e in history:
        out[e["uid"]] = e
    return out


def labels(history: list[dict]) -> dict[str, str]:
    """Every label ever used, with the uid it belongs to."""
    out = {}
    for e in history:
        if e.get("id"):
            out.setdefault(e["id"], e["uid"])
    return out


def ids_rows(history: list[dict]) -> list[str]:
    first, last = {}, {}
    for e in history:
        first.setdefault(e["uid"], e.get("ts", ""))
        last[e["uid"]] = e.get("id", "")
    return [f"{u}\t{last[u]}\t{first[u]}" for u in first]   # in the order goals first appeared


def write_ids(repo: str, history: list[dict]):
    state.write_text(goals_dir(repo) / "ids.tsv", "# uid\tid\tcreated\n" + "".join(
        r + "\n" for r in ids_rows(history)))


def append_history(repo: str, events: list[dict]):
    path = goals_dir(repo) / "history.jsonl"
    text, eol = state.read_text(path)
    text += "" if not text or text.endswith("\n") else "\n"
    state.write_text(path, text + "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), eol)


def tickets_for(repo: str, uid: str, label: str) -> list[dict]:
    """What was delivered under a goal: issues and PRs from usage.csv, oldest first."""
    rows = usage.read_csv(usage.run_root(repo) / "usage.csv")
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: r.get("start", "")):
        mine = r.get("goal_uid") == uid if r.get("goal_uid") else label_of(r.get("goal", "")) == label
        if mine and r.get("issue") and r["issue"] not in seen:
            seen.add(r["issue"])
            t = {"issue": int(r["issue"]) if r["issue"].isdigit() else r["issue"]}
            if r.get("pr", "").isdigit():
                t["pr"] = int(r["pr"])
            out.append(t)
    return out


def event(repo: str, uid: str, label: str, kind: str, source: str, definition: str,
          ts: str = "", tickets: list[dict] | None = None) -> dict:
    e = {"ts": ts or state.stamp(), "repo": repo, "uid": uid, "id": label, "event": kind,
         "status": status_in(definition), "source": source, "definition": definition}
    if kind in ("done", "dropped"):
        e["tickets"] = tickets if tickets is not None else tickets_for(repo, uid, label)
    return e


def change(prev: dict | None, goal: dict) -> str:
    """The event a goal's new definition makes, or "" when nothing changed."""
    if prev is None or prev.get("event") == "removed":
        return "created" if prev is None else STATUS_EVENT.get(goal.get("status", ""), "edited")
    if comparable(prev.get("definition", "")) == comparable(goal["_definition"]) and prev.get("id") == goal["id"]:
        return ""
    if goal.get("status") != prev.get("status"):
        return STATUS_EVENT.get(goal.get("status", ""), "edited")
    return "edited"


# ---------- sync ----------

def problems_with(goals: list[dict], used: dict[str, str]) -> list[str]:
    out, uids, names = [], {}, {}
    for g in goals:
        gid, uid = g["id"], g["uid"]
        if gid in names:
            out.append(f"{gid}: two goals have this label")
        names[gid] = uid
        if uid:
            if not UID.fullmatch(uid):
                out.append(f"{gid}: uid {uid!r} is not one goals.py made (26 characters, Crockford base 32)")
            if uid in uids:
                out.append(f"{gid}: uid {uid} is also {uids[uid]}'s; a uid belongs to one goal")
            uids[uid] = gid
        owner = used.get(gid)
        if owner and owner != uid:
            if not uid:
                out.append(f"{gid}: has no uid, but {gid} is the label of {owner}. If this is that goal, "
                           f"put back `uid: {owner}`; if not, give it a new label (labels are never reused)")
            else:
                out.append(f"{gid}: the label already belongs to {owner}, and a label is never reused "
                           "(a goal's uid never changes either)")
    return out


def sync(repo: str, source: str, checkout: Path | None, dry_run: bool) -> int:
    path = goals_dir(repo) / "goals.yaml"
    if not path.is_file():
        if checkout and (checkout / REPO_FILE).is_file():
            print(f"goals: still in the repository ({REPO_FILE.as_posix()}); move them with "
                  f"`goals.py backfill --repo {repo}`, then sync")
        else:
            print(f"goals: none yet ({path})")
        return 0
    if checkout and (checkout / REPO_FILE).is_file():
        warn(f"{REPO_FILE.as_posix()} is in the repository too; it is not read (the goals are in {path}). "
             "Delete it from the repository, keeping its wip_limit and budget with the harness's machine.py set")
    text, eol = state.read_text(path)
    try:
        goals = read_goals(text)
    except ValueError as e:
        print(f"goals: cannot read {path}: {e}")
        return 1
    history = read_history(repo)
    known, used = latest(history), labels(history)
    problems = problems_with(goals, used)
    if problems:
        print("goals: nothing recorded, because:")
        for p in problems:
            print(f"  - {p}")
        return 1
    missing = {k: new_uid() for k, g in enumerate(goals) if not g["uid"]}
    if missing:
        text = with_uids(text, missing)
        goals = read_goals(text)
    events, present = [], set()
    for g in goals:
        present.add(g["uid"])
        kind = change(known.get(g["uid"]), g)
        if kind:
            events.append(event(repo, g["uid"], g["id"], kind, source, g["_definition"]))
    for uid, prev in known.items():
        if uid not in present and prev.get("event") != "removed":
            events.append(event(repo, uid, prev.get("id", ""), "removed", source, ""))
    said = ", ".join(f"{e['id']} {e['event']}" for e in events) or "no change"
    if dry_run:
        print(f"goals (dry run, nothing written): {said}" + (f"; {len(missing)} uid(s) to add" if missing else ""))
        return 0
    if missing:
        state.write_text(path, text, eol)
    if events:
        append_history(repo, events)
        write_ids(repo, history + events)
    print(f"goals: {said}")
    return 0


# ---------- backfill ----------

def git(checkout: Path, *args: str) -> str | None:
    p = subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.stdout if p.returncode == 0 else None


def from_git(repo: str, checkout: Path, uid_of: dict[str, str]) -> list[dict]:
    """History events from each commit that changed the repository's goals.yaml, oldest first.
    `uid_of` maps labels to uids; labels it lacks get a uid created at their first commit."""
    log = git(checkout, "log", "--reverse", "--format=%H%x09%aI", "--", REPO_FILE.as_posix())
    if not log:
        return []
    events, before = [], {}
    for line in log.splitlines():
        sha, _, when = line.partition("\t")
        at = dt.datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
        ts = at.strftime("%Y-%m-%dT%H:%M:%SZ")
        text = git(checkout, "show", f"{sha}:{REPO_FILE.as_posix()}")
        try:
            goals = read_goals(text) if text is not None else []
        except ValueError as e:
            warn(f"git {sha[:7]}: goals.yaml unreadable, skipped: {e}")
            continue
        now = {}
        for g in goals:
            uid = g["uid"] or uid_of.setdefault(g["id"], new_uid(at))
            uid_of.setdefault(g["id"], uid)
            prev = before.get(g["id"])
            kind = change(prev, dict(g, uid=uid))
            now[g["id"]] = {"id": g["id"], "uid": uid, "definition": g["_definition"],
                            "status": g.get("status", ""), "event": kind or (prev or {}).get("event")}
            if kind:
                events.append(event(repo, uid, g["id"], kind, f"git {sha[:7]}", g["_definition"], ts))
        for gid, prev in before.items():
            if gid not in now and prev.get("event") != "removed":
                events.append(event(repo, prev["uid"], gid, "removed", f"git {sha[:7]}", "", ts))
        before = now
    return events


class Changes:
    """Files to write, kept until --apply; each is backed up before it changes."""

    def __init__(self):
        self.files: dict[Path, tuple[str, str]] = {}
        self.notes: list[str] = []

    def put(self, path: Path, text: str, eol: str = "\n"):
        self.files[path] = (text, eol)

    def apply(self, backup: Path, roots: list[Path]):
        for path, (text, eol) in self.files.items():
            if path.exists():
                rel = next((path.relative_to(r) for r in roots if r in path.parents), Path(path.name))
                dest = backup / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
            state.write_text(path, text, eol)


def plan_csv(path: Path, repo: str, uid_of: dict[str, str], unmatched: set[str], changes: Changes) -> int:
    fields, rows, eol = state.read_rows(path)
    n = 0
    for r in rows:
        if r.get("repo", repo) != repo or r.get("goal_uid"):
            continue
        label = label_of(r.get("goal", ""))
        if label in uid_of:
            r["goal_uid"] = uid_of[label]
            n += 1
        elif label:
            unmatched.add(f"{path.name}: {r.get('goal')}")
    if n:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=fields + (["goal_uid"] if "goal_uid" not in fields else []),
                           extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
        changes.put(path, buf.getvalue(), eol)
    return n


def plan_sessions(path: Path, uid_of: dict[str, str], unmatched: set[str], changes: Changes) -> int:
    text, eol = state.read_text(path)
    if not text:
        return 0
    out, n = [], 0
    for line in text.rstrip("\n").split("\n"):
        p = line.split("\t")
        if line.startswith("#"):
            out.append("# ts\tsession\tgoal\tgoal_uid" if len(p) < 4 else line)
            continue
        label = label_of(p[2]) if len(p) > 2 else ""
        if len(p) < 4 or not p[3]:
            p = (p + ["", "", ""])[:3] + [uid_of.get(label, "")]
            if label and not p[3]:
                unmatched.add(f"{path.name}: {label}")
            n += bool(p[3])
        out.append("\t".join(p))
    if n:
        changes.put(path, "\n".join(out) + "\n", eol)
    return n


def plan_events(path: Path, uid_of: dict[str, str], unmatched: set[str], changes: Changes) -> int:
    text, eol = state.read_text(path)
    out, n = [], 0
    for line in text.split("\n"):
        try:
            e = json.loads(line) if line.strip() else None
        except ValueError:
            e = None
        if isinstance(e, dict) and e.get("goal") and not e.get("goal_uid") and line.rstrip().endswith("}"):
            label = label_of(str(e["goal"]))
            if label in uid_of:
                line = line.rstrip()[:-1] + f',"goal_uid":"{uid_of[label]}"}}'
                n += 1
            else:
                unmatched.add(f"{path.name}: {e['goal']}")
        out.append(line)
    if n:
        changes.put(path, "\n".join(out), eol)
    return n


def plan_runs(root: Path, uid_of: dict[str, str], unmatched: set[str], changes: Changes) -> int:
    n = 0
    for run_md in sorted(root.glob("*/run.md")):
        text, eol = state.read_text(run_md)
        if re.search(r"^- Goal uid:", text, re.M):
            continue
        m = re.search(r"^- Goal:[ \t]*(.*)$", text, re.M)
        label = label_of(m.group(1).split("<!--")[0]) if m else ""
        if not label:
            continue
        if label not in uid_of:
            unmatched.add(f"{run_md.parent.name}/run.md: {label}")
            continue
        changes.put(run_md, text[:m.end()] + f"\n- Goal uid: {uid_of[label]}" + text[m.end():], eol)
        n += 1
    return n


def backfill(repo: str, checkout: Path, apply: bool) -> int:
    root, gdir = usage.run_root(repo), goals_dir(repo)
    moved = gdir / "goals.yaml"
    moving = not moved.is_file()
    source = checkout / REPO_FILE if moving else moved
    if not source.is_file():
        print(f"backfill: no goals at {moved} or {checkout / REPO_FILE}; nothing to do")
        return 0
    history = read_history(repo)
    uid_of = {gid: uid for gid, uid in labels(history).items()}
    text, eol = state.read_text(source)
    try:
        current = read_goals(text)
    except ValueError as e:
        print(f"backfill: cannot read {source}: {e}")
        return 1
    for g in current:
        if g["uid"]:
            uid_of.setdefault(g["id"], g["uid"])

    events = []
    if not any(str(e.get("source", "")).startswith("git ") for e in history):
        events += from_git(repo, checkout, uid_of)
    missing = {k: uid_of.setdefault(g["id"], new_uid()) for k, g in enumerate(current) if not g["uid"]}
    problems = problems_with([dict(g, uid=g["uid"] or uid_of[g["id"]]) for g in current], labels(history))
    if problems:
        print("backfill: nothing changed, because:")
        for p in problems:
            print(f"  - {p}")
        return 1
    new_text = with_uids(text, missing) if missing else text
    limits: list[str] = []
    if moving:
        new_text, limits = without_limits(new_text)
    goals = read_goals(new_text)

    imported = {e["uid"] for e in history if e.get("event") == "imported"}
    has_events = {e["uid"] for e in history + events}
    for g in goals:
        if g["uid"] not in imported and (moving or g["uid"] not in has_events):
            events.append(event(repo, g["uid"], g["id"], "imported", "import", g["_definition"]))

    changes, unmatched = Changes(), set()
    if moving or missing:
        changes.put(moved, new_text.rstrip("\n") + "\n", eol)
    if events:
        all_events = sorted(history + events, key=lambda e: e.get("ts", ""))
        hist_path = gdir / "history.jsonl"
        old, heol = state.read_text(hist_path)
        old += "" if not old or old.endswith("\n") else "\n"
        changes.put(hist_path, old + "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), heol)
        changes.put(gdir / "ids.tsv", "# uid\tid\tcreated\n" + "".join(r + "\n" for r in ids_rows(all_events)))

    filled = {
        "usage.csv": plan_csv(root / "usage.csv", repo, uid_of, unmatched, changes),
        "usage-all.csv": plan_csv(usage.HOME / "usage-all.csv", repo, uid_of, unmatched, changes),
        "director.csv": plan_csv(root / "director.csv", repo, uid_of, unmatched, changes),
        "director-all.csv": plan_csv(usage.HOME / "director-all.csv", repo, uid_of, unmatched, changes),
        "director-sessions.tsv": plan_sessions(root / "deliver" / "director-sessions.tsv", uid_of, unmatched, changes),
        "events.jsonl": plan_events(root / "events.jsonl", uid_of, unmatched, changes),
        "run.md": plan_runs(root, uid_of, unmatched, changes),
    }

    head = "backfill" if apply else "backfill (plan only; run again with --apply to write it)"
    print(f"{head}: {repo}")
    if moving:
        print(f"  move: {REPO_FILE.as_posix()} -> {moved}")
    for k, uid in sorted(missing.items()):
        print(f"  uid: {current[k]['id']} = {uid}")
    for e in events:
        extra = f" ({len(e['tickets'])} tickets)" if "tickets" in e else ""
        print(f"  history: {e['ts']} {e['id']} {e['event']} [{e['source']}]{extra}")
    for name, n in filled.items():
        if n:
            print(f"  goal_uid: {n} in {name}")
    for u in sorted(unmatched):
        print(f"  not matched (left blank): {u}")
    if not (changes.files or events):
        print("  nothing to change")
    if apply and changes.files:
        backup = gdir / f"backup-{state.stamp().replace(':', '')}"
        changes.apply(backup, [root, usage.HOME])
        print(f"  written; the files as they were are in {backup}")
    if moving and (apply or not changes.files):
        print("  in the repository, in one PR the owner merges:")
        print(f"    - delete {REPO_FILE.as_posix()}")
        if limits:
            print("    - not in the project: set these on this machine (the harness's machine.py set lanes=... spend.per_day_usd=...):")
            for l in limits:
                print(f"        {l}")
    return 0


# ---------- commands ----------

def resolve(repo: str, key: str) -> int:
    text, _ = state.read_text(goals_dir(repo) / "ids.tsv")
    for line in text.splitlines():
        p = line.split("\t")
        if not line.startswith("#") and len(p) >= 2 and key in (p[0], p[1]):
            print(f"{p[0]} {p[1]}")
            return 0
    print(f"resolve: no goal {key!r} in {goals_dir(repo) / 'ids.tsv'}", file=sys.stderr)
    return 1


def active(repo: str, checkout: Path) -> int:
    """The active goals, in the file's order (their priority), with their slot pins."""
    path = goals_file(repo, checkout)
    if not path.exists():
        print(f"active: no goals file ({path})", file=sys.stderr)
        return 0
    try:
        found = read_goals(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        print(f"active: {path}: {e}", file=sys.stderr)
        return 1
    pinned: dict[int, str] = {}
    print("label\tuid\tslots\tepics\toutcome")
    for g in found:
        if str(g.get("status") or "") != "active":
            continue
        raw = g.get("slots")
        raw = raw if isinstance(raw, list) else ([raw] if raw not in (None, "") else [])
        slots = state.slots_of(raw)
        if len(slots) != len(raw):
            print(f"warning: {g['id']}: slots takes slot numbers such as [2]; ignored: {raw}", file=sys.stderr)
        for k in slots:
            if k in pinned:
                print(f"warning: {g['id']} and {pinned[k]} are both pinned to slot {k}: the first gets it", file=sys.stderr)
            pinned.setdefault(k, g["id"])
        epics = " ".join(f"#{str(e).lstrip('#')}" for e in (g.get("epics") if isinstance(g.get("epics"), list)
                                                            else [g["epics"]] if g.get("epics") else []))
        print("\t".join([g["id"], g["uid"], ",".join(map(str, slots)), epics,
                         " ".join(str(g.get("outcome") or "").split())]))
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="goals.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=os.environ.get("REPO", ""))
    common.add_argument("--checkout", default="", help="the repo's checkout (default: the current one)")
    s = sub.add_parser("sync", parents=[common])
    s.add_argument("--source", required=True, help="who changed them: shaping, director, bridge, tick")
    s.add_argument("--dry-run", action="store_true")
    b = sub.add_parser("backfill", parents=[common])
    b.add_argument("--apply", action="store_true")
    r = sub.add_parser("resolve", parents=[common])
    r.add_argument("key")
    sub.add_parser("where", parents=[common])
    sub.add_parser("active", parents=[common])
    return ap


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    a = parser().parse_args(argv)
    if a.repo.count("/") != 1:
        sys.exit("--repo owner/name is required")
    checkout = Path(usage.local_path(a.checkout) if a.checkout else
                    usage.sh("git", "rev-parse", "--show-toplevel").strip() or os.getcwd())
    if a.cmd == "sync":
        return sync(a.repo, a.source, checkout, a.dry_run)
    if a.cmd == "backfill":
        return backfill(a.repo, checkout, a.apply)
    if a.cmd == "resolve":
        return resolve(a.repo, a.key)
    if a.cmd == "active":
        return active(a.repo, checkout)
    print(goals_file(a.repo, checkout))
    return 0


if __name__ == "__main__":
    sys.exit(main())
