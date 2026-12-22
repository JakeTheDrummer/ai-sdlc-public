#!/usr/bin/env python3
"""lane_settings.py: a slimmer base context for /deliver's lane sessions.

Writes (merges into) <worktree>/.claude/settings.local.json before the lane's session starts,
so that session loads only what a lane uses. Claude Code reads a folder's own
settings.local.json, so the director's session and every other folder are untouched.

  lane_settings.py <worktree> [--repo <checkout>] [--keep-plugin ID]... [--keep-skill NAME]...
                   [--connectors auto|on|off] [--deny-mcp SERVER]... [--dry-run]

Turned off (reference/dispatch.md, "A slimmer lane session"):
  - every enabled plugin (settings.json enabledPlugins, and the claude.ai plugins synced to
    ~/.claude/plugins/synced as <name>@synced), except --keep-plugin ones and ai-sdlc itself;
  - every personal skill in ~/.claude/skills, except ai-sdlc's own and --keep-skill ones
    (skillOverrides "off");
  - claude.ai connectors (disableClaudeAiConnectors), unless --connectors on, or auto and the
    repo's .claude/screenshots.config.json compares with Figma designs (then the figma plugin
    is kept too);
  - the tools of app-provided MCP servers a lane never uses (permissions.deny mcp__<server>);
    claude-artifacts stays when the designs are a claude.ai artifact (a Claude Design canvas).
Never touched: Claude Code's built-in tools and skills, the app's session tools, browser tools,
the repo's own .mcp.json servers, and everything already in the file (it only adds).
"""
from __future__ import annotations

import argparse, json, os, subprocess, sys
from pathlib import Path

CONFIG = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
# ai-sdlc's skills: a lane runs implement, and implement uses harness, screenshots and standards.
# ui-design is left out on purpose: it needs the owner in the session, and a lane never draws.
AI_SDLC_SKILLS = {"deliver", "devlog", "harness", "implement", "pm", "product-design", "screenshots", "standards"}
AI_SDLC_PLUGIN = "ai-sdlc"
DEFAULT_DENY = ["claude-artifacts", "scheduled-tasks", "mcp-registry"]


def read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def enabled_plugins(config: Path) -> list[str]:
    ids = [k for k, v in (read_json(config / "settings.json").get("enabledPlugins") or {}).items() if v]
    synced = config / "plugins" / "synced"
    for d in sorted(synced.glob("*/*")) if synced.exists() else []:
        if not d.is_dir():
            continue
        name = read_json(d / ".claude-plugin" / "plugin.json").get("name") or d.name.split("~")[0]
        ids.append(f"{name}@synced")
    return sorted(set(ids))


def personal_skills(config: Path) -> list[str]:
    root = config / "skills"
    return sorted(d.name for d in root.iterdir() if (d / "SKILL.md").exists()) if root.exists() else []


def design_sources(repo: Path | None) -> set[str]:
    """Where the repo's screenshot comparisons get their designs: figma, claude.ai artifacts.
    Reads screenshots.config.json's `designs`, and the file it names when it is one."""
    if not repo:
        return set()
    designs = read_json(repo / ".claude" / "screenshots.config.json").get("designs")
    text = json.dumps(designs or "")
    if isinstance(designs, str) and not designs.startswith(("http://", "https://")):
        f = repo / designs
        if f.is_file() and f.stat().st_size < 512_000:
            text += f.read_text(encoding="utf-8", errors="replace")
    text = text.lower()
    return {k for k, needle in (("figma", "figma.com"), ("artifact", "claude.ai/artifact")) if needle in text}


def plan(config: Path, repo: Path | None, keep_plugins: list[str], keep_skills: list[str],
         connectors: str, deny: list[str]) -> dict:
    sources = design_sources(repo)
    figma = "figma" in sources
    if "artifact" in sources:  # a Claude Design canvas is read through the artifacts tools
        deny = [d for d in deny if d != "claude-artifacts"]
    keep_names = {k.split("@")[0] for k in keep_plugins} | {AI_SDLC_PLUGIN} | ({"figma"} if figma else set())
    plugins = {p: False for p in enabled_plugins(config)
               if p not in keep_plugins and p.split("@")[0] not in keep_names}
    skills = {s: "off" for s in personal_skills(config)
              if s not in AI_SDLC_SKILLS and s not in keep_skills}
    on = connectors == "on" or (connectors == "auto" and figma)
    out = {"enabledPlugins": plugins, "skillOverrides": skills,
           "permissions": {"deny": [f"mcp__{s}" for s in deny]}}
    if not on:
        out["disableClaudeAiConnectors"] = True
    return out


def merge(existing: dict, add: dict) -> dict:
    """Only adds: an entry the file already has wins, deny rules are unioned."""
    out = dict(existing)
    for key in ("enabledPlugins", "skillOverrides"):
        cur = dict(add.get(key) or {})
        cur.update(existing.get(key) or {})
        if cur:
            out[key] = cur
    perms = dict(existing.get("permissions") or {})
    deny = list(perms.get("deny") or [])
    deny += [d for d in (add.get("permissions") or {}).get("deny", []) if d not in deny]
    if deny:
        perms["deny"] = deny
        out["permissions"] = perms
    if add.get("disableClaudeAiConnectors") and "disableClaudeAiConnectors" not in existing:
        out["disableClaudeAiConnectors"] = True
    return out


def keep_out_of_git(worktree: Path):
    rel = ".claude/settings.local.json"
    if subprocess.run(["git", "-C", str(worktree), "check-ignore", "-q", rel]).returncode == 0:
        return
    ex = subprocess.run(["git", "-C", str(worktree), "rev-parse", "--git-path", "info/exclude"],
                        capture_output=True, text=True).stdout.strip()
    if not ex:
        return
    p = Path(ex) if os.path.isabs(ex) else worktree / ex
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    if rel not in lines:
        with open(p, "a", encoding="utf-8") as f:
            f.write(("\n" if lines and lines[-1] else "") + rel + "\n")


def main():
    for stream in (sys.stdout, sys.stderr):  # redirected output on Windows is not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("worktree")
    ap.add_argument("--repo", default="", help="the repo checkout (for .claude/screenshots.config.json); default: the worktree")
    ap.add_argument("--keep-plugin", action="append", default=[])
    ap.add_argument("--keep-skill", action="append", default=[])
    ap.add_argument("--connectors", choices=("auto", "on", "off"), default="auto")
    ap.add_argument("--deny-mcp", action="append", default=None,
                    help=f"app-provided MCP servers whose tools lanes never use (default: {', '.join(DEFAULT_DENY)})")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    wt = Path(a.worktree)
    if not wt.is_dir():
        sys.exit(f"no such worktree: {wt}")
    repo = Path(a.repo) if a.repo else wt
    add = plan(CONFIG, repo, a.keep_plugin, a.keep_skill, a.connectors,
               DEFAULT_DENY if a.deny_mcp is None else [d for d in a.deny_mcp if d])
    target = wt / ".claude" / "settings.local.json"
    merged = merge(read_json(target), add)
    if a.dry_run:
        print(json.dumps(merged, indent=2))
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    keep_out_of_git(wt)
    print(f"lane settings: {len(add['enabledPlugins'])} plugins and {len(add['skillOverrides'])} skills off, "
          f"claude.ai connectors {'off' if add.get('disableClaudeAiConnectors') else 'on'}, "
          f"{len(add['permissions']['deny'])} MCP servers' tools denied -> {target.as_posix()}")


if __name__ == "__main__":
    main()
