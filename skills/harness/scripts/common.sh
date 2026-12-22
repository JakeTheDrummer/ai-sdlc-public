#!/usr/bin/env bash
# common.sh — shared by slot.sh and budget.sh: paths and the derived settings file.
# Sourced, not run.

die() { echo "harness: $*" >&2; exit 1; }

[ -n "${REPO:-}" ] || die "REPO (owner/name) is required"
case "$REPO" in */*) ;; *) die "REPO must be owner/name" ;; esac

hhome="${IMPLEMENT_HOME:-${CLAUDE_CONFIG_DIR:-$HOME/.claude}/implement}"
hroot="$hhome/${REPO%%/*}/${REPO#*/}/harness"
settings="$hroot/harness.env"
machine="$hhome/${REPO%%/*}/${REPO#*/}/machine.json"

# Paths in a form the Read/Write tools accept on every platform.
out() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }

# An absolute path without symlinks resolved, written the same way every time.
abspath() {
  local p="$1"
  if command -v cygpath >/dev/null 2>&1; then cygpath -m "$(cd "$p" 2>/dev/null && pwd || echo "$p")"
  else (cd "$p" 2>/dev/null && pwd) || echo "$p"; fi
}

# A config name as a shell variable suffix: e2e-web -> E2E_WEB.
key() { printf "%s" "${1//[^A-Za-z0-9]/_}" | tr "[:lower:]" "[:upper:]"; }

load_settings() {
  [ -f "$settings" ] || die "no settings at $settings: run /harness setup in this repo"
  # shellcheck disable=SC1090
  . "$settings"
  : "${SLOTS:?harness.env has no SLOTS}" "${PORT_BASE:?harness.env has no PORT_BASE}" "${PORT_BLOCK:?harness.env has no PORT_BLOCK}"
  # Stale when the repo's config changed since setup derived the settings.
  if [ -n "${CONFIG_SHA:-}" ] && [ -z "${HARNESS_SKIP_STALE_CHECK:-}" ]; then
    local top cfg now
    top="$(git rev-parse --show-toplevel 2>/dev/null || true)"
    cfg="$top/.claude/harness.config.json"
    if [ -n "$top" ] && [ -f "$cfg" ]; then
      now="$(git hash-object "$cfg")"
      [ "$now" = "$CONFIG_SHA" ] || die "harness.config.json changed since setup: run /harness setup again"
    fi
    # And when this machine's own settings did (machine.json; "none" is no file).
    now=none
    [ -f "$machine" ] && now="$(git hash-object --no-filters "$machine")"
    [ "$now" = "${MACHINE_SHA:-none}" ] || die "machine.json changed since setup: run python $(out "$here")/machine.py derive in this repo"
  fi
}
