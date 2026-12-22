#!/usr/bin/env python3
"""state.py: record the /deliver director's lane changes and log lines, timed by the clock.

Writes <root>/deliver/state.md, lanes.csv and state.json (layouts: reference/state.md; the schema
of state.json: ../schema/state.schema.json; Bridge reads them). Every timestamp comes from this
machine's clock (UTC): no command takes one. Every call writes state.json; the first call on a
folder that has none fills it from state.md's Now section (the only time state.md is read for it).

  state.py lane --repo O/N --issue N [--goal LABEL] [--slice S] [--lane K] [--slot K] [--status S]
                [--on IDS] [--stage S] [--session ID] [--name NAME] [--pr N] [--model M] [--reason R]
                [--log TEXT]... [--tick]
      add or change one lane's row in both files. Only what you pass changes; Stage is read from
      the run's run.json (run-<slice>.json) when not passed; Since moves only when the status changes.
      A lane belongs to one goal: a new row takes --goal, or the one goal being delivered.
  state.py log --repo O/N TEXT... [--tick]          append Log lines
  state.py now --repo O/N [--goal LABEL|none] [--add-goal LABEL]... [--drop-goal LABEL]... [--by director|next]
               [--launch proposed|approved|none] [--proposal FILE]
               [--auto-merge on|off|paused [--auto-merge-reason TEXT]] [--dispatching on|stopped|budget]
               [--spend USD] [--limit USD] [--log TEXT]... [--tick]
      change the Now section's lines and their state.json fields together; --tick writes "Last tick".
      --goal sets the one goal being delivered; --add-goal/--drop-goal add or remove one of several
      side by side; --by says who picks its tickets (director, the default, or /deliver next). Each
      goal's slot pins come from goals.yaml (slots:). A Now line no option touches keeps its words.

Read only (they write nothing):
  state.py lanes --repo O/N [--goal LABEL] [--status S[,S]] [--by-goal]
      the lanes as TSV with each one's goal (a row without one: its run.md's Goal, else the first
      goal in Now); --by-goal prints one line of counts per goal instead.
  state.py busy --repo O/N --goal LABEL [--slot K] [--session ID]
      what stops this session picking LABEL's next ticket: the director delivering it (a tick in
      the last hour), a lane of LABEL running in another session, the slot pinned to or held by
      another goal. Exit 0 and "free" when nothing does, 3 with one reason a line otherwise.
  state.py plan --repo O/N --slots N [--wip N] [--free K,K] [--ready LABEL=N]...
      the director's room: free slots, the machine's lanes across every goal, and which slots each goal it
      delivers may use (its pins, else slots no other goal pins); with --ready, how many to
      dispatch for each, in priority order.

--repo defaults to $REPO. Needs Python 3.9+.
"""
from __future__ import annotations

import argparse, csv, datetime as dt, importlib.util, io, json, math, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
USAGE = HERE.parent.parent / "implement" / "scripts" / "usage.py"
spec = importlib.util.spec_from_file_location("ai_sdlc_usage", USAGE)
usage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usage)

STATUSES = ("running", "parked", "waiting-merge", "handover", "done", "stopped")
COLUMNS = ["Lane", "Goal", "Issue", "Slice", "Session", "Model", "Stage", "Status", "Since", "PR"]
LANE_FIELDS = list(usage.LANE_FIELDS)
if "slot" not in LANE_FIELDS:
    LANE_FIELDS.insert(2, "slot")
NOW_KEYS = ["Goal", "Launch", "Auto-merge", "Dispatching", "Spend today", "Last tick"]
GOAL_KEYS = ("Goal", "Goals")   # the Now line is "Goal:" for one goal, "Goals:" for several
BY = ("director", "next")       # who picks a goal's tickets: the director's ticks, or /deliver next
LEADING_TIME = re.compile(r"^\s*-?\s*\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}|\b)")


def stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def deliver_dir(repo: str) -> Path:
    return usage.run_root(repo) / "deliver"


# ---------- files ----------

def read_text(path: Path) -> tuple[str, str]:
    """The file's text with \\n line ends, and the line end it uses."""
    if not path.exists():
        return "", "\n"
    raw = path.read_bytes().decode("utf-8-sig")
    return raw.replace("\r\n", "\n"), "\r\n" if "\r\n" in raw else "\n"


def write_text(path: Path, text: str, eol: str = "\n"):
    """Write through a temporary file, so a reader (Bridge watches these) never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")   # a dot-file: readers ignore it
    tmp.write_bytes(text.replace("\n", eol).encode("utf-8"))
    replace_retry(tmp, path, cleanup=True)


def replace_retry(src: Path, dst: Path, cleanup: bool = False):
    for attempt in range(20):
        try:
            os.replace(src, dst)
            return
        except PermissionError:   # Windows: another process has the file open for a moment
            if attempt == 19:
                if cleanup:
                    src.unlink(missing_ok=True)
                raise
            time.sleep(0.1)


def write_rows(path: Path, rows: list[dict], fields: list[str], eol: str = "\n"):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    write_text(path, buf.getvalue(), eol)


def read_rows(path: Path) -> tuple[list[str], list[dict], str]:
    text, eol = read_text(path)
    if not text:
        return [], [], eol
    r = csv.DictReader(io.StringIO(text))
    rows = [{k: (v or "") for k, v in row.items() if k is not None} for row in r]
    return list(r.fieldnames or []), rows, eol


# ---------- state.md ----------

def skeleton(repo: str) -> str:
    now = "\n".join(f"- {k}:" + (" none" if k == "Last tick" else "") for k in NOW_KEYS)
    head = "| " + " | ".join(COLUMNS) + " |"
    rule = "|" + " --- |" * len(COLUMNS)
    return f"# Delivery — {repo}\n\n## Now\n{now}\n\n## Waves\n\n## Lanes\n{head}\n{rule}\n\n## Log\n"


def section(lines: list[str], name: str) -> tuple[int, int]:
    """(first line after the "## name" heading, first line of the next section); added if missing."""
    for i, line in enumerate(lines):
        if line.strip() == f"## {name}":
            end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("## ")), len(lines))
            return i + 1, end
    while lines and not lines[-1].strip():
        lines.pop()
    lines += ["", f"## {name}"]
    return len(lines), len(lines)


def end_of_content(lines: list[str], start: int, end: int) -> int:
    while end > start and not lines[end - 1].strip():
        end -= 1
    return end


def clean(value: str) -> str:
    return " ".join(str(value).split())


def add_log(lines: list[str], messages: list[str], when: str):
    for m in messages:
        m = clean(m)
        if not m:
            sys.exit("log: empty message")
        if LEADING_TIME.match(m):
            sys.exit(f"log: leave the time out, the script writes it from the clock: {m!r}")
        start, end = section(lines, "Log")
        at = end_of_content(lines, start, end)
        lines.insert(at, f"- {when} {m}")


def set_now(lines: list[str], key: str, value: str, aliases: tuple[str, ...] = ()):
    start, end = section(lines, "Now")
    for i in range(start, end):
        if any(lines[i].startswith(f"- {k}:") for k in (key, *aliases)):
            c = lines[i].find("<!--")
            comment = "    " + lines[i][c:] if c >= 0 else ""
            lines[i] = f"- {key}: {clean(value)}{comment}"
            return
    lines.insert(end_of_content(lines, start, end), f"- {key}: {clean(value)}")


def split_row(line: str) -> list[str]:
    cells = re.split(r"(?<!\\)\|", line.strip())
    if cells and cells[0] == "":
        cells = cells[1:]
    if cells and cells[-1] == "":
        cells = cells[:-1]
    return [c.strip().replace("\\|", "|") for c in cells]


def join_row(cells: list[str]) -> str:
    return "|" + "".join(f" {c.replace('|', chr(92) + '|')} |" if c else " |" for c in cells)


class LanesTable:
    """The Lanes table of state.md. Cells are found by column name, so an existing table keeps
    its own column order."""

    def __init__(self, lines: list[str]):
        self.lines = lines
        start, end = section(lines, "Lanes")
        first = next((i for i in range(start, end) if lines[i].lstrip().startswith("|")), None)
        if first is None:
            at = end_of_content(lines, start, end)
            lines[at:at] = ["| " + " | ".join(COLUMNS) + " |", "|" + " --- |" * len(COLUMNS)]
            first = at
        last = first
        while last < len(lines) and lines[last].lstrip().startswith("|"):
            last += 1
        self.first, self.last = first, last
        self.columns = split_row(lines[first])
        self.rows = []
        for line in lines[first + 2:last]:
            cells = split_row(line)
            cells += [""] * (len(self.columns) - len(cells))
            self.rows.append(dict(zip(self.columns, cells)))

    def need(self, column: str):
        """Add a documented column an older table lacks, in its documented place."""
        if column in self.columns:
            return
        before = [c for c in COLUMNS[:COLUMNS.index(column)] if c in self.columns]
        self.columns.insert(self.columns.index(before[-1]) + 1 if before else 0, column)

    def save(self):
        out = [join_row(self.columns), "|" + " --- |" * len(self.columns)]
        out += [join_row([r.get(c, "") for c in self.columns]) for r in self.rows]
        self.lines[self.first:self.last] = out
        self.last = self.first + len(out)


def from_cells(row: dict) -> dict:
    """A state.md Lanes row in lanes.csv's terms."""
    m = re.match(r"^(\S+)(?:\s+\((.*)\))?$", row.get("Model", ""))
    session = row.get("Session", "").split()
    return {
        "lane": row.get("Lane", ""),
        "issue": row.get("Issue", "").lstrip("#"),
        "slice": row.get("Slice", ""),
        "stage": row.get("Stage", ""),
        "status": row.get("Status", "").split(":")[0].strip(),
        "since": row.get("Since", ""),
        "session": session[-1].strip("()") if session else "",
        "pr": row.get("PR", "").lstrip("#"),
        "model": m.group(1) if m else "",
        "model_reason": (m.group(2) or "") if m else "",
        "goal": row.get("Goal", ""),
    }


# ---------- state.json (schema: ../schema/state.schema.json) ----------

SCHEMA = 1
SKILL_MD = HERE.parent / "SKILL.md"
DOC_KEYS = ["schema", "writer", "repo", "goal", "goals", "launch", "autoMerge", "dispatching", "spendToday",
            "lastTick", "updatedAt"]
UNREADABLE = "_unreadable"   # in-memory marker: the file found was not usable, see run()
MONEY = r"\$\s*([\d,]+(?:\.\d+)?)"
SPEND = re.compile(MONEY + r"(?:\s+of\s+" + MONEY + r")?")
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?Z$")


def skill_version() -> str:
    try:
        m = re.search(r"^version:\s*(\S+)", SKILL_MD.read_text(encoding="utf-8"), re.M)
    except OSError:
        return "unknown"
    return m.group(1) if m and re.match(r"^\d+\.\d+\.\d+$", m.group(1)) else "unknown"


def state_json_path(repo: str) -> Path:
    return deliver_dir(repo) / "state.json"


def num(x) -> int | float:
    """A dollar amount to two decimals, written as an int when whole (250, not 250.0)."""
    x = round(float(x), 2)
    return int(x) if x == int(x) else x


def money(x) -> str:
    """A dollar amount for a Now line: two decimals, trailing zeros and point stripped."""
    return f"{float(x):.2f}".rstrip("0").rstrip(".")


def full_time(text: str) -> str:
    """A time with seconds: 2026-01-01T09:00Z -> 2026-01-01T09:00:00Z."""
    return text if len(text) == 20 else text[:16] + ":00Z"


def default_doc(repo: str) -> dict:
    """What the first call on an empty folder writes (without writer and updatedAt)."""
    return {
        "schema": SCHEMA, "repo": repo, "goal": None, "goals": [], "launch": None,
        "autoMerge": {"on": True, "reason": None}, "dispatching": {"on": True, "reason": None},
        "spendToday": {"usd": None, "limitUsd": None, "date": None}, "lastTick": None,
    }


def now_values(lines: list[str]) -> dict[str, str]:
    """Each Now line's value: the text after "- Key:", comment stripped, trimmed."""
    start, end = section(list(lines), "Now")
    out = {}
    for line in lines[start:end]:
        m = re.match(r"^- ([^:]+):(.*)$", line)
        if m and m.group(1).strip() in NOW_KEYS + list(GOAL_KEYS):
            out[m.group(1).strip()] = m.group(2).split("<!--")[0].strip()
    return out


NOTES = re.compile(r"\s*\(((?:next|director)?(?:;\s*)?(?:slots?\s+[\d,\s]+)?)\)\s*$")


def parse_goals(value: str, several: bool) -> list[dict]:
    """The Now line's goals: "G1 — outcome" (Goal:) or "G3 — … · G5 — … (next; slot 2)" (Goals:)."""
    if value.lower() in ("", "none", "-"):
        return []
    out = []
    for part in (value.split(" · ") if several else [value]):
        part = part.strip()
        if not part:
            continue
        by, slots = "director", []
        m = NOTES.search(part)
        if m and m.group(1).strip():
            by = "next" if m.group(1).startswith("next") else "director"
            s = re.search(r"slots?\s+([\d,\s]+)", m.group(1))
            slots = [int(x) for x in re.findall(r"\d+", s.group(1))] if s else []
        out.append({"label": part.split()[0], "uid": None, "slots": slots, "by": by})
    return out


def backfill(lines: list[str], repo: str) -> dict:
    """state.json's fields from the Now section of an older state.md. THE ONLY place state.md is
    parsed; only the forms reference/state.md documents (and the real files hold) are read."""
    vals = now_values(lines)
    doc = default_doc(repo)

    several = "Goals" in vals
    goals = parse_goals(vals.get("Goals", vals.get("Goal", "")), several)
    for g in goals:
        g["uid"] = usage.goal_uid(repo, g["label"]) or None
    doc["goals"] = goals
    doc["goal"] = {"label": goals[0]["label"], "uid": goals[0]["uid"]} if goals else None

    launch = vals.get("Launch", "")
    m = re.match(r"^(approved|proposed)\b", launch, re.I)
    if m:
        prop = re.search(r"\(proposal:\s*([^)\s]+)\)", launch, re.I)
        proposal = prop.group(1) if prop and not re.search(r"[/\\]", prop.group(1)) else None
        d = re.search(r"\d{4}-\d\d-\d\d(T\d\d:\d\d(:\d\d)?Z)?", re.sub(r"\(proposal:[^)]*\)", "", launch, flags=re.I))
        at = full_time(d.group(0)) if d and len(d.group(0)) > 10 else (d.group(0) if d else None)
        doc["launch"] = {"status": m.group(1).lower(), "at": at, "proposal": proposal}

    am = vals.get("Auto-merge", "")
    low = am.lower()
    if re.match(r"^off\b", low):
        doc["autoMerge"] = {"on": False, "reason": None}
    elif re.match(r"^paused\b", low):
        inner = re.search(r"\(([^)]*)\)", am[len("paused"):])
        reason = clean(inner.group(1)) if inner else clean(am[len("paused"):])
        doc["autoMerge"] = {"on": False, "reason": reason or "paused"}
    elif low and not re.match(r"^on\b", low):
        print(f"note: Auto-merge line not understood, read as on: {am!r}", file=sys.stderr)

    dp = vals.get("Dispatching", "").lower()
    if dp.startswith("stop"):
        doc["dispatching"] = {"on": False, "reason": "stopped"}
    elif "budget" in dp:
        doc["dispatching"] = {"on": False, "reason": "budget"}
    elif dp and not re.match(r"^(yes|on)\b", dp):
        print(f"note: Dispatching line not understood, read as on: {vals['Dispatching']!r}", file=sys.stderr)

    tick = vals.get("Last tick", "")
    if STAMP.match(tick):
        doc["lastTick"] = full_time(tick)
    sp = SPEND.search(vals.get("Spend today", ""))
    if sp:
        doc["spendToday"] = {
            "usd": num(sp.group(1).replace(",", "")),
            "limitUsd": num(sp.group(2).replace(",", "")) if sp.group(2) else None,
            "date": doc["lastTick"][:10] if doc["lastTick"] else None,
        }
    return doc


def _obj(*keys):
    return lambda v: isinstance(v, dict) and set(v) == set(keys)


def _opt(check):
    return lambda v: v is None or check(v)


def _goal_ok(g) -> bool:
    return (_obj("label", "uid", "slots", "by")(g) and isinstance(g["label"], str) and len(g["label"].split()) == 1
            and g["label"] == g["label"].strip() and (g["uid"] is None or isinstance(g["uid"], str))
            and isinstance(g["slots"], list) and g["by"] in BY
            and all(isinstance(k, int) and not isinstance(k, bool) and k >= 1 for k in g["slots"]))


KEY_OK = {   # the shape of each key, so that every write stays valid against the schema
    "schema": lambda v: True, "repo": lambda v: isinstance(v, str),
    "goal": _opt(_obj("label", "uid")), "launch": _opt(_obj("status", "at", "proposal")),
    "goals": lambda v: isinstance(v, list) and all(_goal_ok(g) for g in v),
    "autoMerge": lambda v: _obj("on", "reason")(v) and isinstance(v["on"], bool),
    "dispatching": lambda v: _obj("on", "reason")(v) and isinstance(v["on"], bool),
    "spendToday": _obj("usd", "limitUsd", "date"),
    "lastTick": _opt(lambda v: isinstance(v, str) and bool(STAMP.match(v))),
}


def load_doc(repo: str, lines: list[str]) -> dict:
    """The existing state.json, else one backfilled from the Now lines (as found, before this
    call's changes). Nothing is written here; an unusable file is marked for run() to keep."""
    path = state_json_path(repo)
    if not path.exists():
        return backfill(lines, repo)
    try:
        doc = json.loads(path.read_bytes().decode("utf-8-sig"))
    except ValueError:
        doc = None
    schema = doc.get("schema") if isinstance(doc, dict) else None
    if not isinstance(schema, int) or isinstance(schema, bool) or schema < 1:
        doc = backfill(lines, repo)
        doc[UNREADABLE] = True
        return doc
    if schema > SCHEMA:
        sys.exit(f"state.json written by a newer skill (schema {schema})")
    had_goals = "goals" in doc and KEY_OK["goals"](doc["goals"])
    for key, value in default_doc(repo).items():
        if key not in doc or not KEY_OK[key](doc[key]):   # missing or damaged: the default
            doc[key] = value
    if not had_goals:   # a file from before goals ran side by side: its one goal, by the director
        doc["goals"] = [dict(doc["goal"], slots=[], by="director")] if doc["goal"] else []
    return doc


def dump_doc(doc: dict) -> str:
    goals = doc.get("goals") or []
    first = {"label": goals[0]["label"], "uid": goals[0]["uid"]} if goals else None
    doc = dict(doc, schema=SCHEMA, goal=first, goals=goals,
               writer={"skill": "deliver", "version": skill_version()})
    return json.dumps({k: doc[k] for k in DOC_KEYS}, indent=2, ensure_ascii=False) + "\n"


def goals_info(repo: str) -> list[dict]:
    """The goals in goals.yaml, in its order ([] when there is none or it does not read). goals.py
    loads this file at import, so it is loaded here, inside the function, never at the top."""
    try:
        spec = importlib.util.spec_from_file_location("ai_sdlc_deliver_goals", HERE / "goals.py")
        goals = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(goals)
        return goals.read_goals(goals.goals_file(repo).read_text(encoding="utf-8-sig"))
    except Exception:   # no goals file, or one that does not read: the Now line is just the label
        return []


def slots_of(value) -> list[int]:
    """A goal's slot pins (goals.yaml `slots: [2]`) as numbers; anything else is ignored."""
    items = value if isinstance(value, list) else ([value] if value not in (None, "") else [])
    return sorted({int(s) for s in map(str, items) if s.strip().isdigit() and int(s) >= 1})


def goals_line(goals: list[dict], info: list[dict]) -> tuple[str, str]:
    """The Now line for the goals being delivered: its key (Goal or Goals) and its words."""
    if not goals:
        return "Goal", "none"
    outcomes = {str(g["id"]): clean(g.get("outcome") or "") for g in info}
    parts = []
    for g in goals:
        notes = ["next"] if g["by"] == "next" else []
        if g["slots"]:
            notes.append(("slot " if len(g["slots"]) == 1 else "slots ") + ", ".join(map(str, g["slots"])))
        text = g["label"] + (f" — {outcomes[g['label']]}" if outcomes.get(g["label"]) else "")
        parts.append(text + (f" ({'; '.join(notes)})" if notes else ""))
    return ("Goal" if len(goals) == 1 else "Goals"), " · ".join(parts)


def amount(option: str, text: str):
    try:
        x = float(text)
    except ValueError:
        sys.exit(f"now: {option} takes a number of dollars, got {text!r}")
    if not math.isfinite(x) or x < 0:
        sys.exit(f"now: {option} takes a number of dollars, 0 or more, got {text!r}")
    return num(x)


def apply_now(a, doc: dict, lines: list[str], when: str) -> list[str]:
    """Apply the `now` options to the doc and, through set_now, to the Now lines. Returns the
    `done` items. Every option is checked before anything changes."""
    if a.cmd != "now":
        return []
    if getattr(a, "set", None):
        sys.exit("now: --set is replaced by typed options: --goal, --launch/--proposal, "
                 "--auto-merge[-reason], --dispatching, --spend/--limit (and --tick)")
    today = when[:10]
    goal, launch, proposal = a.goal, a.launch, a.proposal
    merge, reason, disp = a.auto_merge, a.auto_merge_reason, a.dispatching
    add, drop, by = a.add_goal or [], a.drop_goal or [], a.by
    if goal is not None and (not goal.strip() or len(goal.split()) > 1):
        sys.exit(f"now: --goal takes a label such as G2, or none; got {goal!r}")
    for opt, label in [("--add-goal", g) for g in add] + [("--drop-goal", g) for g in drop]:
        if not label.strip() or len(label.split()) > 1 or label.lower() == "none":
            sys.exit(f"now: {opt} takes a label such as G2; got {label!r}")
    if by not in (None, *BY):
        sys.exit(f"now: --by is director or next; got {by!r}")
    if by and goal is None and not add:
        sys.exit("now: --by goes with --goal or --add-goal")
    if goal is not None and goal.lower() == "none" and (add or by):
        sys.exit("now: --goal none clears the goals; it goes without --add-goal or --by")
    if launch not in (None, "proposed", "approved", "none"):
        sys.exit(f"now: --launch is proposed, approved or none; got {launch!r}")
    if proposal is not None:
        if launch not in ("proposed", "approved"):
            sys.exit("now: --proposal goes with --launch proposed or approved")
        if not proposal.strip() or re.search(r"[/\\]", proposal):
            sys.exit(f"now: --proposal takes a file name in the deliver folder, no / or \\; got {proposal!r}")
    if merge not in (None, "on", "off", "paused"):
        sys.exit(f"now: --auto-merge is on, off or paused; got {merge!r}")
    if reason is not None and merge != "paused":
        sys.exit("now: --auto-merge-reason goes with --auto-merge paused")
    if merge == "paused":
        reason = clean(reason or "")
        if not reason:
            sys.exit("now: --auto-merge paused needs --auto-merge-reason TEXT")
    if disp not in (None, "on", "stopped", "budget"):
        sys.exit(f"now: --dispatching is on, stopped or budget; got {disp!r}")
    spend = amount("--spend", a.spend) if a.spend is not None else None
    limit = amount("--limit", a.limit) if a.limit is not None else None

    done = []

    def put(key: str, value: str):
        set_now(lines, key, value)
        done.append(f"Now: {key}")

    if goal is not None or add or drop:
        goals = [dict(g) for g in doc.get("goals") or []]

        def find(label):
            return next((g for g in goals if g["label"] == label), None)

        def entry(label):
            had = find(label)
            if had:
                had["by"] = by or had["by"]
                return had
            return {"label": label, "uid": None, "slots": [], "by": by or "director"}
        if goal is not None:
            goals = [] if goal.lower() == "none" else [entry(goal)]
        for label in add:
            if find(label):
                entry(label)
            else:
                goals.append(entry(label))
        for label in drop:
            if not find(label):
                print(f"note: --drop-goal {label}: not among the goals being delivered", file=sys.stderr)
            goals = [g for g in goals if g["label"] != label]
        info = goals_info(a.repo)
        known = {str(g["id"]): g for g in info}
        order = list(known)
        for g in goals:
            g["uid"] = usage.goal_uid(a.repo, g["label"]) or (known.get(g["label"], {}).get("uid") or None)
            if g["label"] in known:
                g["slots"] = slots_of(known[g["label"]].get("slots"))
        # The goals file's order is their priority; a label it lacks keeps its place at the end.
        goals.sort(key=lambda g: order.index(g["label"]) if g["label"] in order else len(order))
        doc["goals"] = goals
        doc["goal"] = {"label": goals[0]["label"], "uid": goals[0]["uid"]} if goals else None
        key, value = goals_line(goals, info)
        set_now(lines, key, value, aliases=GOAL_KEYS)
        done.append(f"Now: {key} {', '.join(g['label'] for g in goals) or 'none'}")
    if launch is not None:
        if launch == "none":
            doc["launch"] = None
            put("Launch", "none")
        else:
            old = doc.get("launch") or {}
            at = old.get("at") if old.get("status") == launch else when
            doc["launch"] = {"status": launch, "at": at,
                             "proposal": proposal if proposal is not None else old.get("proposal")}
            parts = [launch] + ([at[:10]] if at else []) + \
                    ([f"(proposal: {doc['launch']['proposal']})"] if doc["launch"]["proposal"] else [])
            put("Launch", " ".join(parts))
    if merge is not None:
        doc["autoMerge"] = {"on": merge == "on", "reason": reason if merge == "paused" else None}
        put("Auto-merge", {"on": "on", "off": "off", "paused": f"paused ({reason})"}[merge])
    if disp is not None:
        doc["dispatching"] = {"on": disp == "on", "reason": None if disp == "on" else disp}
        put("Dispatching", {"on": "yes", "stopped": "stopped (/deliver stop)",
                            "budget": f"budget reached for {today}"}[disp])
    if spend is not None or limit is not None:
        sp = dict(doc.get("spendToday") or default_doc(a.repo)["spendToday"])
        if spend is not None:
            sp["usd"], sp["date"] = spend, today
        if limit is not None:
            sp["limitUsd"] = limit
        doc["spendToday"] = sp
        if sp["usd"] is None:
            put("Spend today", f"none yet, limit {money(sp['limitUsd'])} USD")
        else:
            put("Spend today", f"${money(sp['usd'])}" + (f" of ${money(sp['limitUsd'])}" if sp["limitUsd"] is not None else ""))
    return done


# ---------- lanes ----------

def run_stage(repo: str, issue: str, slice_: str) -> str:
    """The run's stage, from its run.json (run-<slice>.json for a slice); "" if there is none."""
    name = f"run-{slice_}.json" if slice_ and slice_ != issue else "run.json"
    try:
        stage = json.loads((usage.run_root(repo) / issue / name).read_text(encoding="utf-8-sig")).get("stage")
    except (OSError, ValueError, AttributeError):
        return ""
    return stage if isinstance(stage, str) else ""


def find_row(rows: list[dict], issue: str, slice_: str, get) -> int | None:
    hits = [i for i, r in enumerate(rows)
            if get(r)[0] == issue and (not slice_ or get(r)[1] in (slice_, ""))]
    if len(hits) > 1 and not slice_:
        sys.exit(f"lane: #{issue} has several slices ({', '.join(get(rows[i])[1] for i in hits)}): pass --slice")
    return hits[-1] if hits else None


def lane_goal(a, doc: dict, old_goal: str, old_status: str, new_row: bool, issue: str) -> str:
    """The lane's goal: --goal, else the row's own, else (a new row) the one goal being delivered."""
    goal = clean(a.goal or "")
    if goal and (len(goal.split()) > 1 or goal.lower() == "none"):
        sys.exit(f"lane: --goal takes a label such as G2; got {a.goal!r}")
    if not goal:
        if old_goal or not new_row:
            return old_goal
        active = [g["label"] for g in doc.get("goals") or []]
        if len(active) > 1:
            sys.exit(f"lane: several goals are being delivered ({', '.join(active)}): pass --goal")
        return active[0] if active else ""
    if old_goal and goal != old_goal and old_status not in ("done", "stopped", ""):
        sys.exit(f"lane: #{issue} is {old_goal}'s lane ({old_status}); a lane belongs to one goal")
    return goal


def update_lane(a, lines: list[str], when: str, doc: dict) -> tuple[list[dict], list[str], str, dict]:
    """Change one lane in the table (in `lines`) and return lanes.csv's new rows."""
    issue = a.issue.lstrip("#")
    if not issue.isdigit():
        sys.exit(f"lane: --issue takes a number, got {a.issue!r}")
    path = deliver_dir(a.repo) / "lanes.csv"
    fields, rows, eol = read_rows(path)
    table = LanesTable(lines)
    ti = find_row(table.rows, issue, a.slice,
                  lambda r: (r.get("Issue", "").lstrip("#"), r.get("Slice", "")))
    cells = table.rows[ti] if ti is not None else {}
    slice_ = a.slice or cells.get("Slice", "")
    ci = find_row(rows, issue, slice_, lambda r: (r.get("issue", ""), r.get("slice", "")))
    old_csv = rows[ci] if ci is not None else {}
    old_md = from_cells(cells) if cells else {}
    # Where the two differ, state.md (the plan of record) wins for where the lane stands;
    # lanes.csv has the plainer session id and model reason.
    if old_md.get("status") not in STATUSES:
        old_md.pop("status", None)
    record = ("stage", "status", "since", "pr")
    old = {k: (old_md.get(k) or old_csv.get(k, "")) if k in record else (old_csv.get(k) or old_md.get(k, ""))
           for k in LANE_FIELDS}
    new_row = not cells and not old_csv
    if new_row and not (a.lane and a.status):
        sys.exit(f"lane: #{issue} has no row yet: pass --lane and --status")

    status, on = a.status, a.on
    if status and ":" in status:
        status, on = (s.strip() for s in status.split(":", 1))
    if status and status not in STATUSES:
        sys.exit(f"lane: --status is one of {', '.join(STATUSES)}, got {status!r}")
    if on and (status or old["status"]) != "parked":
        sys.exit("lane: --on goes with --status parked")

    goal = lane_goal(a, doc, old_csv.get("goal") or old_md.get("goal", ""), old["status"], new_row, issue)
    goal_uid = old_csv.get("goal_uid", "") if goal == old_csv.get("goal") else ""
    goal_uid = (usage.goal_uid(a.repo, goal) or goal_uid) if goal else ""
    row = dict(old_csv)
    row.update(old)
    row.update(
        repo=a.repo, issue=issue, goal=goal, goal_uid=goal_uid,
        slice=slice_ or old["slice"] or issue,
        lane=a.lane or old["lane"],
        slot=a.slot or old["slot"] or a.lane or old["lane"],
        status=status or old["status"],
        stage=a.stage or run_stage(a.repo, issue, slice_) or old["stage"],
        session=a.session or old["session"],
        pr=a.pr.lstrip("#") if a.pr else old["pr"],
        model=a.model or old["model"],
        # A new model without a reason must not keep the old model's reason.
        model_reason=a.reason or ("" if a.model and a.model != old["model"] else old["model_reason"]),
        since=when if new_row or (status and status != old["status"]) or not old["since"] else old["since"],
        page=usage.ticket_page_url(usage.run_root(a.repo), issue),
    )

    if row["model"]:
        table.need("Model")
    if row["goal"]:
        table.need("Goal")
    table.need("Slice")
    status_cell = row["status"]
    if row["status"] == "parked":
        was = cells.get("Status", "")
        held = on or (was.split(":", 1)[1].strip() if ":" in was else "")
        status_cell = f"parked: {held}" if held else "parked"
    session_cell = cells.get("Session", "")
    if a.session or a.name or not session_cell:
        had = session_cell.split()
        name = a.name or (" ".join(had[:-1]) if len(had) > 1 else "")
        session_cell = " ".join(p for p in (name, row["session"]) if p)
    # A cell nothing was passed for keeps its words (state.md's are often fuller than lanes.csv's).
    model_cell = row["model"] + (f" ({row['model_reason']})" if row["model_reason"] else "")
    if cells.get("Model") and not (a.model or a.reason):
        model_cell = cells["Model"]
    if cells.get("Status") and not (a.status or a.on):
        status_cell = cells["Status"]
    new_cells = dict(cells)
    new_cells.update({
        "Lane": row["lane"], "Goal": row["goal"], "Issue": f"#{issue}", "Slice": row["slice"], "Session": session_cell,
        "Model": model_cell, "Stage": row["stage"], "Status": status_cell, "Since": row["since"],
        "PR": f"#{row['pr']}" if row["pr"] else "",
    })
    new_cells = {k: clean(v) for k, v in new_cells.items()}
    if ti is None:
        table.rows.append(new_cells)
    else:
        table.rows[ti] = new_cells
    table.save()

    row = {k: clean(v) for k, v in row.items()}
    if ci is None:
        rows.append(row)
    else:
        rows[ci] = row
    return rows, LANE_FIELDS + [f for f in fields if f not in LANE_FIELDS], eol, row


# ---------- commands ----------

def run(a) -> str:
    path = deliver_dir(a.repo) / "state.md"
    text, eol = read_text(path)
    lines = (text or skeleton(a.repo)).rstrip("\n").split("\n")
    found = list(lines)   # the Now lines as found: a state.json that does not exist yet is built from them
    when = stamp()
    done = []
    lanes = None
    doc = load_doc(a.repo, found)
    if a.cmd == "lane":
        lanes = update_lane(a, lines, when, doc)
        row = lanes[3]
        done.append(f"lane {row['lane']} #{row['issue']} {row['slice']}"
                    + (f" ({row['goal']})" if row["goal"] else "")
                    + f": {row['status']}, stage {row['stage'] or '-'}, since {row['since']}")
    done += apply_now(a, doc, lines, when)
    messages = (a.messages if a.cmd == "log" else a.log) or []
    add_log(lines, messages, when)
    if messages:
        done.append(f"{len(messages)} log line{'s' if len(messages) > 1 else ''} at {when}")
    if a.tick:
        set_now(lines, "Last tick", when)
        doc["lastTick"] = when
        done.append(f"Last tick {when}")
    if not done:
        sys.exit(f"{a.cmd}: nothing to record")
    doc["updatedAt"] = when
    doc["repo"] = a.repo
    unreadable = doc.pop(UNREADABLE, False)
    target = state_json_path(a.repo)
    # Everything is validated by now, so a refused call changes no file. The rename of an
    # unusable state.json comes first, so a failure there leaves state.md untouched.
    if unreadable:
        replace_retry(target, target.with_name("state.json.unreadable"))
        print("note: state.json unreadable; kept as state.json.unreadable and rebuilt from state.md",
              file=sys.stderr)
    write_text(path, "\n".join(lines) + "\n", eol)
    if lanes:
        write_rows(deliver_dir(a.repo) / "lanes.csv", lanes[0], lanes[1], lanes[2])
    write_text(target, dump_doc(doc))
    return "; ".join(done)


# ---------- read only: lanes, busy, plan ----------

def current_doc(repo: str) -> dict:
    """state.json as a writer would see it (or as the first call would build it), writing nothing."""
    text, _ = read_text(deliver_dir(repo) / "state.md")
    doc = load_doc(repo, (text or skeleton(repo)).rstrip("\n").split("\n"))
    doc.pop(UNREADABLE, None)
    return doc


def run_goal(repo: str, issue: str) -> str:
    """The Goal line of a run's run.md State ("" when there is none)."""
    try:
        text = (usage.run_root(repo) / issue / "run.md").read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return ""
    m = re.search(r"^- Goal:[ \t]*([^\s<]\S*)", text, re.M)
    return m.group(1) if m and m.group(1).lower() not in ("none", "-") else ""


def all_lanes(repo: str, doc: dict) -> list[dict]:
    """Every lane, from state.md's table (where the lane stands) and lanes.csv (the plainer ids),
    each with its goal: its own, else its run.md's, else the first goal being delivered (a row
    from before lanes recorded their goal)."""
    text, _ = read_text(deliver_dir(repo) / "state.md")
    md_rows = [from_cells(r) for r in LanesTable(text.rstrip("\n").split("\n")).rows] if text else []
    _, csv_rows, _ = read_rows(deliver_dir(repo) / "lanes.csv")

    def key(r):
        return r.get("issue", ""), r.get("slice") or r.get("issue", "")
    by_key = {key(r): r for r in csv_rows}
    out, seen = [], set()
    for r in md_rows:
        row = dict(by_key.get(key(r), {}))
        row.update({k: r[k] for k in ("lane", "issue", "slice", "stage", "status", "since", "pr") if r.get(k)})
        row["session"] = row.get("session") or r.get("session", "")
        row["goal"] = r.get("goal") or row.get("goal", "")
        out.append(row)
        seen.add(key(r))
    out += [dict(r) for r in csv_rows if key(r) not in seen]
    first = (doc.get("goals") or [{"label": ""}])[0]["label"]
    for r in out:
        r["slot"] = r.get("slot") or r.get("lane", "")
        r["goal"] = r.get("goal") or run_goal(repo, r.get("issue", "")) or first
        r["page"] = usage.ticket_page_url(usage.run_root(repo), r.get("issue", ""))
    return out


def goal_rank(doc: dict):
    order = [g["label"] for g in doc.get("goals") or []]
    return lambda label: order.index(label) if label in order else len(order)


def cmd_lanes(a) -> int:
    doc = current_doc(a.repo)
    rows = all_lanes(a.repo, doc)
    wanted = {s.strip() for s in (a.status or "").split(",") if s.strip()}
    rows = [r for r in rows if (not a.goal or r["goal"] == a.goal) and (not wanted or r.get("status") in wanted)]
    rank = goal_rank(doc)
    rows.sort(key=lambda r: (rank(r["goal"]), r["goal"], r.get("lane", "")))
    if a.by_goal:
        labels = [g["label"] for g in doc.get("goals") or []]
        labels += sorted({r["goal"] for r in rows} - set(labels))
        for label in labels:
            if a.goal and label != a.goal:
                continue
            mine = [r for r in rows if r["goal"] == label]
            counts = [f"{sum(r.get('status') == s for r in mine)} {s}" for s in STATUSES
                      if any(r.get("status") == s for r in mine)]
            print(f"{label or '(no goal)'}\t{', '.join(counts) or 'no lanes'}")
        return 0
    fields = ["goal", "lane", "slot", "issue", "slice", "status", "stage", "since", "session", "pr", "page"]
    print("\t".join(fields))
    for r in rows:
        print("\t".join(clean(r.get(f, "")) for f in fields))
    return 0


def slot_list(text: str, option: str) -> list[int]:
    out = []
    for s in (text or "").replace(" ", "").split(","):
        if s:
            if not s.isdigit() or int(s) < 1:
                sys.exit(f"{option} takes slot numbers such as 1,3; got {text!r}")
            out.append(int(s))
    return out


def listed(slots) -> str:
    return ", ".join(map(str, slots))


def cmd_busy(a) -> int:
    doc = current_doc(a.repo)
    goal = clean(a.goal)
    slot = slot_list(a.slot, "--slot")[0] if a.slot else None
    goals = doc.get("goals") or []
    mine = next((g for g in goals if g["label"] == goal), None)
    reasons = []
    tick = doc.get("lastTick")
    if mine and mine["by"] == "director" and tick:
        age = (dt.datetime.now(dt.timezone.utc)
               - dt.datetime.strptime(tick, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc))
        if age < dt.timedelta(hours=1):
            reasons.append(f"the director delivers {goal} (last tick {int(age.total_seconds() // 60)} min ago): "
                           f"it picks {goal}'s next ticket")
    if slot is not None and mine and mine["slots"] and slot not in mine["slots"]:
        reasons.append(f"{goal} is pinned to slot {listed(mine['slots'])}; this session is slot {slot}")
    if slot is not None:
        for g in goals:
            if g["label"] != goal and slot in g["slots"]:
                reasons.append(f"slot {slot} is pinned to {g['label']}")
    for r in all_lanes(a.repo, doc):
        if r.get("status") != "running" or (a.session and r.get("session") == a.session):
            continue
        where = f"lane {r.get('lane') or '?'} (#{r.get('issue')}) is running in session {r.get('session') or '?'}"
        if r["goal"] == goal:
            reasons.append(f"{goal}'s {where}")
        elif slot is not None and r.get("slot") == str(slot):
            reasons.append(f"slot {slot} is held by {r['goal'] or 'another goal'}'s {where}")
    print("\n".join(reasons) if reasons else f"free: nothing else is picking {goal}'s tickets"
          + (f" or holds slot {slot}" if slot is not None else ""))
    return 3 if reasons else 0


def cmd_plan(a) -> int:
    doc = current_doc(a.repo)
    total = slot_list(a.slots, "--slots")
    if len(total) != 1:
        sys.exit("--slots takes the number of slots, such as 3")
    total = total[0]
    wip = slot_list(a.wip, "--wip")[0] if a.wip else total
    ready: dict[str, int] | None = None
    if a.ready:
        ready = {}
        for pair in a.ready:
            label, _, n = pair.partition("=")
            if not label.strip() or not n.strip().isdigit():
                sys.exit(f"--ready takes LABEL=N, such as G3=2; got {pair!r}")
            ready[label.strip()] = int(n)
    running = [r for r in all_lanes(a.repo, doc) if r.get("status") == "running"]
    held = {int(r["slot"]) for r in running if str(r.get("slot", "")).isdigit()}
    free = slot_list(a.free, "--free") if a.free is not None else [k for k in range(1, total + 1) if k not in held]
    free = [k for k in free if k <= total and k not in held]
    room = max(0, min(wip, total) - len(running))
    goals = doc.get("goals") or []
    pinned = {k: g["label"] for g in goals for k in g["slots"]}
    print(f"room: {room} ({min(wip, total)} lanes at most across every goal, {len(running)} running; "
          f"free slots: {listed(free) or 'none'})")
    used: set[int] = set()
    for g in goals:
        pins = f" (pinned to slot {listed(g['slots'])})" if g["slots"] else ""
        if g["by"] != "director":
            print(f"{g['label']}: picked by /deliver next; the director dispatches none of it{pins}")
            continue
        allowed = [k for k in free if (k in g["slots"] if g["slots"] else k not in pinned)]
        line = f"{g['label']}: may use slot {listed(allowed)}" if allowed else f"{g['label']}: no free slot it may use"
        line += pins
        if ready is not None:
            take = [k for k in allowed if k not in used][:min(ready.get(g["label"], 0), room)]
            used.update(take)
            room -= len(take)
            line += f"; dispatch {len(take)}" + (f" on slot {listed(take)}" if take else "")
        print(line)
    if not goals:
        print("no goal is being delivered")
    return 0


READERS = {"lanes": cmd_lanes, "busy": cmd_busy, "plan": cmd_plan}


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="state.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=os.environ.get("REPO", ""))
    common.add_argument("--tick", action="store_true", help="also write Last tick")
    lane = sub.add_parser("lane", parents=[common])
    lane.add_argument("--issue", required=True)
    for name in ("--goal", "--slice", "--lane", "--slot", "--status", "--on", "--stage", "--session", "--name",
                 "--pr", "--model", "--reason"):
        lane.add_argument(name, default="")
    lane.add_argument("--log", action="append")
    log = sub.add_parser("log", parents=[common])
    log.add_argument("messages", nargs="+")
    now = sub.add_parser("now", parents=[common])
    now.add_argument("--set", action="append", help=argparse.SUPPRESS)   # refused, with a message
    for name in ("--goal", "--by", "--launch", "--proposal", "--auto-merge", "--auto-merge-reason", "--dispatching",
                 "--spend", "--limit"):
        now.add_argument(name)
    now.add_argument("--add-goal", action="append")
    now.add_argument("--drop-goal", action="append")
    now.add_argument("--log", action="append")
    base = argparse.ArgumentParser(add_help=False)
    base.add_argument("--repo", default=os.environ.get("REPO", ""))
    lanes = sub.add_parser("lanes", parents=[base])
    lanes.add_argument("--goal")
    lanes.add_argument("--status")
    lanes.add_argument("--by-goal", action="store_true")
    busy = sub.add_parser("busy", parents=[base])
    busy.add_argument("--goal", required=True)
    busy.add_argument("--slot")
    busy.add_argument("--session")
    plan = sub.add_parser("plan", parents=[base])
    plan.add_argument("--slots", required=True)
    plan.add_argument("--wip")
    plan.add_argument("--free")
    plan.add_argument("--ready", action="append")
    return ap


def main(argv: list[str] | None = None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    a = parser().parse_args(argv)
    if a.repo.count("/") != 1:
        sys.exit("--repo owner/name is required")
    if a.cmd in READERS:
        sys.exit(READERS[a.cmd](a))
    print(run(a))


if __name__ == "__main__":
    main()
