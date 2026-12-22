#!/usr/bin/env python3
"""machine.py: this machine's settings for a project, kept outside the repository, combined with
the project's own (reference/machine.md).

  machine.py show                    every setting in force and where it comes from
  machine.py get <key>               one value: lanes, slots, budget.cpu, budget.ram_gb, port_base,
                                     lane_model, spend.per_slice_usd, spend.per_day_usd
  machine.py set <key>=<value>...    change this machine's settings, then derive
  machine.py unset <key>...          drop settings (the project's value or the default holds again), then derive
  machine.py adopt                   copy the values the project still has committed into this machine's file
                                     (never over one already there), then derive
  machine.py derive                  write harness.env, which slot.sh and budget.sh read
  machine.py where                   print the path of this machine's file

Options: --repo O/N (default: $REPO, else .claude/implement.config.json's repo) and
--checkout DIR (default: the git checkout this runs in).

The file is <IMPLEMENT_HOME>/<owner>/<name>/machine.json. For each setting it wins; then a value
the project still has committed (harness.config.json, autonomy.yaml); then the default, which is
one lane. It holds capacity and spending only: any other key is refused, so it can never change
what agents may decide or merge. Needs Python 3.9+ and git.
"""
from __future__ import annotations

import argparse, json, os, re, subprocess, sys
from pathlib import Path

HOME = Path(os.environ.get("IMPLEMENT_HOME")
            or Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "implement")
MODELS = ("auto", "sonnet", "opus")
DEFAULTS = {"lanes": 1, "budget.cpu": 0, "budget.ram_gb": 0, "lane_model": "auto",
            "spend.per_slice_usd": 15, "spend.per_day_usd": 60}
GETTABLE = ("lanes", "slots", "budget.cpu", "budget.ram_gb", "port_base", "lane_model",
            "spend.per_slice_usd", "spend.per_day_usd")


def die(msg: str):
    sys.exit(f"machine: {msg}")


def whole(v, least: int) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= least


def problems(d) -> list[str]:
    """What is wrong with a machine file; anything it does not know is an error."""
    if not isinstance(d, dict):
        return ["it must be a JSON object"]
    out = []

    def group(name: str, fields: dict) -> None:
        g = d.get(name, {})
        if not isinstance(g, dict):
            out.append(f"{name} must be an object")
            return
        for k, v in g.items():
            if k not in fields:
                out.append(f"unknown key {name}.{k}")
            elif not fields[k](v):
                out.append(f"{name}.{k} cannot be {v!r}")

    for k in d:
        if k not in ("lanes", "slots", "budget", "worktrees", "port_base", "jobs", "lane_model", "spend"):
            out.append(f"unknown key {k} (a machine file holds capacity and spending only)")
    if "lanes" in d and not whole(d["lanes"], 1):
        out.append(f"lanes must be a whole number from 1, not {d['lanes']!r}")
    if "slots" in d and not (whole(d["slots"], 1) and (not whole(d.get("lanes"), 1) or d["slots"] >= d["lanes"])):
        out.append(f"slots must be a whole number, at least the number of lanes, not {d['slots']!r}")
    if "port_base" in d and not (whole(d["port_base"], 1) and d["port_base"] < 65536):
        out.append(f"port_base cannot be {d['port_base']!r}")
    if "lane_model" in d and d["lane_model"] not in MODELS:
        out.append(f"lane_model is one of {', '.join(MODELS)}")
    weight = {"cpu": lambda v: whole(v, 1), "ram_gb": lambda v: whole(v, 1)}
    usd = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < float("inf")
    group("budget", weight)
    group("spend", {"per_slice_usd": usd, "per_day_usd": usd})
    trees = d.get("worktrees", {})
    if not isinstance(trees, dict):
        out.append("worktrees must be an object of slot number to folder")
    else:
        for k, v in trees.items():
            if not re.fullmatch(r"[1-9]\d*", k) or not isinstance(v, str) or not v.strip():
                out.append(f"worktrees.{k} must be a slot number with a folder")
    jobs = d.get("jobs", {})
    if not isinstance(jobs, dict):
        out.append("jobs must be an object")
    else:
        for name, w in jobs.items():
            if not isinstance(w, dict) or any(k not in weight or not weight[k](v) for k, v in w.items()):
                out.append(f"jobs.{name} takes cpu and ram_gb, whole numbers from 1")
    return out


def read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        die(f"cannot read {path.as_posix()}: {e}")
    if not isinstance(d, dict):
        die(f"{path.as_posix()} must hold a JSON object")
    return d


def scalar(text: str):
    t = re.sub(r"(^|\s)#.*$", "", text).strip().strip("'\"")
    for kind in (int, float):
        try:
            return kind(t)
        except ValueError:
            pass
    return t


def autonomy_limits(text: str) -> dict:
    """wip_limit, lane_model and budget from an autonomy.yaml that still has them."""
    out, inside = {}, False
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            key, _, rest = line.partition(":")
            inside = key == "budget"
            if key in ("wip_limit", "lane_model"):
                out[key] = scalar(rest)
            if not inside:
                continue
            pairs = re.findall(r"(per_\w+)\s*:\s*([^,}#]+)", rest)
        else:
            pairs = re.findall(r"^\s+(per_\w+)\s*:\s*(.+)$", line) if inside else []
        for k, v in pairs:
            if k in ("per_slice_usd", "per_day_usd"):
                out[k] = scalar(v)
    return out


class Settings:
    def __init__(self, repo: str, checkout: Path):
        self.repo, self.checkout = repo, checkout
        self.root = HOME.joinpath(*repo.split("/"))
        self.file = self.root / "machine.json"
        self.config_file = checkout / ".claude" / "harness.config.json"
        self.machine = read_json(self.file)
        bad = problems(self.machine)
        if bad:
            die(f"{self.file.as_posix()}: " + "; ".join(bad))
        self.config = read_json(self.config_file)
        autonomy = checkout / ".claude" / "product" / "autonomy.yaml"
        self.autonomy = autonomy_limits(autonomy.read_text(encoding="utf-8-sig")) if autonomy.is_file() else {}

    def project(self, key: str):
        c, a = self.config, self.autonomy
        if key == "lanes":
            given = [v for v in (a.get("wip_limit"), c.get("slots")) if whole(v, 1)]
            return min(given) if given else None
        if key == "slots":
            return c.get("slots") if whole(c.get("slots"), 1) else None
        if key.startswith("budget."):
            return (c.get("budget") or {}).get(key[7:])
        if key.startswith("spend."):
            return a.get(key[6:])
        return {"port_base": c.get("port_base"), "worktrees": c.get("worktrees"),
                "lane_model": a.get("lane_model")}.get(key)

    def value(self, key: str):
        """(value, where it comes from)"""
        if key == "slots" and "slots" not in self.machine:  # as many as the lanes, unless said
            if "lanes" in self.machine or self.project("slots") is None:
                return self.value("lanes")
            return self.project("slots"), "project"
        if key == "lanes" and "lanes" not in self.machine and "slots" in self.machine:
            return min(self.machine["slots"], self.project("lanes") or 1), "project" if self.project("lanes") else "default"
        at = self.machine
        for part in key.split("."):
            at = at.get(part) if isinstance(at, dict) else None
        if at is not None:
            return at, "machine"
        given = self.project(key)
        return (given, "project") if given is not None else (DEFAULTS.get(key), "default")

    def jobs(self) -> dict:
        mine, out = self.machine.get("jobs") or {}, {}
        unknown = sorted(set(mine) - set(self.config.get("jobs") or {}))
        if unknown:
            die(f"jobs not in harness.config.json: {', '.join(unknown)}")
        for name, job in (self.config.get("jobs") or {}).items():
            out[name] = {**job, **mine.get(name, {})}  # `exclusive` is the project's: a machine file cannot hold it
        return out

    def stranded(self) -> list[str]:
        """Held slots above the number of lanes: slot.sh could no longer see or release them."""
        folder, out = self.root / "harness" / "slots", []
        for d in folder.iterdir() if folder.is_dir() else []:
            if d.name.isdigit() and int(d.name) > self.value("slots")[0]:
                held = d / "worktree"
                tree = held.read_text(encoding="utf-8").strip() if held.is_file() else ""
                if tree and Path(tree).is_dir():
                    out.append(f"slot {d.name} is held by {tree}")
        return sorted(out)


def file_hash(path: Path, checkout: Path, *flags: str) -> str:
    p = subprocess.run(["git", "hash-object", *flags, str(path)], cwd=checkout, capture_output=True, text=True)
    if p.returncode:
        die(f"git hash-object failed: {p.stderr.strip()}")
    return p.stdout.strip()


def env_text(s: Settings) -> str:
    """harness.env: what slot.sh and budget.sh source (reference/config.md, "Derived settings")."""
    def name(k: str) -> str:
        return re.sub(r"[^A-Za-z0-9]", "_", k).upper()

    def quoted(v) -> str:
        t = str(v)
        return t if re.fullmatch(r"\d+", t) else "'" + t.replace("'", "'\\''") + "'"

    c = s.config
    port_base = s.value("port_base")[0]
    if not whole(port_base, 1) or not whole(c.get("port_block"), 1):
        die("harness.config.json needs port_base and port_block")
    rows = [("CONFIG_SHA", file_hash(s.config_file, s.checkout)),
            ("MACHINE_SHA", file_hash(s.file, s.checkout, "--no-filters") if s.file.is_file() else "none"),
            ("SLOTS", s.value("slots")[0]), ("PORT_BASE", port_base), ("PORT_BLOCK", c["port_block"])]
    trees = s.value("worktrees")[0] or {}
    rows += [(f"WORKTREE_{int(k)}", trees[k]) for k in sorted(trees, key=int) if int(k) <= s.value("slots")[0]]
    rows += [(f"HPORT_{name(k)}", v) for k, v in (c.get("ports") or {}).items()]
    rows += [(f"HENV_{k}", v) for k, v in (c.get("env") or {}).items()]
    rows += [("BUDGET_CPU", s.value("budget.cpu")[0]), ("BUDGET_RAM_GB", s.value("budget.ram_gb")[0])]
    for job, w in s.jobs().items():
        rows += [(f"JOB_{name(job)}_CPU", w.get("cpu", 1)), (f"JOB_{name(job)}_RAM_GB", w.get("ram_gb", 0))]
        if w.get("exclusive"):
            rows.append((f"JOB_{name(job)}_EXCLUSIVE", 1))
    return "".join(f"{k}={quoted(v)}\n" for k, v in rows)


def replace(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def derive(s: Settings):
    if not s.config_file.is_file():
        print("no .claude/harness.config.json here: nothing to derive")
        return
    held = s.stranded()
    if held:
        die(f"{'; '.join(held)}, above the {s.value('slots')[0]} allowed: let it finish, or keep its slot with slots=<n>")
    env = s.root / "harness" / "harness.env"
    replace(env, env_text(s))
    print(f"wrote {env.as_posix()}")


def save(s: Settings, new: dict):
    bad = problems(new)
    if bad:
        die("; ".join(bad))
    s.machine = new
    if s.config_file.is_file():  # everything that can refuse does so before anything is written
        s.jobs()
        held = s.stranded()
        if held:
            die(f"{'; '.join(held)}, above the {s.value('slots')[0]} allowed: let it finish, or keep its slot with slots=<n>")
    replace(s.file, json.dumps(new, indent=2) + "\n")
    print(f"wrote {s.file.as_posix()}")
    derive(s)


def change(d: dict, key: str, value=None) -> dict:
    """A copy of d with the dotted key set, or removed when value is None."""
    out = json.loads(json.dumps(d))
    parts, at = key.split("."), out
    for p in parts[:-1]:
        at = at.setdefault(p, {})
        if not isinstance(at, dict):
            die(f"{key} is not a setting")
    if value is None:
        at.pop(parts[-1], None)
    else:
        at[parts[-1]] = value
    for p in [k for k, v in out.items() if v == {}]:
        del out[p]
    return out


def adopted(s: Settings) -> dict:
    new = {}
    for key in ("lanes", "slots", "budget.cpu", "budget.ram_gb", "worktrees", "spend.per_slice_usd",
                "spend.per_day_usd", "lane_model"):
        v = s.project(key)
        if v is not None and v != {} and (key != "slots" or v != new.get("lanes")):
            new = change(new, key, v)
    return new


def show(s: Settings):
    print(f"file\t{s.file.as_posix()}{'' if s.file.is_file() else ' (none yet)'}")
    for key in GETTABLE:
        v, source = s.value(key)
        if v is not None:
            print(f"{key}\t{v}\t{source}")
    trees, source = s.value("worktrees")
    for k in sorted(trees or {}, key=int):
        print(f"worktrees.{k}\t{trees[k]}\t{source}")
    for job, w in s.jobs().items():
        print(f"jobs.{job}\tcpu {w.get('cpu', 1)}, ram_gb {w.get('ram_gb', 0)}\t"
              f"{'machine' if job in (s.machine.get('jobs') or {}) else 'project'}")
    print(f"processors\t{os.cpu_count()}\tthis computer")


def main():
    for stream in (sys.stdout, sys.stderr):  # redirected output on Windows is not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("show", "get", "set", "unset", "adopt", "derive", "where"))
    ap.add_argument("args", nargs="*")
    ap.add_argument("--repo", default=os.environ.get("REPO", ""))
    ap.add_argument("--checkout", default="")
    a = ap.parse_args()
    top = a.checkout or subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                                       text=True).stdout.strip() or "."
    checkout = Path(top).resolve()
    repo = a.repo or str(read_json(checkout / ".claude" / "implement.config.json").get("repo", ""))
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or any(p.strip(".") == "" for p in repo.split("/")):
        die("--repo (or REPO) must be owner/name")
    if (a.command in ("get", "set", "unset")) != bool(a.args) or (a.command == "get" and len(a.args) != 1):
        die(f"wrong arguments for {a.command} (see --help)")
    s = Settings(repo, checkout)
    if a.command == "where":
        print(s.file.as_posix())
    elif a.command == "show":
        show(s)
    elif a.command == "get":
        if a.args[0] not in GETTABLE:
            die(f"get takes one of {', '.join(GETTABLE)}")
        v = s.value(a.args[0])[0]
        print("" if v is None else v)
    elif a.command in ("set", "unset"):
        new = s.machine
        for arg in a.args:
            key, eq, v = arg.partition("=")
            if (a.command == "set") != bool(eq and v.strip()):
                die(f"{a.command} cannot take {arg!r}")
            new = change(new, key, scalar(v) if eq else None)
        save(s, new)
    elif a.command == "adopt":
        if s.file.is_file():
            die(f"{s.file.as_posix()} is already there: use set")
        save(s, adopted(s))
    else:
        derive(s)


if __name__ == "__main__":
    main()
