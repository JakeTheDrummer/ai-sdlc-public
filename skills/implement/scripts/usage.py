#!/usr/bin/env python3
"""usage.py: token usage and estimated cost per /implement slice, from Claude Code transcripts.

Reads only metadata from the session transcripts (~/.claude/projects/**.jsonl): model, token
counts, timestamps, git branch, tool names and the file or command a tool acted on. It never
copies message text, tool output or full commands, so no content or secrets leave the
transcripts. Once a slice is collected its transcripts are no longer needed.

  usage.py collect  --repo O/N --issue N [--slice S] [--pr N] [--note TEXT]
        attribute calls to the slice from run.sh's marks; write <run>/usage/<slice>.{json,calls.tsv}
        and upsert one row in <root>/usage.csv and <home>/usage-all.csv
  usage.py backfill --repo O/N --issue N [--branch-prefix feat/app-]
        the same for a run without marks: slices are found from branch names (approx=1)
  usage.py report   [--repo O/N] [--out FILE]
        markdown: cost per slice, per skill version, per role, and where the tokens went
  usage.py rollup   --out DIR [--repo O/N]
        the dashboard's data: slices.csv, decisions.csv, events.csv, goals.csv, lanes.csv, images.csv
  usage.py audit    --repo O/N
        run folders with no ledger row, why, and the command that recovers each
  usage.py enrich   --repo O/N [--all]
        fill links, titles, summaries, added-line metrics and pictures for slices already collected
        (from GitHub and the run folders; cost columns untouched). Run inside the repo's checkout.
  usage.py director --repo O/N [--session ID | --transcript FILE] [--goal G]
        the /deliver director session's own usage: one row per session and UTC day (kind=director)
        in <root>/director.csv and <home>/director-all.csv; never part of a slice. --transcript
        backfills from a director transcript (its file name is the session id).
  usage.py context  [--session ID] [--limit N]
        the session's context size at its latest call, and whether it is over the limit

A director session is registered in <root>/deliver/director-sessions.tsv (run.sh director-session,
or usage.py director); collect and backfill never count its main-session calls towards a slice.

Metrics (decisions, iterations, quality) come from <root>/events.jsonl and decisions.csv,
written by `run.sh emit` and `run.sh decision` (reference/metrics.md).

Attribution: a slice's window runs from its first mark to the next slice's first mark (or now).
Main-session calls count when they are on the slice's branch, or on the default branch inside
the window in a session that marked it. A session that marked the slice is read wherever its
transcript is stored (a lane started in another repo's worktree), and its calls count inside the
window whatever their branch. Subagent calls count inside the window, unless the subagent's
description names a different issue.
"""
from __future__ import annotations

import argparse, csv, datetime as dt, json, os, re, statistics, subprocess, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
HOME = Path(os.environ.get("IMPLEMENT_HOME") or CONFIG / "implement")
PROJECTS = CONFIG / "projects"
ROLES = ("orchestrator", "planner", "implementer", "review", "other")
REVIEW = re.compile(r"review|audit|scan|tracer|conventions|simplif|hand.?check", re.I)
TOKENS = ("input", "output", "thinking", "cache_read", "cw5m", "cw1h")
EDIT_TOOLS = {"Edit", "Write", "NotebookEdit", "MultiEdit"}
WORDY = {"git", "gh", "pnpm", "npm", "npx", "dotnet", "bash", "python", "python3", "node", "yarn"}

CSV_FIELDS = (
    ["collected_at", "repo", "issue", "slice", "branch", "pr", "approx", "skill", "skill_version",
     "skill_sha", "claude_code", "start", "end", "wall_min", "user_turns", "questions",
     "orch_code_edits", "commits", "files", "additions", "deletions", "test_files"]
    + [f"{r}_{f}" for r in ROLES for f in ("model", "calls", "input", "output", "cache_read", "cache_write", "cost")]
    + ["total_tokens", "total_cost"]
    + ["goal", "lane", "auto_decisions", "owner_decisions", "owner_wait_min", "parked_min",
       "plan_rounds", "design_rounds", "blocks", "review_rounds", "model_escalations",
       "standards_new", "review_confirmed", "review_plausible", "checks_first_pass",
       "screenshot_diffs", "merge_route", "warnings", "warnings_new", "runtime_errors"]
    + ["issue_title", "issue_url", "pr_title", "pr_url", "parent", "summary",
       "suppressions_added", "todos_added", "tests_added", "test_line_share", "images"]
    + ["note", "goal_uid"]
)
INSIGHT_FIELDS = ["issue_title", "issue_url", "pr_title", "pr_url", "parent", "summary",
                  "suppressions_added", "todos_added", "tests_added", "test_line_share", "images"]

# Added-line patterns (reference/metrics.md); a repo extends them in implement.config.json "metrics".
SUPPRESSION_PATTERNS = [r"eslint-disable", r"@ts-ignore", r"@ts-expect-error", r"#pragma\s+warning\s+disable",
                        r"SuppressMessage", r"\bnoqa\b", r"type:\s*ignore", r"NOSONAR", r"@Suppress\b",
                        r"//\s*nolint", r"@SuppressWarnings", r"istanbul\s+ignore", r"c8\s+ignore",
                        r"prettier-ignore", r"swiftlint:disable", r"rubocop:disable"]
TODO_PATTERNS = [r"\b(TODO|FIXME|HACK|XXX)\b"]
TEST_PATTERNS = [r"\b(it|test)(\.each\([^)]*\))?\s*\(\s*['\"`]", r"\[(Fact|Theory)\b", r"\bdef\s+test_",
                 r"@Test\b", r"\bfunc\s+Test[A-Z]", r"#\[test\]"]
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|[._-](test|spec)s?\.[A-Za-z]+$|Tests?\.cs$|_test\.(go|py)$", re.I)
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_IMAGES = 6
# A design reference the screenshots comparison saved beside the app pictures (`<name>-design.png`,
# or anything in a design/ folder): the slice keeps pictures of what was built, never these.
DESIGN_NAME = re.compile(r"(^|[-_. ])(design|mockup|figma)([-_. ]?\d*)?$", re.I)
DESIGN_DIRS = {"design", "designs", "mockup", "mockups", "reference", "references"}
METRIC_FIELDS = CSV_FIELDS[CSV_FIELDS.index("goal"):CSV_FIELDS.index("note")]

# The director's own usage: one row per session and UTC day, never mixed into slices.
DIRECTOR_FIELDS = ["kind", "collected_at", "repo", "session", "day", "goal", "model", "calls",
                   "input", "output", "cache_read", "cache_write", "cost", "sub_calls", "sub_cost",
                   "total_tokens", "total_cost", "context_median", "context_max", "context_last",
                   "start", "end", "source", "goal_uid"]
LANE_FIELDS = ["repo", "lane", "slot", "issue", "slice", "stage", "status", "since", "session", "pr",
               "model", "model_reason", "goal", "goal_uid", "page"]
# goals.csv (the deliver skill's dashboard.py writes it; lanes_* are the goal's lanes by status).
GOAL_FIELDS = ["repo", "id", "outcome", "status", "epics", "checks_met", "checks_total", "updated", "uid",
               "lanes_running", "lanes_parked", "lanes_waiting", "lanes_done"]


# ---------- helpers ----------

def ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime | None) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else ""


def sh(*cmd: str, cwd: str | None = None) -> str:
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(p)) if p else ""


def local_path(p: str, windows: bool | None = None) -> str:
    """A path as this Python can open it: on Windows, Git Bash's /c/... becomes C:/..."""
    windows = os.name == "nt" if windows is None else windows
    m = re.match(r"^/([a-zA-Z])(/|$)(.*)", p or "")
    return f"{m.group(1).upper()}:/{m.group(3)}" if windows and m else p


def repo_root() -> str:
    common = sh("git", "rev-parse", "--path-format=absolute", "--git-common-dir")
    return str(Path(common).parent) if common else os.getcwd()


def default_branch() -> str:
    ref = sh("git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    return ref.split("/", 1)[1] if "/" in ref else "master"


def run_root(repo: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or ""):
        sys.exit(f"error: --repo must be owner/name, not '{repo}'")
    owner, name = repo.split("/", 1)
    return HOME / owner / name


def ticket_page_url(root: Path, issue) -> str:
    """The issue's published ticket page (<root>/<n>/ticket/page.json, written by ticket.py link), or ""
    (none, or the owner deleted it)."""
    try:
        pj = json.loads((root / str(issue) / "ticket" / "page.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    url = pj.get("url", "") if isinstance(pj, dict) and not pj.get("deleted_at") else ""
    return url if isinstance(url, str) and url.startswith("https://") else ""


def lane_slot(lane) -> str:
    """A recorded lane as its slot number: "slot 1 (G:/repos/x/.claude/worktrees/x-32)" -> "1"."""
    m = re.search(r"\d+", str(lane or ""))
    return m.group(0) if m else ""


def goal_label(goal) -> str:
    """A recorded goal as its label: "G1 (barebones app)" -> "G1"."""
    words = str(goal or "").split()
    return words[0] if words else ""


def goal_uid(repo: str, goal) -> str:
    """A goal's permanent uid, from the deliver skill's <root>/goals/ids.tsv ("" if unknown)."""
    label, f = goal_label(goal), run_root(repo) / "goals" / "ids.tsv"
    if not label or not f.exists():
        return ""
    for line in f.read_text(encoding="utf-8").splitlines():
        p = line.split("\t")
        if not line.startswith("#") and len(p) >= 2 and label in (p[0], p[1]):
            return p[0]
    return ""


def load_prices() -> dict:
    with open(HERE / "prices.json", encoding="utf-8") as f:
        return json.load(f)


def price_of(model: str, prices: dict) -> dict | None:
    """The model's rates; a dated id (claude-haiku-4-5-20251001) uses its undated entry."""
    return prices["models"].get(model) or prices["models"].get(re.sub(r"-\d{8}$", "", model))


def unpriced(models, prices: dict) -> list[str]:
    """The models prices.json has no rates for: their calls count as $0, so a total is too low."""
    return sorted({m for m in models if m and not price_of(m, prices)})


def row_models(row: dict) -> list[str]:
    """Model ids in a saved slice or director row, which holds them as "opus-5-5+sonnet-5-5"."""
    cols = [row.get("model")] + [row.get(f"{r}_model") for r in ROLES]
    return [f"claude-{m}" for c in cols if c for m in c.split("+")]


def too_low(models: list[str]) -> str:
    return f"cost is too low, no price for {', '.join(models)} in prices.json" if models else ""


def cost(model: str, t: dict, prices: dict) -> float:
    p = price_of(model, prices)
    if not p:
        return 0.0
    # Some models charge more for the whole request when its prompt is long.
    if "long_prompt" in p and context_of(t) > p["long_prompt"]["over"]:
        p = p["long_prompt"]
    m = 1e-6
    return m * (t["input"] * p["input"] + t["output"] * p["output"] + t["cache_read"] * p["cache_read"]
                + t["cw5m"] * p["input"] * prices["cache_write_5m_multiplier"]
                + t["cw1h"] * p["input"] * prices["cache_write_1h_multiplier"])


def tool_target(name: str, inp: dict, root: str) -> str:
    """A short, content-free label for what a tool acted on."""
    if not isinstance(inp, dict):
        return ""
    if name in ("Read", "Edit", "Write", "NotebookEdit", "MultiEdit"):
        p = inp.get("file_path") or inp.get("notebook_path") or ""
        if root and norm(p).startswith(norm(root) + os.sep):
            rel = os.path.relpath(p, root).replace("\\", "/")
            return re.sub(r"^\.claude/worktrees/[^/]+/", "", rel)
        parts = re.split(r"[\\/]", p)
        return "/".join(parts[-2:])
    if name in ("Bash", "PowerShell"):
        cmd = inp.get("command") or ""
        for seg in re.split(r"&&|;|\|\||\n", cmd):
            words = seg.strip().split()
            while words and re.match(r"^[A-Z_]+=", words[0]):
                words = words[1:]
            if not words or words[0] in ("cd", "export", "set", "Set-Location"):
                continue
            w = os.path.basename(words[0].strip("'\""))
            if w in WORDY and len(words) > 1 and not words[1].startswith("-"):
                w += " " + os.path.basename(words[1].strip("'\""))
            return w[:40]
        return ""
    if name == "Skill":
        return str(inp.get("skill", ""))
    if name == "Agent":
        return str(inp.get("subagent_type", ""))
    return ""


def result_tokens(content) -> int:
    if isinstance(content, str):
        return len(content) // 4
    n = 0
    for b in content or []:
        if isinstance(b, dict):
            if b.get("type") == "text":
                n += len(b.get("text", "")) // 4
            elif b.get("type") == "image":
                n += 1500
    return n


# ---------- transcript scanning ----------

class Transcript:
    """One .jsonl file: deduplicated calls plus tool and turn metadata."""

    def __init__(self, path: Path, role: str, session: str, meta: dict | None, root: str):
        self.path, self.role, self.session, self.meta = path, role, session, meta or {}
        self.calls: list[dict] = []      # one per API request
        self.results: list[dict] = []    # tool results: ts, tool, target, tokens, call_index
        self.turns: list[dt.datetime] = []  # human turns (main sessions)
        self.asks: list[dt.datetime] = []
        self.edits: list[tuple[dt.datetime, str]] = []
        self.versions = Counter()
        self.foreign = False  # stored under another repo's project dir (see transcripts())
        self._parse(root)

    def _parse(self, root: str):
        byreq: dict[str, dict] = {}
        tools: dict[str, tuple[str, str]] = {}
        pending: list[str] = []
        with open(self.path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"assistant"' not in line and '"user"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                kind, t = d.get("type"), d.get("timestamp")
                if not t or kind not in ("assistant", "user"):
                    continue
                msg = d.get("message") or {}
                content = msg.get("content")
                if kind == "assistant":
                    if d.get("version"):
                        self.versions[d["version"]] += 1
                    rid = d.get("requestId") or msg.get("id") or d.get("uuid")
                    u = msg.get("usage") or {}
                    cc = u.get("cache_creation") or {}
                    cw5, cw1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
                    if cw5 is None and cw1 is None:
                        cw5, cw1 = u.get("cache_creation_input_tokens", 0), 0
                    call = byreq.get(rid)
                    if call is None:
                        call = {"ts": ts(t), "model": msg.get("model", ""), "branch": d.get("gitBranch", ""),
                                "prev": ",".join(sorted(set(pending))), "tools": []}
                        byreq[rid] = call
                        self.calls.append(call)
                        pending = []
                    call.update(input=u.get("input_tokens", 0) or 0, output=u.get("output_tokens", 0) or 0,
                                thinking=(u.get("output_tokens_details") or {}).get("thinking_tokens", 0) or 0,
                                cache_read=u.get("cache_read_input_tokens", 0) or 0, cw5m=cw5 or 0, cw1h=cw1 or 0)
                    for b in content if isinstance(content, list) else []:
                        if isinstance(b, dict) and b.get("type") == "tool_use":
                            name = b.get("name", "")
                            tgt = tool_target(name, b.get("input") or {}, root)
                            tools[b.get("id")] = (name, tgt)
                            call["tools"].append(name)
                            if name == "AskUserQuestion":
                                self.asks.append(ts(t))
                            if name in EDIT_TOOLS:
                                self.edits.append((ts(t), (b.get("input") or {}).get("file_path", "")))
                else:
                    if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                        for b in content:
                            if isinstance(b, dict) and b.get("type") == "tool_result":
                                name, tgt = tools.get(b.get("tool_use_id"), ("?", ""))
                                pending.append(name)
                                self.results.append({"ts": ts(t), "tool": name, "target": tgt,
                                                     "tokens": result_tokens(b.get("content")),
                                                     "after": len(self.calls)})
                    elif self.role == "orchestrator" and not d.get("isMeta") and not d.get("isSidechain"):
                        text = content if isinstance(content, str) else " ".join(
                            b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")
                        if text.strip() and not text.lstrip().startswith("<"):
                            self.turns.append(ts(t))
        self.calls = [c for c in self.calls if c["model"] and c["model"] != "<synthetic>"]


def role_of(meta: dict) -> str:
    t = (meta.get("agentType") or "").split(":")[-1]
    desc = meta.get("description") or ""
    if t in ("implement-planner", "implement-implementer"):
        return t.split("-")[1]
    if REVIEW.search(desc):
        return "review"
    # Runs from before the dedicated agents used general-purpose / Plan agents named by task.
    if t == "Plan" or re.match(r"(plan|brief)\b", desc, re.I):
        return "planner"
    if re.match(r"(implement|build)\b", desc, re.I):
        return "implementer"
    return "other"


def transcripts(root: str, since: dt.datetime, sessions: set[str] | frozenset = frozenset()) -> list[Transcript]:
    """Every main and subagent transcript of this repo (incl. worktrees) touched since `since`,
    plus the transcripts of `sessions` (the ones that marked the run) wherever they live.

    A session started in another repo's worktree (e.g. a /deliver lane the desktop app opened
    in the director's repo, which then moved to this repo's checkout) is stored under that
    other repo's project dir and its first cwd is not under `root`; it is found by its id and
    flagged `foreign`, because its calls carry that other checkout's branch."""
    slug = re.sub(r"[^A-Za-z0-9]", "-", root)
    out, seen = [], set()
    cutoff = since.timestamp() - 3600

    def add(f: Path, foreign: bool):
        seen.add(f.stem)
        tr = Transcript(f, "orchestrator", f.stem, None, root)
        tr.foreign = foreign
        out.append(tr)
        for sf in (f.parent / f.stem / "subagents").glob("agent-*.jsonl"):
            if sf.stat().st_mtime < cutoff:
                continue
            mp = sf.with_suffix(".meta.json")
            meta = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
            sub = Transcript(sf, role_of(meta), f.stem, meta, root)
            sub.foreign = foreign
            out.append(sub)

    for d in sorted(PROJECTS.glob(slug + "*")):
        for f in d.glob("*.jsonl"):
            if f.stat().st_mtime < cutoff:
                continue
            if cwd_matches(f, root):
                add(f, False)
            elif f.stem in sessions:
                add(f, True)
    for s in sorted(sessions):
        if s in seen or not re.fullmatch(r"[A-Za-z0-9_-]+", s or ""):
            continue
        for f in sorted(PROJECTS.glob(f"*/{s}.jsonl")):
            if s not in seen and f.stat().st_mtime >= cutoff:
                add(f, not cwd_matches(f, root))
    return out


def cwd_matches(f: Path, root: str) -> bool:
    r = norm(root)
    with open(f, encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            m = re.search(r'"cwd":"((?:[^"\\]|\\.)*)"', line)
            if m:
                c = norm(json.loads('"' + m.group(1) + '"'))
                return c == r or c.startswith(r + os.sep)
            if i > 200:
                return False
    return False


# ---------- director sessions (the deliver skill's /deliver) ----------

def director_sessions(repo: str) -> dict[str, str]:
    """Sessions registered as the /deliver director, with the goal each last worked."""
    f = run_root(repo) / "deliver" / "director-sessions.tsv"
    out: dict[str, str] = {}
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            p = line.split("\t")
            if len(p) >= 2 and not line.startswith("#") and p[1]:
                out[p[1]] = p[2] if len(p) > 2 else out.get(p[1], "")
    return out


def register_director(repo: str, session: str, goal: str = ""):
    f = run_root(repo) / "deliver" / "director-sessions.tsv"
    known = director_sessions(repo)
    if session in known and (not goal or known[session] == goal):
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    new = not f.exists()
    with open(f, "a", encoding="utf-8", newline="") as fh:
        if new:
            fh.write("# ts\tsession\tgoal\tgoal_uid\n")
        fh.write(f"{iso(now())}\t{session}\t{goal}\t{goal_uid(repo, goal)}\n")


def without_directors(trs: list, repo: str) -> list:
    """A slice never counts the director's main-session calls (they get rows of their own)."""
    d = director_sessions(repo)
    return [t for t in trs if not (t.role == "orchestrator" and t.session in d)]


# ---------- marks and windows ----------

def read_marks(run_dir: Path) -> list[dict]:
    f = run_dir / "usage-marks.tsv"
    if not f.exists():
        return []
    rows = []
    for line in f.read_text(encoding="utf-8").splitlines():
        p = line.split("\t")
        if len(p) >= 7 and not line.startswith("#"):
            rows.append(dict(zip(("ts", "session", "slice", "stage", "branch", "skill_version", "skill_sha"), p)))
            rows[-1]["t"] = ts(p[0])
    return rows


def windows_from_marks(marks: list[dict]) -> dict[str, dict]:
    first: dict[str, dt.datetime] = {}
    info: dict[str, dict] = defaultdict(lambda: {"sessions": set(), "branch": "", "stages": []})
    for m in marks:
        s = m["slice"]
        first[s] = min(first.get(s, m["t"]), m["t"])
        i = info[s]
        i["sessions"].add(m["session"])
        i["stages"].append((m["t"], m["stage"]))
        if m["branch"] and m["stage"] != "plan":
            i["branch"] = m["branch"]
        i["skill_version"], i["skill_sha"] = m["skill_version"], m["skill_sha"]
    order = sorted(first, key=first.get)
    out = {}
    for k, s in enumerate(order):
        end = first[order[k + 1]] if k + 1 < len(order) else now()
        out[s] = dict(info[s], start=first[s], end=end, approx=False)
    return out


# ---------- attribution ----------

def in_window(t, w):
    return w["start"] <= t < w["end"]


def other_issue(meta: dict, issue: str) -> bool:
    nums = re.findall(r"#(\d+)", meta.get("description", ""))
    return bool(nums) and issue not in nums


def stage_at(w: dict, t: dt.datetime, role: str, branch: str, base: str) -> str:
    stages = sorted(w.get("stages") or [])
    cur = ""
    for st, name in stages:
        if st <= t:
            cur = name
    if cur:
        return cur
    if role == "planner":
        return "plan"
    if role == "implementer":
        return "build"
    return "plan" if branch in ("", base) else "build"


def attribute(trs: list[Transcript], w: dict, issue: str, base: str):
    """Yield (transcript, call) pairs for one slice window."""
    sessions = w.get("sessions") or set()
    for tr in trs:
        if tr.role == "orchestrator":
            for c in tr.calls:
                on_branch = w["branch"] and c["branch"] == w["branch"]
                marked = tr.session in sessions and in_window(c["ts"], w)
                on_base = marked and c["branch"] in (base, "")
                # A marked session from another repo's worktree records that checkout's branch,
                # so its branch says nothing about this slice: the marks' window decides.
                if on_branch or on_base or (marked and tr.foreign):
                    yield tr, c
        else:
            if tr.session not in sessions and not (w["branch"] and any(c["branch"] == w["branch"] for c in tr.calls)):
                continue
            if other_issue(tr.meta, issue):
                continue
            for c in tr.calls:
                if in_window(c["ts"], w):
                    yield tr, c


def summarise(repo, issue, slice_, w, trs, base, root, prices, pr="", note=""):
    pairs = list(attribute(trs, w, issue, base))
    if not pairs:
        return None
    by_role = {r: Counter() for r in ROLES}
    models = {r: Counter() for r in ROLES}
    per_call, contexts = [], defaultdict(list)
    used_tr = defaultdict(list)
    for tr, c in pairs:
        r = tr.role
        by_role[r]["calls"] += 1
        for k in TOKENS:
            by_role[r][k] += c.get(k, 0)
        models[r][c["model"]] += 1
        cst = cost(c["model"], c, prices)
        by_role[r]["cost_micro"] += round(cst * 1e6)
        ctx = c.get("input", 0) + c.get("cache_read", 0) + c.get("cw5m", 0) + c.get("cw1h", 0)
        contexts[r].append(ctx)
        used_tr[id(tr)].append(c)
        per_call.append([iso(c["ts"]), r, tr.path.stem.replace("agent-", "")[:12], c["model"],
                         stage_at(w, c["ts"], r, c["branch"], base), c["input"], c["output"], c["thinking"],
                         c["cache_read"], c["cw5m"], c["cw1h"], f"{cst:.4f}", c["prev"]])
    per_call.sort()

    # Where context came from: tool results, and what they cost while they stayed in context.
    adds = defaultdict(Counter)
    for tr in trs:
        calls = used_tr.get(id(tr))
        if not calls:
            continue
        idx = {id(c): i for i, c in enumerate(tr.calls)}
        positions = sorted(idx[id(c)] for c in calls)
        for res in tr.results:
            if not in_window(res["ts"], w) and tr.role != "orchestrator":
                continue
            later = sum(1 for p in positions if p >= res["after"])
            if later == 0:
                continue
            key = (tr.role, res["tool"], res["target"])
            adds[key]["count"] += 1
            adds[key]["tokens"] += res["tokens"]
            adds[key]["carried"] += res["tokens"] * later
    top = sorted(adds.items(), key=lambda kv: -kv[1]["carried"])[:25]

    times = [c["ts"] for _, c in pairs]
    start, end = min(times), max(times)
    orch = [tr for tr in trs if tr.role == "orchestrator" and id(tr) in used_tr]
    turns = sum(1 for tr in orch for t in tr.turns if start <= t <= end)
    asks = sum(1 for tr in orch for t in tr.asks if start <= t <= end)
    impl_start = min((c["ts"] for tr, c in pairs if tr.role == "implementer"), default=None)
    rr = norm(root)
    orch_edits = sum(1 for tr in orch for t, p in tr.edits
                     if impl_start and impl_start <= t <= end and norm(p).startswith(rr + os.sep))
    versions = Counter()
    for tr in orch:
        versions.update(tr.versions)

    git = git_stats(repo, w["branch"], base, pr)
    row = {
        "collected_at": iso(now()), "repo": repo, "issue": issue, "slice": slice_, "branch": w["branch"],
        "pr": git.get("pr", pr), "approx": int(w["approx"]), "skill": "implement",
        "skill_version": w.get("skill_version", ""), "skill_sha": w.get("skill_sha", ""),
        "claude_code": versions.most_common(1)[0][0] if versions else "",
        "start": iso(start), "end": iso(end), "wall_min": round((end - start).total_seconds() / 60),
        "user_turns": turns, "questions": asks, "orch_code_edits": orch_edits,
        "commits": git.get("commits", ""), "files": git.get("files", ""), "additions": git.get("additions", ""),
        "deletions": git.get("deletions", ""), "test_files": git.get("test_files", ""), "note": note,
    }
    total_tok, total_cost = 0, 0.0
    for r in ROLES:
        b = by_role[r]
        cw = b["cw5m"] + b["cw1h"]
        c = b["cost_micro"] / 1e6
        row.update({f"{r}_model": "+".join(m.replace("claude-", "") for m, _ in models[r].most_common()),
                    f"{r}_calls": b["calls"], f"{r}_input": b["input"], f"{r}_output": b["output"],
                    f"{r}_cache_read": b["cache_read"], f"{r}_cache_write": cw, f"{r}_cost": f"{c:.2f}"})
        total_tok += b["input"] + b["output"] + b["cache_read"] + cw
        total_cost += c
    row["total_tokens"], row["total_cost"] = total_tok, f"{total_cost:.2f}"
    row["unpriced"] = unpriced((c["model"] for _, c in pairs), prices)
    row.update(slice_metrics(repo, issue, slice_))
    row.update(insights(repo, issue, slice_, row.get("pr", ""), w["branch"], base, root, start, end))

    detail = {
        "row": row,
        "prices_as_of": prices.get("as_of"),
        "context": {r: {"calls": len(v), "max": max(v), "median": int(statistics.median(v))}
                    for r, v in contexts.items() if v},
        "by_stage": stage_totals(per_call),
        "top_context": [{"role": k[0], "tool": k[1], "target": k[2], "count": v["count"],
                         "tokens": v["tokens"], "carried_tokens": v["carried"]} for k, v in top],
    }
    return row, detail, per_call


# ---------- metrics from events and decisions (reference/metrics.md) ----------

def read_events(root: Path) -> list[dict]:
    f = root / "events.jsonl"
    out = []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get("ts") and e.get("type"):
                out.append(e)
    return out


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _int(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def slice_metrics(repo: str, issue, slice_) -> dict:
    """Decisions, iterations and quality for one slice, from what its roles recorded."""
    root = run_root(repo)
    key = (str(issue), str(slice_))
    evs = sorted((e for e in read_events(root) if (str(e.get("issue")), str(e.get("slice"))) == key),
                 key=lambda e: e["ts"])
    decs = [d for d in read_csv(root / "decisions.csv") if (d.get("issue"), d.get("slice")) == key]
    if not evs and not decs:
        return {}

    def of(t):
        return [e for e in evs if e.get("type") == t]

    def last(t, k):
        vals = [e[k] for e in of(t) if k in e]
        return vals[-1] if vals else ""

    auto = {d["id"] for d in decs if d.get("by") == "agent" and d.get("status") == "taken"}
    owner = {d["id"] for d in decs if d.get("by") == "owner"}
    wait = 0.0
    for i in owner:
        asked = [ts(d["ts"]) for d in decs if d["id"] == i and d.get("status") == "asked"]
        answered = [ts(d["ts"]) for d in decs if d["id"] == i and d.get("status") == "answered"]
        if asked:
            wait += ((min(answered) if answered else now()) - min(asked)).total_seconds() / 60
    parked, since = 0.0, None
    for e in evs:
        if e["type"] == "park" and since is None:
            since = ts(e["ts"])
        elif e["type"] == "unpark" and since is not None:
            parked += (ts(e["ts"]) - since).total_seconds() / 60
            since = None
    if since is not None:
        parked += (now() - since).total_seconds() / 60
    checks = of("checks")
    passes = [e for e in checks if "first_pass" in e]
    first_pass = "" if not passes else int(str(passes[0].get("first_pass")).lower() == "true")
    # Warnings and runtime errors: the latest scan of each check (run.sh scan), against the
    # default branch's baseline where one is recorded (<root>/baseline.tsv).
    latest = {}
    for e in checks:
        if "warnings" in e or "runtime_errors" in e:
            latest[e.get("check", "all")] = e
    base = {}
    for line in (root / "baseline.tsv").read_text(encoding="utf-8").splitlines() if (root / "baseline.tsv").exists() else []:
        parts = line.split("\t")
        if len(parts) >= 2 and not line.startswith("#"):
            base[parts[0]] = _int(parts[1])
    warnings = sum(_int(e.get("warnings")) for e in latest.values()) if latest else ""
    based = [c for c in latest if c in base]
    warnings_new = sum(max(0, _int(latest[c].get("warnings")) - base[c]) for c in based) if based else ""
    runtime = sum(_int(e.get("runtime_errors")) for e in latest.values()) if latest else ""
    goal = goal_label(next((e["goal"] for e in reversed(evs) if e.get("goal")), ""))
    uid = next((e["goal_uid"] for e in reversed(evs) if e.get("goal_uid")), "") or goal_uid(repo, goal)
    return {
        "goal": goal, "goal_uid": uid,
        "lane": lane_slot(next((e["lane"] for e in reversed(evs) if e.get("lane") not in (None, "")), "")),
        "auto_decisions": len(auto), "owner_decisions": len(owner),
        "owner_wait_min": round(wait), "parked_min": round(parked),
        "plan_rounds": len(of("plan_round")), "design_rounds": len(of("design_check")),
        "blocks": len(of("block")), "review_rounds": len(of("review_round")),
        "model_escalations": len(of("escalation")),
        "standards_new": last("standards", "new"),
        "review_confirmed": sum(_int(e.get("confirmed")) for e in of("review")) if of("review") else "",
        "review_plausible": sum(_int(e.get("plausible")) for e in of("review")) if of("review") else "",
        "checks_first_pass": first_pass, "screenshot_diffs": last("screenshots", "diffs"),
        "merge_route": last("merge", "route"),
        "warnings": warnings, "warnings_new": warnings_new, "runtime_errors": runtime,
    }


# ---------- what was built: links, summary, diff metrics, pictures ----------

def repo_metric_patterns(root: str) -> dict:
    """Default patterns, extended by implement.config.json's optional "metrics" block."""
    pats = {"suppression": list(SUPPRESSION_PATTERNS), "todo": list(TODO_PATTERNS), "test": list(TEST_PATTERNS)}
    cfg = Path(root) / ".claude" / "implement.config.json"
    try:
        m = json.loads(cfg.read_text(encoding="utf-8")).get("metrics") or {}
    except (OSError, ValueError):
        m = {}
    for key, name in (("suppression", "suppression_patterns"), ("todo", "todo_patterns"), ("test", "test_patterns")):
        pats[key] += [p for p in m.get(name, []) if isinstance(p, str)]
    return {k: re.compile("|".join(f"(?:{p})" for p in v)) for k, v in pats.items()}


def summary_of(body: str, fallback: str) -> str:
    """The first sentence or bullet under the PR's Summary/What heading, as plain text."""
    text = body or ""
    m = re.search(r"^#{1,4}\s*(Summary|What)\b[^\n]*\n(.*?)(?=^#{1,4}\s|\Z)", text, re.M | re.S | re.I)
    section = m.group(2) if m else re.sub(r"^(Closes|Fixes|Resolves|Refs)\s+#\d+.*$", "", text, flags=re.M | re.I)
    for para in re.split(r"\n\s*\n", section):
        line = para.strip()
        if not line or line.startswith(("<!--", "|", "```")):
            continue
        line = re.sub(r"^[-*+]\s+|^\d+\.\s+", "", line.splitlines()[0] if line.startswith(("-", "*", "+")) else " ".join(line.split()))
        line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"[*_`]+", "", line).strip()
        sentence = re.split(r"(?<=[.!?])\s+(?=[A-Z])", line)[0]
        if sentence:
            return (sentence[:237] + "...") if len(sentence) > 240 else sentence
    return fallback


def diff_metrics(diff: str, pats: dict) -> dict:
    added = test_added = 0
    counts = {"suppressions_added": 0, "todos_added": 0, "tests_added": 0}
    path = ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            path = path[2:] if path.startswith("b/") else path
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        text = line[1:]
        added += 1
        is_test = bool(TEST_PATH.search(path))
        test_added += is_test
        counts["suppressions_added"] += bool(pats["suppression"].search(text))
        counts["todos_added"] += bool(pats["todo"].search(text))
        counts["tests_added"] += bool(is_test and pats["test"].search(text))
    counts["test_line_share"] = f"{test_added / added:.2f}" if added else ""
    return counts


def is_picture(f: Path, base: Path | None = None) -> bool:
    """An app picture: an image file that is not a design reference."""
    if f.suffix.lower() not in IMAGE_EXT or DESIGN_NAME.search(f.stem):
        return False
    parts = f.relative_to(base).parts[:-1] if base and f.is_relative_to(base) else ()
    return not any(p.lower() in DESIGN_DIRS for p in parts)


def slice_images(run_dir: Path, slice_: str, start, end, evs: list[dict]) -> int:
    """Keep up to MAX_IMAGES pictures of the slice in <run>/usage/<slice>-img/; return how many."""
    dest = run_dir / "usage" / f"{slice_}-img"
    have = sorted(p for p in dest.glob("*") if is_picture(p)) if dest.exists() else []
    if have:
        return len(have)
    sources = []
    dirs = [e.get("dir") for e in evs if e.get("type") == "screenshots" and e.get("dir")]
    for d in dirs[-1:]:
        p = Path(local_path(d))
        if p.is_dir():
            sources += [f for f in sorted(p.rglob("*")) if is_picture(f, p)]
    if not sources:
        for d in sorted(p for g in ("shots*", "screenshots*") for p in run_dir.glob(g) if p.is_dir()):
            for f in sorted(d.rglob("*")):
                if not is_picture(f, d):
                    continue
                t = dt.datetime.fromtimestamp(f.stat().st_mtime, dt.timezone.utc)
                if (start is None or t >= start) and (end is None or t <= end + dt.timedelta(hours=6)):
                    sources.append(f)
    sources = sources[:MAX_IMAGES]
    if not sources:
        return 0
    dest.mkdir(parents=True, exist_ok=True)
    import shutil
    for i, f in enumerate(sources):
        shutil.copy2(f, dest / f"{i + 1:02d}-{f.name}")
    return len(sources)


def insights(repo: str, issue, slice_, pr, branch: str, base: str, root: str, start=None, end=None) -> dict:
    """Links, titles, a one-line summary, added-line metrics and kept pictures for one slice."""
    out = {}
    iss = sh("gh", "issue", "view", str(issue), "--repo", repo, "--json", "title,url,body")
    if iss:
        try:
            d = json.loads(iss)
            out["issue_title"], out["issue_url"] = d.get("title", ""), d.get("url", "")
            m = re.search(r"^Part of:\s*#(\d+)", d.get("body") or "", re.M)
            # The same rule as the deliver skill's graph.sh: a Part of: line, else the GitHub
            # parent of a sub-issue (reference/ready.md, "How structure is read").
            out["parent"] = m.group(1) if m else sh("gh", "api", f"repos/{repo}/issues/{issue}/parent", "--jq", ".number")
        except ValueError:
            pass
    diff = ""
    if pr:
        raw = sh("gh", "pr", "view", str(pr), "--repo", repo, "--json", "title,url,body")
        if raw:
            try:
                d = json.loads(raw)
                out["pr_title"], out["pr_url"] = d.get("title", ""), d.get("url", "")
                out["summary"] = summary_of(d.get("body", ""), d.get("title", ""))
            except ValueError:
                pass
        diff = sh("gh", "pr", "diff", str(pr), "--repo", repo)
    elif branch and sh("git", "rev-parse", "--verify", "--quiet", branch, cwd=root or None):
        diff = sh("git", "diff", f"origin/{base}...{branch}", cwd=root or None)
    if not out.get("summary"):
        out["summary"] = out.get("issue_title", "")
    if diff:
        out.update(diff_metrics(diff, repo_metric_patterns(root)))
    run_dir = run_root(repo) / str(issue)
    evs = [e for e in read_events(run_root(repo)) if (str(e.get("issue")), str(e.get("slice"))) == (str(issue), str(slice_))]
    out["images"] = slice_images(run_dir, str(slice_), start, end, evs) if run_dir.exists() else 0
    return out


def stage_totals(per_call):
    out = defaultdict(lambda: Counter())
    for p in per_call:
        k = f"{p[4]}/{p[1]}"
        out[k]["calls"] += 1
        out[k]["cache_read"] += p[8]
        out[k]["output"] += p[6]
        out[k]["cost_micro"] += round(float(p[11]) * 1e6)
    return {k: {"calls": v["calls"], "output": v["output"], "cache_read": v["cache_read"],
                "cost": round(v["cost_micro"] / 1e6, 2)} for k, v in sorted(out.items())}


def git_stats(repo, branch, base, pr):
    """PR size from GitHub when a PR exists (works after the branch is deleted), else git."""
    fields = "number,additions,deletions,changedFiles,files,commits"
    data = None
    if pr:
        raw = sh("gh", "pr", "view", str(pr), "--repo", repo, "--json", fields)
        data = json.loads(raw) if raw else None
    elif branch:
        raw = sh("gh", "pr", "list", "--repo", repo, "--state", "all", "--head", branch, "--json", fields, "--limit", "1")
        lst = json.loads(raw) if raw else []
        data = lst[0] if lst else None
    if data:
        files = [f.get("path", "") for f in data.get("files") or []]
        return {"pr": data.get("number", pr), "commits": len(data.get("commits") or []),
                "files": data.get("changedFiles", len(files)), "additions": data.get("additions", ""),
                "deletions": data.get("deletions", ""),
                "test_files": sum(1 for p in files if re.search(r"(test|spec)", p, re.I))}
    if branch and sh("git", "rev-parse", "--verify", "--quiet", branch):
        stat = sh("git", "diff", "--shortstat", f"origin/{base}...{branch}")
        nums = [int(x) for x in re.findall(r"(\d+) (?:file|insertion|deletion)", stat)]
        names = sh("git", "diff", "--name-only", f"origin/{base}...{branch}").splitlines()
        return {"commits": sh("git", "rev-list", "--count", f"origin/{base}..{branch}"),
                "files": nums[0] if nums else 0, "additions": nums[1] if len(nums) > 1 else 0,
                "deletions": nums[2] if len(nums) > 2 else 0,
                "test_files": sum(1 for p in names if re.search(r"(test|spec)", p, re.I))}
    return {}


# ---------- output ----------

def write_outputs(repo, run_dir: Path, slice_, row, detail, per_call):
    out = run_dir / "usage"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{slice_}.json").write_text(json.dumps(detail, indent=1, default=str), encoding="utf-8")
    with open(out / f"{slice_}.calls.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["ts", "role", "agent", "model", "stage", "input", "output", "thinking", "cache_read",
                    "cw5m", "cw1h", "cost", "after_tools"])
        w.writerows(per_call)
    for path in (run_root(repo) / "usage.csv", HOME / "usage-all.csv"):
        upsert(path, row)


def upsert(path: Path, row: dict):
    rows = []
    if path.exists():
        with open(path, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
    key = (row["repo"], row["issue"], row["slice"])
    rows = [r for r in rows if (r.get("repo"), r.get("issue"), r.get("slice")) != key] + [row]
    rows.sort(key=lambda r: (r.get("start", ""), r.get("repo", "")))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def print_row(row):
    roles = ", ".join(f"{r} ${row[f'{r}_cost']} ({row[f'{r}_calls']} calls)" for r in ROLES if int(row[f"{r}_calls"]))
    print(f"#{row['issue']} {row['slice']}: ${row['total_cost']} est., {row['total_tokens']:,} tokens; {roles}; "
          f"{row['wall_min']} min{'; approx' if row['approx'] else ''}"
          + (f"; WARNING: {too_low(row['unpriced'])}" if row["unpriced"] else ""))


# ---------- commands ----------

def installed_version():
    """Version of the installed skill (not this checkout), and when it was installed."""
    skill = CONFIG / "skills" / "implement"
    if not (skill / "SKILL.md").exists():
        skill = HERE.parent
    v = ""
    for line in (skill / "SKILL.md").read_text(encoding="utf-8").splitlines()[:12]:
        if line.startswith("version:"):
            v = line.split(":", 1)[1].strip()
    stamp = skill / ".ai-sdlc-version"
    sha = stamp.read_text(encoding="utf-8").strip() if stamp.exists() else sh("git", "-C", str(skill), "rev-parse", "--short", "HEAD")
    at = dt.datetime.fromtimestamp(stamp.stat().st_mtime, dt.timezone.utc) if stamp.exists() else None
    return v, sha, at


def starts_before_its_marks(wins: dict[str, dict], rows: list[dict]):
    """A slice first marked after its planning began (no "plan" mark, e.g. marks were added
    mid-run) starts where the issue's previous collected slice ended. Not when the slice marked
    just before it has no PR or no row yet: the time in between is that slice's own (one build
    raised as two PRs), and taking it would count it twice."""
    order = sorted(wins, key=lambda s: wins[s]["start"])
    marked = {s: wins[s]["start"] for s in order}
    for k, s in enumerate(order):
        w = wins[s]
        if "plan" in [n for _, n in w["stages"]]:
            continue
        before = order[k - 1] if k else None
        if before and "pr" not in [n for _, n in wins[before]["stages"]]:
            continue
        ends = [ts(r["end"]) for r in rows if before is None or r.get("slice") == before]
        ends = [e for e in ends if e < marked[s]]
        if ends:
            w["start"], w["approx"] = max(ends) + dt.timedelta(seconds=1), True


def cmd_collect(a):
    run_dir = run_root(a.repo) / a.issue
    marks = read_marks(run_dir)
    if not marks:
        sys.exit(f"no marks in {run_dir / 'usage-marks.tsv'}; use backfill for runs without marks")
    wins = windows_from_marks(marks)
    slices = [a.slice] if a.slice else list(wins)
    starts_before_its_marks(wins, [r for r in read_csv(run_root(a.repo) / "usage.csv")
                                   if r.get("issue") == a.issue and r.get("end")])
    root, base, prices = repo_root(), default_branch(), load_prices()
    marked = set().union(*(wins[s]["sessions"] for s in slices if s in wins)) - {"unknown", ""}
    since = min((wins[s]["start"] for s in slices if s in wins), default=now())
    trs = without_directors(transcripts(root, since, marked), a.repo)
    for s in slices:
        if s not in wins:
            print(f"no marks for slice {s}", file=sys.stderr)
            continue
        # Marks that never left the default branch and have no build stage give a window with
        # nothing to tell this slice's calls from everyone else's: refuse, and point at backfill.
        w = wins[s]
        stages = {n for _, n in w["stages"]}
        if (not w["branch"] or w["branch"] == base) and "build" not in stages and not getattr(a, "force", False):
            print(f"#{a.issue} {s}: marks are too sparse to attribute (no build mark, none on a slice branch); "
                  f"recover it with `usage.py audit --repo {a.repo}`, which prints the backfill command "
                  f"(or pass --force)", file=sys.stderr)
            continue
        res = summarise(a.repo, a.issue, s, wins[s], trs, base, root, prices, a.pr if a.slice else "", a.note)
        if res:
            write_outputs(a.repo, run_dir, s, *res)
            print_row(res[0])
        else:
            found = sorted({tr.session[:8] for tr in trs if tr.role == "orchestrator"})
            print(f"#{a.issue} {s}: nothing written - no calls attributed to the slice "
                  f"({len(trs)} transcripts read under {PROJECTS}, sessions {', '.join(found) or 'none'}; "
                  f"marked sessions {', '.join(sorted(m[:8] for m in w['sessions'])) or 'none'}; "
                  f"branch {w['branch'] or '-'}, window {iso(w['start'])}..{iso(w['end'])}). "
                  f"Transcripts older than cleanupPeriodDays are gone; run from the repo's checkout.",
                  file=sys.stderr)


def cmd_backfill(a):
    """Runs without marks: slices from branch names, windows between them (approximate)."""
    root, base, prices = repo_root(), default_branch(), load_prices()
    since = ts(a.since) if a.since else now() - dt.timedelta(days=60)
    trs = without_directors(transcripts(root, since), a.repo)
    pat = re.compile(rf"^{re.escape(a.branch_prefix)}({a.issue}(?:-.+)?)$")
    spans: dict[str, list] = {}
    for tr in trs:
        if tr.role != "orchestrator":
            continue
        for c in tr.calls:
            m = pat.match(c["branch"] or "")
            if m:
                s = spans.setdefault(c["branch"], [c["ts"], c["ts"], set(), m.group(1)])
                s[0], s[1] = min(s[0], c["ts"]), max(s[1], c["ts"])
                s[2].add(tr.session)
    if not spans:
        sys.exit(f"no transcripts on branches {a.branch_prefix}{a.issue}*")
    # The run starts at the first /implement invocation or subagent that names the issue.
    first_mention = [c["ts"] for tr in trs if tr.role != "orchestrator" and f"#{a.issue}" in tr.meta.get("description", "")
                     for c in tr.calls[:1]]
    order = sorted(spans.items(), key=lambda kv: kv[1][0])
    v, sha, installed_at = installed_version()
    run_dir = run_root(a.repo) / a.issue
    # Slice k runs from the end of slice k-1's branch work to the end of its own, so the
    # planning and merging between two slices count towards the later one, and nothing twice.
    for k, (branch, (first, last, sessions, slice_)) in enumerate(order):
        if k == 0:
            start = min([first] + [t for t in first_mention if t < first and (first - t).days < 7])
        else:
            start = order[k - 1][1][1] + dt.timedelta(seconds=1)
        # Work done before the current install ran an older, unrecorded skill version.
        older = installed_at is not None and start < installed_at
        w = {"start": start, "end": last + dt.timedelta(seconds=1), "branch": branch,
             "sessions": sessions, "stages": [], "approx": True,
             "skill_version": a.skill_version or ("unknown" if older else v),
             "skill_sha": a.skill_sha or (f"pre-{sha}" if older else sha)}
        res = summarise(a.repo, a.issue, slice_, w, trs, base, root, prices)
        if res and not res[0]["pr"] and not a.all:
            print(f"#{a.issue} {slice_}: skipped (no PR yet; collect it with marks, or pass --all)")
            continue
        if res:
            write_outputs(a.repo, run_dir, slice_, *res)
            print_row(res[0])


def cmd_report(a):
    path = run_root(a.repo) / "usage.csv" if a.repo else HOME / "usage-all.csv"
    if not path.exists():
        sys.exit(f"no ledger at {path}")
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    num = lambda r, k: float(r.get(k) or 0)
    L = [f"# Token usage report", "", f"Source: `{path}` ({len(rows)} slices). Costs are API-equivalent "
         f"estimates from prices.json.", "", "## Per slice", "",
         "| Start | Repo | Issue | Slice | PR | Skill | Cost | Orch | Planner | Impl | Review | Other | Tokens | Lines +/- | $/100 lines | Turns | Orch edits |",
         "| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        lines = num(r, "additions") + num(r, "deletions")
        per = f"{100 * num(r, 'total_cost') / lines:.2f}" if lines else ""
        L.append(f"| {r['start'][:10]} | {r['repo'].split('/')[-1]} | #{r['issue']} | {r['slice']}{' ~' if r['approx'] == '1' else ''} | "
                 f"{r['pr']} | {r['skill_version']}@{r['skill_sha']} | ${r['total_cost']} | ${r['orchestrator_cost']} | "
                 f"${r['planner_cost']} | ${r['implementer_cost']} | ${r.get('review_cost') or '0.00'} | ${r['other_cost']} | {int(num(r, 'total_tokens')) / 1e6:.1f}M | "
                 f"{r['additions']}/{r['deletions']} | {per} | {r['user_turns']} | {r['orch_code_edits']} |")
    L += ["", "`~` = backfilled without marks (approximate windows).", "", "## Per skill version", "",
          "| Skill version | Slices | Median cost | Median $/100 lines | Orch share | Planner share | Impl share | Review share |",
          "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    groups = defaultdict(list)
    for r in rows:
        groups[f"{r['skill_version']}@{r['skill_sha']}"].append(r)
    for g, rs in groups.items():
        tot = sum(num(r, "total_cost") for r in rs) or 1
        per = [100 * num(r, "total_cost") / (num(r, "additions") + num(r, "deletions"))
               for r in rs if num(r, "additions") + num(r, "deletions")]
        share = lambda role: f"{100 * sum(num(r, role + '_cost') for r in rs) / tot:.0f}%"
        L.append(f"| {g} | {len(rs)} | ${statistics.median(num(r, 'total_cost') for r in rs):.2f} | "
                 f"{f'{statistics.median(per):.2f}' if per else ''} | {share('orchestrator')} | {share('planner')} | {share('implementer')} | {share('review')} |")
    drows = read_csv(run_root(a.repo) / "director.csv" if a.repo else HOME / "director-all.csv")
    missing = unpriced((m for r in rows + drows for m in row_models(r)), load_prices())
    if missing:
        L[4:4] = [f"**Warning:** {too_low(missing)}.", ""]
    if drows:
        dcost = sum(num(r, "total_cost") for r in drows)
        scost = sum(num(r, "total_cost") for r in rows)
        L += ["", "## Director (/deliver), outside any slice", "",
              f"{len({r['session'] for r in drows})} sessions over {len(drows)} days: ${dcost:.2f} est. "
              f"({100 * dcost / ((dcost + scost) or 1):.0f}% of lanes and director together), "
              f"{sum(num(r, 'calls') for r in drows):.0f} calls.", "",
              "| Day | Repo | Session | Goal | Calls | Median context | Cost |", "| --- | --- | --- | --- | ---: | ---: | ---: |"]
        for r in drows:
            L.append(f"| {r['day']} | {r['repo'].split('/')[-1]} | {r['session'][:8]} | {r.get('goal', '')} | {r['calls']} | "
                     f"{int(num(r, 'context_median')):,} | ${r['total_cost']} |")
    # Where the tokens went: the biggest context additions across collected slices.
    adds = defaultdict(Counter)
    stages = defaultdict(Counter)
    for r in rows:
        f = run_root(r["repo"]) / r["issue"] / "usage" / f"{r['slice']}.json"
        if not f.exists():
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        for t in d.get("top_context", []):
            k = (t["role"], t["tool"], t["target"])
            adds[k]["count"] += t["count"]
            adds[k]["tokens"] += t["tokens"]
            adds[k]["carried"] += t["carried_tokens"]
        for k, v in d.get("by_stage", {}).items():
            stages[k]["cost"] += v["cost"]
            stages[k]["calls"] += v["calls"]
    if stages:
        L += ["", "## By stage and role", "", "| Stage/role | Calls | Cost |", "| --- | ---: | ---: |"]
        for k, v in sorted(stages.items(), key=lambda kv: -kv[1]["cost"]):
            L.append(f"| {k} | {v['calls']} | ${v['cost']:.2f} |")
    if adds:
        L += ["", "## Biggest context additions", "",
              "Tool results ranked by *carried* tokens: their size times the calls that re-read them afterwards. "
              "These are the reads to shrink, digest or move to a cheaper agent.", "",
              "| Role | Tool | Target | Times | Tokens added | Carried |", "| --- | --- | --- | ---: | ---: | ---: |"]
        for (role, tool, tgt), v in sorted(adds.items(), key=lambda kv: -kv[1]["carried"])[:25]:
            L.append(f"| {role} | {tool} | `{tgt}` | {v['count']} | {v['tokens']:,} | {v['carried'] / 1e6:.1f}M |")
    text = "\n".join(L) + "\n"
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(a.out)
    else:
        sys.stdout.write(text)


def write_csv(path: Path, rows: list[dict], fields: list[str]):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def cmd_rollup(a):
    """The dashboard's data files, across every repo under IMPLEMENT_HOME (or one with --repo)."""
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    roots = [run_root(a.repo)] if a.repo else sorted(p for p in HOME.glob("*/*") if p.is_dir())
    slices = read_csv(run_root(a.repo) / "usage.csv" if a.repo else HOME / "usage-all.csv")
    # Refresh metric columns from the events, so answers recorded after collection show up.
    for r in slices:
        m = slice_metrics(r["repo"], r["issue"], r["slice"]) if r.get("repo") else {}
        r.update({k: v for k, v in m.items() if v != ""})
    write_csv(out / "slices.csv", slices, list(CSV_FIELDS))

    decisions, events, goals, lanes = [], [], [], []
    for root in roots:
        repo = f"{root.parent.name}/{root.name}"
        decisions += read_csv(root / "decisions.csv")
        for e in read_events(root):
            base = {k: e.get(k, "") for k in ("ts", "repo", "issue", "slice", "role", "type", "goal", "lane", "goal_uid")}
            base["repo"] = base["repo"] or repo
            rest = {k: v for k, v in e.items() if k not in base and k != "session"}
            base["detail"] = json.dumps(rest, separators=(",", ":")) if rest else ""
            events.append(base)
        for name, acc in (("goals.csv", goals), ("lanes.csv", lanes)):
            for row in read_csv(root / "deliver" / name):
                row.setdefault("repo", repo)
                if name == "lanes.csv" and row.get("issue"):
                    row["page"] = ticket_page_url(root, row["issue"])
                acc.append(row)
    write_csv(out / "decisions.csv", decisions, ["ts", "repo", "issue", "slice", "id", "class", "by", "status", "note"])
    write_csv(out / "events.csv", sorted(events, key=lambda e: e["ts"]),
              ["ts", "repo", "issue", "slice", "role", "type", "goal", "lane", "detail", "goal_uid"])
    write_csv(out / "goals.csv", goals, GOAL_FIELDS)
    write_csv(out / "lanes.csv", lanes, LANE_FIELDS)
    # The director's own usage: its own file and dataset, never part of slices.csv.
    director = read_csv(run_root(a.repo) / "director.csv" if a.repo else HOME / "director-all.csv")
    write_csv(out / "director.csv", director, DIRECTOR_FIELDS)

    # Pictures kept per slice (newest slices first); the dashboard uploads them and swaps
    # `file` for the uploaded url (deliver skill, reference/dashboard.md).
    images = []
    for r in sorted(slices, key=lambda r: r.get("start", ""), reverse=True):
        if not r.get("repo"):
            continue
        d = run_root(r["repo"]) / str(r["issue"]) / "usage" / f"{r['slice']}-img"
        for f in sorted(d.glob("*")) if d.exists() else []:
            if is_picture(f):
                cap = re.sub(r"^\d+-", "", f.stem).replace("-", " ").replace("_", " ").strip()
                images.append({"repo": r["repo"], "issue": r["issue"], "slice": r["slice"],
                               "file": str(f).replace("\\", "/"), "caption": cap})
    write_csv(out / "images.csv", images, ["repo", "issue", "slice", "file", "caption"])
    print(f"rollup: {len(slices)} slices, {len(director)} director days, {len(decisions)} decisions, "
          f"{len(events)} events, {len(goals)} goals, {len(lanes)} lanes, {len(images)} pictures -> {out}")
    missing = unpriced((m for r in slices + director for m in row_models(r)), load_prices())
    if missing:
        print(f"rollup: WARNING: {too_low(missing)}")


def cmd_enrich(a):
    """Fill links, titles, summaries, diff metrics and pictures for slices already collected.
    Cost and time columns are never touched."""
    root, base = repo_root(), default_branch()
    paths = [run_root(a.repo) / "usage.csv", HOME / "usage-all.csv"]
    rows = [r for r in read_csv(paths[0]) if r.get("repo") == a.repo]
    done = 0
    for r in rows:
        if not a.all and r.get("issue_title") and r.get("summary"):
            continue
        start = ts(r["start"]) if r.get("start") else None
        end = ts(r["end"]) if r.get("end") else None
        new = insights(a.repo, r["issue"], r["slice"], r.get("pr", ""), r.get("branch", ""), base, root, start, end)
        for p in paths:
            for row in read_csv(p):
                if (row.get("repo"), row.get("issue"), row.get("slice")) == (a.repo, r["issue"], r["slice"]):
                    row.update({k: v for k, v in new.items() if k in INSIGHT_FIELDS})
                    upsert(p, row)
                    break
        done += 1
        print(f"#{r['issue']} {r['slice']}: {new.get('pr_title') or new.get('issue_title', '')[:60]} "
              f"(suppressions {new.get('suppressions_added', '-')}, tests {new.get('tests_added', '-')}, "
              f"pictures {new.get('images', 0)})")
    print(f"enrich: {done} slices updated for {a.repo}")


def find_transcript(session: str) -> Path | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", session or ""):
        return None
    found = sorted(PROJECTS.glob(f"*/{session}.jsonl"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def context_of(c: dict) -> int:
    return c.get("input", 0) + c.get("cache_read", 0) + c.get("cw5m", 0) + c.get("cw1h", 0)


def director_rows(repo: str, path: Path, goal: str, prices: dict, source: str) -> list[dict]:
    """One row per UTC day of a director session: its main-session calls, plus subagent calls
    that name no issue (a subagent that names one, e.g. a launch planner, belongs to that slice)."""
    session = path.stem
    main = Transcript(path, "orchestrator", session, None, "")
    subs = []
    for sf in sorted((path.parent / session / "subagents").glob("agent-*.jsonl")):
        mp = sf.with_suffix(".meta.json")
        meta = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
        if re.search(r"#\d+", meta.get("description", "")):
            continue
        subs.append(Transcript(sf, role_of(meta), session, meta, ""))
    days: dict[str, dict] = defaultdict(lambda: {"main": [], "sub": []})
    for c in main.calls:
        days[c["ts"].strftime("%Y-%m-%d")]["main"].append(c)
    for tr in subs:
        for c in tr.calls:
            days[c["ts"].strftime("%Y-%m-%d")]["sub"].append(c)
    rows = []
    for day, d in sorted(days.items()):
        calls, sub = d["main"], d["sub"]
        if not calls and not sub:
            continue
        tok = Counter()
        for c in calls:
            for k in TOKENS:
                tok[k] += c.get(k, 0)
        cst = sum(cost(c["model"], c, prices) for c in calls)
        sub_cost = sum(cost(c["model"], c, prices) for c in sub)
        sub_tokens = sum(c.get("input", 0) + c.get("output", 0) + c.get("cache_read", 0) + c.get("cw5m", 0)
                         + c.get("cw1h", 0) for c in sub)
        ctx = [context_of(c) for c in sorted(calls, key=lambda c: c["ts"])]
        times = [c["ts"] for c in calls + sub]
        models = Counter(c["model"] for c in calls)
        cw = tok["cw5m"] + tok["cw1h"]
        rows.append({
            "kind": "director", "collected_at": iso(now()), "repo": repo, "session": session, "day": day,
            "goal": goal, "model": "+".join(m.replace("claude-", "") for m, _ in models.most_common()),
            "calls": len(calls), "input": tok["input"], "output": tok["output"], "cache_read": tok["cache_read"],
            "cache_write": cw, "cost": f"{cst:.2f}", "sub_calls": len(sub), "sub_cost": f"{sub_cost:.2f}",
            "total_tokens": tok["input"] + tok["output"] + tok["cache_read"] + cw + sub_tokens,
            "total_cost": f"{cst + sub_cost:.2f}",
            "context_median": int(statistics.median(ctx)) if ctx else "", "context_max": max(ctx) if ctx else "",
            "context_last": ctx[-1] if ctx else "", "start": iso(min(times)), "end": iso(max(times)),
            "source": source, "goal_uid": goal_uid(repo, goal),
            "unpriced": unpriced((c["model"] for c in calls + sub), prices),
        })
    return rows


def upsert_director(path: Path, new: list[dict]):
    keys = {(r["repo"], r["session"], r["day"]) for r in new}
    rows = [r for r in read_csv(path) if (r.get("repo"), r.get("session"), r.get("day")) not in keys] + new
    rows.sort(key=lambda r: (r.get("day", ""), r.get("start", ""), r.get("repo", "")))
    path.parent.mkdir(parents=True, exist_ok=True)
    write_csv(path, rows, DIRECTOR_FIELDS)


def cmd_director(a):
    """The director session's own usage, per session and UTC day (kind=director)."""
    if a.transcript:
        path = Path(local_path(a.transcript))
        if not path.is_file():
            sys.exit(f"no transcript at {path}")
        source = "backfill"
    else:
        session = a.session or os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        if not session:
            sys.exit("no session: pass --session or --transcript (or run inside the director session)")
        path = find_transcript(session)
        if not path:
            sys.exit(f"no transcript for session {session} under {PROJECTS}")
        source = "collect"
    session = path.stem
    goal = goal_label(a.goal or director_sessions(a.repo).get(session, ""))
    register_director(a.repo, session, goal)
    rows = director_rows(a.repo, path, goal, load_prices(), source)
    if not rows:
        print(f"director {session[:8]}: no calls in {path}")
        return
    for p in (run_root(a.repo) / "director.csv", HOME / "director-all.csv"):
        upsert_director(p, rows)
    for r in rows:
        print(f"director {session[:8]} {r['day']}: ${r['total_cost']} est., {r['calls']} calls "
              f"(+{r['sub_calls']} subagent), context median {int(r['context_median'] or 0):,}, "
              f"last {int(r['context_last'] or 0):,}"
              + (f"; WARNING: {too_low(r['unpriced'])}" if r["unpriced"] else ""))


def cmd_context(a):
    """Context size at the session's latest call; `over` when it passes the limit."""
    session = a.session or os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    path = Path(local_path(a.transcript)) if a.transcript else find_transcript(session)
    if not path or not path.is_file():
        print(f"context: unknown (no transcript for session {session or '-'})")
        return
    last = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"assistant"' not in line or '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = d.get("message") or {}
            if d.get("type") != "assistant" or d.get("isSidechain") or msg.get("model") in (None, "", "<synthetic>"):
                continue
            u = msg.get("usage") or {}
            last = ((u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                    + (u.get("cache_creation_input_tokens") or 0))
    if last is None:
        print("context: unknown (no calls yet)")
        return
    state = "over" if a.limit and last >= a.limit else "ok"
    print(f"context {last} limit {a.limit or '-'} {state}")


def cmd_audit(a):
    """Run folders with no ledger row, why, and the command that recovers each."""
    root = run_root(a.repo)
    have = {r.get("issue") for r in read_csv(root / "usage.csv") if r.get("repo") == a.repo}
    missing = []
    for d in sorted((p for p in root.iterdir() if p.is_dir() and p.name.isdigit()), key=lambda p: int(p.name)):
        if d.name in have or not (d / "run.md").exists():
            continue
        marks = read_marks(d)
        stages = sorted({m["stage"] for m in marks})
        branches = sorted({m["branch"] for m in marks if m["branch"]})
        raw = sh("gh", "pr", "list", "--repo", a.repo, "--state", "all", "--search", f"{d.name} in:body",
                 "--json", "number,headRefName,state", "--limit", "20")
        prs = json.loads(raw) if raw else []
        heads = [p["headRefName"] for p in prs if re.search(rf"(^|[-/]){d.name}($|-)", p["headRefName"])]
        prefixes = sorted({re.sub(rf"{d.name}(-.*)?$", "", h) for h in heads})
        if not marks:
            why = "no marks (the run never called run.sh mark)"
        elif "build" not in stages and not any(b != default_branch() for b in branches):
            why = f"marks too sparse ({', '.join(stages)} on {', '.join(branches) or 'no branch'})"
        else:
            why = "marked but never collected"
        if prefixes:
            fix = " ; ".join(f"usage.py backfill --repo {a.repo} --issue {d.name} --branch-prefix {p}" for p in prefixes)
        elif marks and why == "marked but never collected":
            fix = f"usage.py collect --repo {a.repo} --issue {d.name}"
        else:
            fix = "nothing to recover: no PR or slice branch found for it"
        missing.append((d.name, why, fix))
    if not missing:
        print(f"audit: every run folder of {a.repo} has a ledger row")
        return
    print(f"audit: {len(missing)} run folders of {a.repo} have no ledger row (run from the repo's checkout; "
          f"transcripts older than Claude Code's cleanupPeriodDays are gone):")
    for n, why, fix in missing:
        print(f"  #{n}: {why}")
        print(f"     -> {fix}")


def main():
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--repo", required=True); c.add_argument("--issue", required=True)
    c.add_argument("--slice", default=""); c.add_argument("--pr", default=""); c.add_argument("--note", default="")
    c.add_argument("--force", action="store_true", help="collect even when the marks are too sparse to attribute")
    b = sub.add_parser("backfill")
    b.add_argument("--repo", required=True); b.add_argument("--issue", required=True)
    b.add_argument("--branch-prefix", default="feat/"); b.add_argument("--since", default="")
    b.add_argument("--skill-version", default=""); b.add_argument("--skill-sha", default="")
    b.add_argument("--all", action="store_true", help="include slices that have no PR yet")
    r = sub.add_parser("report")
    r.add_argument("--repo", default=""); r.add_argument("--out", default="")
    u = sub.add_parser("rollup")
    u.add_argument("--out", required=True); u.add_argument("--repo", default="")
    au = sub.add_parser("audit")
    au.add_argument("--repo", required=True)
    e = sub.add_parser("enrich")
    e.add_argument("--repo", required=True); e.add_argument("--all", action="store_true", help="redo slices already enriched")
    di = sub.add_parser("director")
    di.add_argument("--repo", required=True); di.add_argument("--session", default="")
    di.add_argument("--transcript", default="", help="backfill from a director transcript (.jsonl)")
    di.add_argument("--goal", default="")
    cx = sub.add_parser("context")
    cx.add_argument("--session", default=""); cx.add_argument("--transcript", default="")
    cx.add_argument("--limit", type=int, default=0)
    a = p.parse_args()
    a.issue = getattr(a, "issue", "").lstrip("#") if hasattr(a, "issue") else ""
    {"collect": cmd_collect, "backfill": cmd_backfill, "report": cmd_report, "rollup": cmd_rollup,
     "enrich": cmd_enrich, "audit": cmd_audit, "director": cmd_director, "context": cmd_context}[a.cmd](a)


if __name__ == "__main__":
    main()
