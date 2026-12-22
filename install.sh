#!/usr/bin/env bash
# install.sh — install the ai-sdlc skills and agents into your Claude Code config.
#
#   ./install.sh                 copy every skill and agent (re-run after a pull to update)
#   ./install.sh --link          link the skills to this checkout instead (edits apply live);
#                                agents are always copied, so re-run after changing one
#   ./install.sh --uninstall     remove everything this script installed
#   ./install.sh --dry-run ...   print what would happen
#   ./install.sh implement       only the named skill(s) (agents are always installed)
#
# Target: ${CLAUDE_CONFIG_DIR:-$HOME/.claude}/{skills,agents}. A skill or agent of the same
# name that this script did not install is moved to <target>/backups/ai-sdlc/ first.
set -euo pipefail

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dest="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
manifest="$dest/.ai-sdlc-manifest"
stamp="$(date +%Y%m%d-%H%M%S)"
mode=copy dry=0 only=()

for a in "$@"; do
  case "$a" in
    --link) mode=link ;;
    --uninstall) mode=uninstall ;;
    --dry-run) dry=1 ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    -*) echo "unknown option: $a" >&2; exit 1 ;;
    *) only+=("$a") ;;
  esac
done

run() { if [ "$dry" = 1 ]; then echo "would: $*"; else "$@"; fi; }
is_windows() { case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) return 0 ;; *) return 1 ;; esac; }
wcmd() { MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*' cmd /c "$@"; }  # cmd.exe without path mangling
managed() { [ -f "$manifest" ] && grep -qxF "$1" "$manifest"; }

remove() {  # remove a path, including a Windows junction, without following it
  local p="$1"
  if [ -L "$p" ]; then run rm -f "$p"
  elif is_windows && [ -d "$p" ] && wcmd fsutil reparsepoint query "$(cygpath -w "$p")" >/dev/null 2>&1; then
    run wcmd rmdir "$(cygpath -w "$p")"
  elif [ -e "$p" ]; then run rm -rf "$p"; fi
}

backup_if_foreign() {
  local p="$1"
  if [ -e "$p" ] || [ -L "$p" ]; then
    if ! managed "$p"; then
      local b="$dest/backups/ai-sdlc/$(basename "$p")-$stamp"
      echo "  backing up existing $(basename "$p") -> $b"
      run mkdir -p "$dest/backups/ai-sdlc"
      run mv "$p" "$b"
    else
      remove "$p"
    fi
  fi
}

record() { [ "$dry" = 1 ] || { grep -qxF "$1" "$manifest" 2>/dev/null || echo "$1" >> "$manifest"; }; }

if [ "$mode" = uninstall ]; then
  [ -f "$manifest" ] || { echo "nothing installed by ai-sdlc"; exit 0; }
  while IFS= read -r p; do [ -n "$p" ] && { echo "removing $p"; remove "$p"; }; done < "$manifest"
  run rm -f "$manifest"
  echo "done. Backups (if any) are in $dest/backups/ai-sdlc/"
  exit 0
fi

command -v gh >/dev/null 2>&1 || echo "warning: 'gh' is not on PATH; the skills need the GitHub CLI" >&2

run mkdir -p "$dest/skills" "$dest/agents"

for dir in "$src"/skills/*/; do
  name="$(basename "$dir")"
  if [ "${#only[@]}" -gt 0 ] && [[ ! " ${only[*]} " =~ " $name " ]]; then continue; fi
  target="$dest/skills/$name"
  echo "skill $name ($mode)"
  backup_if_foreign "$target"
  if [ "$mode" = link ]; then
    if is_windows; then run wcmd mklink /J "$(cygpath -w "$target")" "$(cygpath -w "${dir%/}")" >/dev/null
    else run ln -s "${dir%/}" "$target"; fi
  else
    run cp -R "${dir%/}" "$target"
    [ "$dry" = 1 ] || git -C "$src" rev-parse --short HEAD > "$target/.ai-sdlc-version" 2>/dev/null || true
  fi
  record "$target"
done

for f in "$src"/agents/*.md; do
  [ -e "$f" ] || continue
  target="$dest/agents/$(basename "$f")"
  echo "agent $(basename "$f" .md)"
  backup_if_foreign "$target"
  run cp "$f" "$target"
  record "$target"
done

echo "installed into $dest. Restart Claude Code (or start a new session) to pick up agents."
