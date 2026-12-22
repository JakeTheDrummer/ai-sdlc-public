#!/usr/bin/env bash
# budget.sh — run heavy jobs (test suites, builds, end-to-end runs) under one machine-wide
# budget of CPU and memory, so several lanes run their checks at once without starving the
# machine. Jobs start first come, first served, when their weight fits in what is free.
#
#   budget.sh <job> -- <command> [args...]   wait for room, run, free the room; exits with the command's code
#   budget.sh status                          what is running and waiting
#
# <job> is a name from harness.config.json's "jobs" (its weights: cpu, ram_gb, exclusive).
# The budget itself is this machine's (machine.json).
# An exclusive job runs alone. A job larger than the whole budget runs when nothing else
# does. A command already running under a budget (HARNESS_BUDGET_HELD is set) runs at once,
# so a script that budgets its own steps can itself be budgeted. Places held by processes
# that have died are cleared. Long jobs: run them in the background, they may wait.
#
# Needs REPO=<owner/name> and the settings from `/harness setup` (see slot.sh).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"
load_settings

bdir="$hroot/budget"
mkdir -p "$bdir/queue" "$bdir/running"
mutex="$bdir/mutex"

lock() {  # short critical section; a lock older than a minute belongs to a dead process
  local n=0
  until mkdir "$mutex" 2>/dev/null; do
    if [ -n "$(find "$mutex" -maxdepth 0 -mmin +1 2>/dev/null)" ]; then rmdir "$mutex" 2>/dev/null || true; fi
    sleep 0.2; n=$((n + 1))
    [ "$n" -lt 600 ] || die "could not take the budget lock ($mutex)"
  done
}
unlock() { rmdir "$mutex" 2>/dev/null || true; }

alive() { kill -0 "$1" 2>/dev/null; }

clean() {  # drop entries whose process is gone (call under the lock)
  local f
  for f in "$bdir"/queue/* "$bdir"/running/*; do
    [ -e "$f" ] || continue
    alive "${f##*-}" || rm -f "$f"
  done
}

cmd_status() {
  local f
  echo "budget: cpu ${BUDGET_CPU:-?}, ram ${BUDGET_RAM_GB:-?} GB"
  echo "running:"
  for f in "$bdir"/running/*; do [ -e "$f" ] && alive "${f##*-}" && echo "  $(cat "$f")"; done
  echo "waiting:"
  for f in "$bdir"/queue/*; do [ -e "$f" ] && alive "${f##*-}" && echo "  $(cat "$f")"; done
  return 0
}

[ "${1:-}" = status ] && { cmd_status; exit 0; }

job="${1:-}"; shift || true
[ "${1:-}" = "--" ] && shift
[ -n "$job" ] && [ "$#" -gt 0 ] || { echo "usage: REPO=<owner/name> budget.sh <job> -- <command> [args...] | status" >&2; exit 2; }

# Nested under a job that already holds room: run now.
[ -n "${HARNESS_BUDGET_HELD:-}" ] && exec "$@"

jk="$(key "$job")"
cpu_var="JOB_${jk}_CPU" ram_var="JOB_${jk}_RAM_GB" ex_var="JOB_${jk}_EXCLUSIVE"
[ -n "${!cpu_var:-}" ] || die "unknown job '$job': add it to jobs in harness.config.json and run /harness setup"
cpu="${!cpu_var}" ram="${!ram_var:-0}" exclusive="${!ex_var:-0}"
cap_cpu="${BUDGET_CPU:-0}" cap_ram="${BUDGET_RAM_GB:-0}"

me="$$"
ticket="$bdir/queue/$(date +%s%N)-$me"
slot_file="$bdir/running/$job-$me"
printf '%s cpu=%s ram=%s%s, waiting since %s\n' "$job" "$cpu" "$ram" "$([ "$exclusive" = 1 ] && echo ' exclusive')" "$(date '+%F %T')" > "$ticket"
trap 'rm -f "$ticket" "$slot_file"' EXIT
trap 'exit 130' INT TERM

fits() {  # under the lock: whether this job may start now
  local used_cpu=0 used_ram=0 n=0 f line c r
  for f in "$bdir"/running/*; do
    [ -e "$f" ] || continue
    line="$(cat "$f")"; n=$((n + 1))
    case "$line" in *" exclusive"*) return 1 ;; esac
    c="$(sed -n 's/.* cpu=\([0-9]*\).*/\1/p' <<<"$line")"; r="$(sed -n 's/.* ram=\([0-9]*\).*/\1/p' <<<"$line")"
    used_cpu=$((used_cpu + ${c:-0})); used_ram=$((used_ram + ${r:-0}))
  done
  [ "$n" -eq 0 ] && return 0                           # alone: always (even if larger than the budget)
  [ "$exclusive" = 1 ] && return 1
  [ $((used_cpu + cpu)) -le "$cap_cpu" ] && [ $((used_ram + ram)) -le "$cap_ram" ]
}

waited=0
while :; do
  lock
  clean
  first=""
  for f in "$bdir"/queue/*; do [ -e "$f" ] && { first="$f"; break; }; done
  if [ "$first" = "$ticket" ] && fits; then
    printf '%s cpu=%s ram=%s%s, since %s\n' "$job" "$cpu" "$ram" "$([ "$exclusive" = 1 ] && echo ' exclusive')" "$(date '+%F %T')" > "$slot_file"
    rm -f "$ticket"
    unlock
    break
  fi
  unlock
  if [ $((waited % 60)) -eq 0 ]; then
    echo "budget: '$job' waiting; running: $(cat "$bdir"/running/* 2>/dev/null | cut -d, -f1 | tr '\n' ';' || true)" >&2
  fi
  sleep 2; waited=$((waited + 2))
done

set +e
HARNESS_BUDGET_HELD=1 "$@"
code=$?
set -e
rm -f "$slot_file"
exit "$code"
