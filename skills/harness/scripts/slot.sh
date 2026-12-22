#!/usr/bin/env bash
# slot.sh — give each lane (a worktree) its own slot: ports, database and prefixes that no
# other lane uses, so lanes on one machine never collide.
#
#   slot.sh acquire <worktree> [label]   claim a free slot for the worktree (or its existing one); prints the slot
#   slot.sh env <slot> <worktree>        write <worktree>/.env.lane for the slot (and keep it out of git)
#   slot.sh which <worktree>             print the worktree's slot, if it holds one
#   slot.sh release <slot|worktree>      free a slot
#   slot.sh list                         slots, holders, and whether each is stale
#   slot.sh worktree <slot>              print the slot's fixed worktree (exit 1 if it has none)
#   slot.sh free                         print the first free slot without taking it (exit 3 if none)
#
# A repo may keep one fixed worktree per slot ("worktrees" in machine.json, e.g. a personal
# rule never to create or delete worktrees): that worktree always takes its own slot, and no
# other worktree takes a fixed slot.
#
# Needs REPO=<owner/name> and the derived settings file written by machine.py:
#   <IMPLEMENT_HOME>/<owner>/<name>/harness/harness.env   (shape: the harness skill's reference/config.md)
# Slot 0 is the main checkout's own defaults; lanes get 1..SLOTS. A slot whose worktree no
# longer exists is stale and is reclaimed by the next acquire.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"
load_settings

slots_dir="$hroot/slots"
mkdir -p "$slots_dir"

holder() { cat "$slots_dir/$1/worktree" 2>/dev/null || true; }

# The repo's main checkout, from wherever this runs inside the repo or one of its worktrees.
main_root() {
  local common; common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  [ -n "$common" ] || die "run slot.sh inside the repo (or one of its worktrees)"
  abspath "$(dirname "$common")"
}

# A slot's fixed worktree (machine.json "worktrees"), absolute; empty when the slot has none.
fixed() {
  local var="WORKTREE_$1" p
  p="${!var:-}"; [ -n "$p" ] || return 0
  case "$p" in /*|?:*) ;; *) p="$(main_root)/$p" ;; esac
  abspath "$p"
}

is_stale() {  # a held slot whose worktree is gone
  local wt; wt="$(holder "$1")"
  [ -d "$slots_dir/$1" ] && { [ -z "$wt" ] || [ ! -d "$wt" ]; }
}

cmd_which() {
  local wt k; wt="$(abspath "${1:?usage: which <worktree>}")"
  for ((k = 1; k <= SLOTS; k++)); do
    [ "$(holder "$k")" = "$wt" ] && { echo "$k"; return 0; }
  done
  return 1
}

cmd_acquire() {
  local wt label k; wt="$(abspath "${1:?usage: acquire <worktree> [label]}")"; label="${2:-$(basename "$wt")}"
  [ -d "$wt" ] || die "no such worktree: $wt"
  if k="$(cmd_which "$wt")"; then echo "$k"; return 0; fi
  # A repo that keeps one fixed worktree per slot: that worktree takes its own slot, and no
  # other worktree takes a fixed slot.
  local mine="" f
  for ((k = 1; k <= SLOTS; k++)); do
    f="$(fixed "$k")"; [ -n "$f" ] && [ "$f" = "$wt" ] && mine="$k"
  done
  for ((k = 1; k <= SLOTS; k++)); do
    f="$(fixed "$k")"
    if [ -n "$mine" ]; then [ "$k" = "$mine" ] || continue
    elif [ -n "$f" ]; then continue; fi
    if is_stale "$k"; then
      echo "slot $k: reclaiming (its worktree $(holder "$k") is gone)" >&2
      rm -rf "${slots_dir:?}/$k"
    fi
    if mkdir "$slots_dir/$k" 2>/dev/null; then
      printf '%s\n' "$wt" > "$slots_dir/$k/worktree"
      printf '%s\n' "$label" > "$slots_dir/$k/label"
      date -u +%Y-%m-%dT%H:%M:%SZ > "$slots_dir/$k/since"
      echo "$k"; return 0
    fi
  done
  if [ -n "$mine" ]; then echo "slot $mine (this worktree's fixed slot) is held by $(holder "$mine")" >&2
  else echo "no free slot (all $SLOTS held, or kept for fixed worktrees; slot.sh list)" >&2; fi
  exit 3
}

cmd_worktree() {  # print a slot's fixed worktree; exit 1 when it has none
  local k="${1:?usage: worktree <slot>}" f
  f="$(fixed "$k")"; [ -n "$f" ] || return 1
  echo "$f"
}

cmd_free() {  # the first free slot (reclaiming a stale one), without taking it; exit 3 if none
  local k
  for ((k = 1; k <= SLOTS; k++)); do
    if [ ! -d "$slots_dir/$k" ] || is_stale "$k"; then echo "$k"; return 0; fi
  done
  exit 3
}

# Fill a template: {slot}, {port_base}, {port:<name>}.
render() {
  local s="$1" k="$2" base="$3" name off var
  s="${s//\{slot\}/$k}"; s="${s//\{port_base\}/$base}"
  while [[ "$s" =~ \{port:([A-Za-z0-9_-]+)\} ]]; do
    name="${BASH_REMATCH[1]}"; var="HPORT_$(key "$name")"
    off="${!var:-}"; [ -n "$off" ] || die "template names {port:$name}, but ports has no '$name'"
    s="${s//\{port:$name\}/$((base + off))}"
  done
  printf '%s' "$s"
}

cmd_env() {
  local k="${1:?usage: env <slot> <worktree>}" wt; wt="$(abspath "${2:?usage: env <slot> <worktree>}")"
  [[ "$k" =~ ^[0-9]+$ ]] && [ "$k" -ge 1 ] && [ "$k" -le "$SLOTS" ] || die "slot must be 1..$SLOTS"
  [ "$(holder "$k")" = "$wt" ] || die "slot $k is not held by $wt (slot.sh acquire first)"
  local base=$((PORT_BASE + k * PORT_BLOCK)) f="$wt/.env.lane" v name val
  {
    echo "# Written by slot.sh for slot $k of $REPO. Source it before running the app or tests:"
    echo "#   set -a; . ./.env.lane; set +a"
    echo "LANE_SLOT=$k"
    echo "LANE_PORT_BASE=$base"
    for v in $(compgen -A variable HPORT_ | sort); do
      echo "${v#HPORT_}_PORT=$((base + ${!v}))"
    done
    for v in $(compgen -A variable HENV_ | sort); do
      name="${v#HENV_}"; val="$(render "${!v}" "$k" "$base")"
      printf '%s=%q\n' "$name" "$val"
    done
  } > "$f"
  local ex; ex="$(git -C "$wt" rev-parse --git-path info/exclude 2>/dev/null || true)"
  if [ -n "$ex" ]; then
    case "$ex" in /*|?:*) ;; *) ex="$wt/$ex" ;; esac
    mkdir -p "$(dirname "$ex")"
    grep -qxF '.env.lane' "$ex" 2>/dev/null || echo '.env.lane' >> "$ex"
  fi
  out "$f"
}

cmd_release() {
  local a="${1:?usage: release <slot|worktree>}" k
  if [[ "$a" =~ ^[0-9]+$ ]]; then k="$a"; else k="$(cmd_which "$a")" || { echo "not holding a slot: $a"; return 0; }; fi
  rm -rf "${slots_dir:?}/$k"
  echo "released slot $k"
}

cmd_list() {
  local k state
  printf 'slot\tstate\tsince\tlabel\tworktree\n'
  for ((k = 1; k <= SLOTS; k++)); do
    if [ -d "$slots_dir/$k" ]; then
      if is_stale "$k"; then state=stale; else state=held; fi
      printf '%s\t%s\t%s\t%s\t%s\n' "$k" "$state" "$(cat "$slots_dir/$k/since" 2>/dev/null)" \
        "$(cat "$slots_dir/$k/label" 2>/dev/null)" "$(holder "$k")"
    else
      printf '%s\tfree\t\t%s\t%s\n' "$k" "$([ -n "$(fixed "$k")" ] && echo fixed)" "$(fixed "$k")"
    fi
  done
}

sub="${1:-}"; shift || true
case "$sub" in
  acquire) cmd_acquire "$@" ;;
  env)     cmd_env "$@" ;;
  which)   cmd_which "$@" ;;
  release) cmd_release "$@" ;;
  list)    cmd_list ;;
  worktree) cmd_worktree "$@" ;;
  free)    cmd_free ;;
  *) echo "usage: REPO=<owner/name> slot.sh {acquire <worktree> [label]|env <slot> <worktree>|which <worktree>|release <slot|worktree>|list|worktree <slot>|free}" >&2; exit 1 ;;
esac
