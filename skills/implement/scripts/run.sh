#!/usr/bin/env bash
# run.sh — the shared context for /implement runs.
#
# Every agent in a run (orchestrator, planner, implementer) works from the same files
# instead of re-deriving them, and the files outlive the session, so a later
# `/implement build` or a fresh sub-agent picks up where the last one stopped.
#
#   <root>/                      one per repo:  <IMPLEMENT_HOME>/<owner>/<name>/
#     repo-context.md            durable repo digest (commands, layout, conventions, known failures)
#     board.tsv                  cached board field/option ids (written by gh-project.sh)
#     goals/                     the owner's goals and their history (the deliver skill's goals.py);
#                                events carry the goal's label and its permanent goal_uid from ids.tsv
#     <n>/                       one per issue
#       run.md                   the run ledger: issue, tier, branch, decisions, stage, log
#       brief.md                 the approved build brief (plan of record)
#       report.md                the implementer's latest report
#       run.json                 the run's fields for machines (Bridge); run-<slice>.json per slice
#                                (schema: skills/implement/schema/run.schema.json)
#
# Usage (REPO=<owner/name> is required, from implement.config.json):
#   run.sh root                  print the repo's run root (created if missing)
#   run.sh issue <n> [--load]    print the issue's run dir (created, run.md seeded if missing);
#                                --load also fills run.md's Issue section from GitHub, once
#                                (title, url and the body verbatim; nothing when it is filled)
#   run.sh context-status        print fresh | stale | missing for repo-context.md
#   run.sh mark <n> <slice> <stage>   record when a stage started (<n>/usage-marks.tsv)
#   run.sh usage collect|backfill|report|rollup|director|context ...   token usage and metrics per
#                                slice, and the /deliver director's own usage (usage.py; needs Python 3)
#   run.sh director-session [goal]   register this session as the /deliver director (its calls then
#                                never count towards a slice; usage.py director collects them)
#   run.sh emit <n> <slice> <role> <type> [key=value ...]   append one event to <root>/events.jsonl
#   run.sh decision <n> <slice> <id> <class> <agent|owner> <taken|asked|answered|reversed> [note]
#                                append to <root>/decisions.csv (and emit a "decision" event)
#                                `owner asked` from a lane or the director needs <n>/questions/<id>.json,
#                                valid under questions.py check (reference/questions.md)
#   run.sh park <n> <slice> <decision-id>    mark the run parked on an owner decision
#   run.sh unpark <n> <slice>                clear it (the answer is recorded with `decision`)
#   run.sh scan <n> <slice> <check> <logfile> [--warn RE] [--error RE]
#                                count warning and runtime-error lines in a check's saved output
#                                and emit them (a "checks" event); RE adds to the default patterns
#   run.sh baseline <check> <logfile> [--warn RE]   record the default branch's warning count for a check
#   Bundled steps (one call for a fixed sequence; the same commands and records as the separate steps):
#   run.sh begin <n> <slice> <stage> [--budget <usd>] [--goal <label>] [--slot <k>]
#                                run.json + State Stage + mark + stage event (+ usage collect and budget check)
#   run.sh checks <n> <slice> <list> [--only a,b] [--warn RE] [--error RE]
#                                the full check set: run, keep and scan each log, one checks event, a Log line
#   run.sh pr-opened <n> <slice> <pr> [--draft]   stage and pr events, pr mark, State, Log, usage collect
#   run.sh merged <n> <slice> <pr> <auto|owner>   merge and stage events, State, Log, usage collect
#   run.sh lane-end <n> <slice> <parked|failed>   run.json outcome, a Log line (a DONE lane runs `merged`)
#   run.sh set <n> <slice> <field> <value>   change one run.json field Bridge shows (null clears it)
#   run.sh manifest --all        write run.json (backfilled from run.md) for every run that has none
#   run.sh stage <dir> <name>    copy files to upload (dashboard data, a development log) to a place the
#                                session may send from: $AI_SDLC_STAGING/<name>, else
#                                <repo>/.claude/ai-sdlc-staging/<name> (kept out of git); prints the path
#   run.sh stage --clean <name>  remove that staged copy
#   run.sh ticket-page <n> [--link <url> <slug> [<version>]]   the ticket page (reference/ticket-page.md):
#                                re-make and stage it, printing the file to publish, its title and
#                                its slug (new) and version; --link records the publish and unstages it.
#                                begin, checks, pr-opened, merged, park, unpark and lane-end re-make it
#                                themselves when implement.config.json has "ticket_page": "on"
#   run.sh plan-page <n> [--link <url> <slug> [<version>]]   before every plan approval ask: check
#                                brief.md is a whole plan, then as ticket-page (whatever ticket_page
#                                says); --link also prints "plan page: <url>" for the ask
#   run.sh plan-check <n>        "plan page: <url>" when the published page shows the current brief.md,
#                                else what is missing (exit 1); never ask for approval without it
#
# Event types and who emits them: reference/metrics.md.
#
# IMPLEMENT_HOME defaults to ${CLAUDE_CONFIG_DIR:-$HOME/.claude}/implement.
# Nothing here is written to the repo itself, so no .gitignore change is needed.
set -euo pipefail

[ -n "${REPO:-}" ] || { echo "error: REPO (owner/name) is required" >&2; exit 1; }
# owner/name only: a path (G:/repos/x, /c/repos/x) would make a run root nobody reads.
[[ "$REPO" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || {
  echo "error: REPO must be owner/name (from implement.config.json's repo), not '$REPO'" >&2; exit 1; }

home="${IMPLEMENT_HOME:-${CLAUDE_CONFIG_DIR:-$HOME/.claude}/implement}"
root="$home/${REPO%%/*}/${REPO#*/}"

# Print paths in a form the Read/Write tools accept on every platform.
out() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }

cmd_root() { mkdir -p "$root"; out "$root"; }

cmd_issue() {
  local n="${1:-}" load=0; n="${n#\#}"
  [ "${2:-}" = "--load" ] && load=1
  [ -n "$n" ] || { echo "usage: issue <n> [--load]" >&2; exit 1; }
  local dir="$root/$n"
  mkdir -p "$dir"
  if [ ! -f "$dir/run.md" ]; then
    cat > "$dir/run.md" <<EOF
# Run — $REPO #$n

<!-- The run ledger. Every agent in this run reads it first. Keep each section short;
     the orchestrator owns it, agents append only to "Log". -->

## State
- Stage: plan    <!-- prepare | plan | build | pr | done -->
- Tier:
- Branch:
- Board item:
- Planner agent:
- Implementer agent:
- Brief: brief.md (status: none)
- Goal:
- Lane:
- Parked on:

## Issue
<!-- title, url, and the body verbatim: fetched once, never re-fetched by agents -->

## Product decisions (answered by the user)
<!-- decision -> answer (confirmed | deferred to default), date -->

## Notes for agents
<!-- anything a fresh agent must know that is not in the brief or repo-context.md -->

## Log
<!-- one line per event: date, stage, what happened (verdicts, verification, blocks) -->
EOF
  fi
  [ "$load" = 0 ] || issue_load "$n"
  out "$dir"
}

# Fill run.md's Issue section from GitHub when it holds nothing yet: "- Title:", "- URL:", then
# the body verbatim (plan.md step 1). Never fatal: a failed fetch leaves it for the plan to fill.
issue_load() {
  local n="$1" f="$root/$1/run.md" body tmp
  awk '/^## Issue/ { on = 1; next } on && /^## Product decisions/ { exit } on && NF && !/^<!--/ { found = 1; exit } END { exit !found }' "$f" && return 0
  body="$(mktemp)"; tmp="$(mktemp)"
  if ! "${GH:-gh}" issue view "$n" --repo "$REPO" --json title,url,body \
      --jq '"- Title: " + .title + "\n- URL: " + .url + "\n\n" + .body' > "$body" 2>/dev/null || [ ! -s "$body" ]; then
    echo "note: issue #$n not loaded into run.md; the plan fills it" >&2; rm -f "$body" "$tmp"; return 0
  fi
  tr -d '\r' < "$body" > "$tmp" && mv "$tmp" "$body"
  awk -v b="$body" '
    function put() { while ((getline l < b) > 0) print l; print ""; done = 1 }
    /^## Issue/ { print; on = 1; next }
    on && !done && /^<!--/ { print; put(); on = 0; next }
    on && !done { put(); on = 0 }
    { print }' "$f" > "$tmp" && mv "$tmp" "$f"
  rm -f "$body"
}

cmd_context_status() {
  local f="$root/repo-context.md"
  [ -s "$f" ] || { echo missing; return; }
  local basis sources current
  basis="$(sed -n 's/^<!-- basis: \([0-9a-f]*\) -->$/\1/p' "$f" | head -n1)"
  sources="$(sed -n 's/^<!-- sources: \(.*\) -->$/\1/p' "$f" | head -n1)"
  [ -n "$basis" ] && [ -n "$sources" ] || { echo stale; return; }
  # shellcheck disable=SC2086
  current="$(git log -1 --format=%H -- $sources 2>/dev/null || true)"
  if [ "$current" = "$basis" ]; then echo fresh; else echo stale; fi
}

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# The skill's version (SKILL.md) and the ai-sdlc commit it was installed from.
skill_version() {
  local v sha
  v="$(sed -n 's/^version:[[:space:]]*//p' "$skill_dir/SKILL.md" | head -n1)"
  if [ -f "$skill_dir/.ai-sdlc-version" ]; then sha="$(cat "$skill_dir/.ai-sdlc-version")"
  else sha="$(git -C "$skill_dir" rev-parse --short HEAD 2>/dev/null || echo unknown)"; fi
  printf '%s\t%s' "${v:-unknown}" "${sha:-unknown}"
}

# Append a usage mark: when a slice's stage started, in which session, on which branch.
cmd_mark() {
  local n="${1:-}" slice="${2:-}" stage="${3:-}"; n="${n#\#}"
  [ -n "$n" ] && [ -n "$stage" ] || { echo "usage: mark <n> <slice> <plan|build|pr|merged>" >&2; exit 1; }
  [ -n "$slice" ] && [ "$slice" != "-" ] || slice="$n"
  local dir="$root/$n"; mkdir -p "$dir"
  local f="$dir/usage-marks.tsv"
  [ -f "$f" ] || printf '# ts\tsession\tslice\tstage\tbranch\tskill_version\tskill_sha\n' > "$f"
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${CLAUDE_CODE_SESSION_ID:-unknown}" \
    "$slice" "$stage" "$(git branch --show-current 2>/dev/null)" "$(skill_version)" >> "$f"
  echo "marked #$n $slice $stage"
  # A slice planned in a session that already ran another one carries that context.
  if [ "$stage" = plan ] && [ -n "${CLAUDE_CODE_SESSION_ID:-}" ]; then
    local other
    other="$(awk -F'	' -v s="$CLAUDE_CODE_SESSION_ID" -v me="$n/$slice"       '$2 == s { split(FILENAME, p, "/"); k = p[length(p)-1] "/" $3; if (k != me) print "#" k }'       "$root"/*/usage-marks.tsv 2>/dev/null | sort -u | tr '
' ' ')"
    [ -z "$other" ] || echo "note: this session already ran ${other}- a fresh session would re-read far less context (run.md resumes the run)"
  fi
}

# Collect token usage (needs Python 3.9+; skipped with a note when it is missing, never fatal).
find_python() {
  local c
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then echo "$c"; return 0; fi
  done
  return 1
}

cmd_usage() {
  local py
  py="$(find_python)" || { echo "usage: skipped (Python 3.9+ not found)"; return 0; }
  "$py" "$skill_dir/scripts/usage.py" "$@" || echo "usage: collection failed (the run is unaffected)"
}

# Register this session as the /deliver director (<root>/deliver/director-sessions.tsv), so slice
# collection leaves its calls out; they are collected as kind=director rows (usage.py director).
cmd_director_session() {
  local goal="${1:-}" s="${CLAUDE_CODE_SESSION_ID:-}"
  [ -n "$s" ] || { echo "director-session: no CLAUDE_CODE_SESSION_ID (not in a Claude Code session); nothing registered"; return 0; }
  local f="$root/deliver/director-sessions.tsv"
  goal="${goal%% *}"
  mkdir -p "$root/deliver"
  [ -f "$f" ] || printf '# ts\tsession\tgoal\tgoal_uid\n' > "$f"
  local seen
  seen="$(awk -F'\t' -v s="$s" '$2 == s { g = $3; f = 1 } END { if (f) printf "y:%s", g }' "$f")"
  if [ -n "$seen" ] && { [ -z "$goal" ] || [ "${seen#y:}" = "$goal" ]; }; then
    echo "director session ${s:0:8} already registered"; return 0
  fi
  printf '%s\t%s\t%s\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$s" "$goal" "$(goal_uid_of "$goal")" >> "$f"
  echo "director session ${s:0:8} registered${goal:+ (goal $goal)}"
}

# ---------- events, decisions, parking (metrics: reference/metrics.md) ----------

now_utc() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# JSON string escape: backslash, quote and control characters.
json_str() {
  local s="$1"
  s="${s//\\/\\\\}"; s="${s//\"/\\\"}"
  s="${s//$'\n'/\\n}"; s="${s//$'\r'/\\r}"; s="${s//$'\t'/\\t}"
  if [[ $s == *[[:cntrl:]]* ]]; then  # the rest of 0x01-0x1f as \u00XX
    local o="" c i code
    for ((i = 0; i < ${#s}; i++)); do
      c="${s:i:1}"; printf -v code '%d' "'$c"
      if [ "$code" -lt 32 ]; then printf -v c '\\u%04x' "$code"; fi
      o+="$c"
    done
    s="$o"
  fi
  printf '"%s"' "$s"
}

# A value as JSON: integers, decimals, true/false/null stay bare; everything else is a string.
json_val() {
  if [[ "$1" =~ ^-?(0|[1-9][0-9]*)(\.[0-9]+)?$ || "$1" == true || "$1" == false || "$1" == null ]]; then
    printf '%s' "$1"
  else json_str "$1"; fi
}

# A field of run.md's State section ("- Goal: G1" -> G1).
state_field() {
  local f="$root/$1/run.md"
  [ -f "$f" ] || return 0
  sed -n "s/^- $2:[[:space:]]*//p" "$f" | head -n1 | sed 's/[[:space:]]*<!--.*//; s/[[:space:]]*$//'
}

# The lane's slot number from run.md's Lane: line ("1", "slot 2 (worktree ...)" -> 2); "" if none.
lane_slot() { [[ "${1:-}" =~ ([0-9]+) ]] && printf '%s' "${BASH_REMATCH[1]}" || true; }

slice_of() { local n="$1" s="${2:-}"; if [ -z "$s" ] || [ "$s" = "-" ]; then echo "$n"; else echo "$s"; fi; }

# A goal's permanent uid from its label (G2), from the deliver skill's <root>/goals/ids.tsv.
goal_uid_of() {
  local f="$root/goals/ids.tsv"
  [ -n "${1:-}" ] && [ -f "$f" ] || return 0
  awk -F'\t' -v g="$1" '!/^#/ && ($2 == g || $1 == g) { print $1; exit }' "$f" | tr -d '\r'
}

cmd_emit() {
  local n="${1:-}" slice="${2:-}" role="${3:-}" type="${4:-}"; n="${n#\#}"
  [ -n "$n" ] && [ -n "$role" ] && [ -n "$type" ] || {
    echo "usage: emit <n> <slice> <role> <type> [key=value ...]" >&2; exit 1; }
  shift 4
  slice="$(slice_of "$n" "$slice")"
  mkdir -p "$root"
  local line goal goal_uid lane kv k v
  goal="$(state_field "$n" Goal)"; goal="${goal%% *}"; lane="$(lane_slot "$(state_field "$n" Lane)")"
  goal_uid="$(state_field "$n" "Goal uid")"; [ -n "$goal_uid" ] || goal_uid="$(goal_uid_of "$goal")"
  line="{\"ts\":\"$(now_utc)\",\"repo\":$(json_str "$REPO"),\"issue\":$(json_val "$n"),\"slice\":$(json_str "$slice")"
  line+=",\"role\":$(json_str "$role"),\"type\":$(json_str "$type")"
  [ -z "$goal" ] || line+=",\"goal\":$(json_str "$goal")"
  [ -z "$goal_uid" ] || line+=",\"goal_uid\":$(json_str "$goal_uid")"
  [ -z "$lane" ] || line+=",\"lane\":$(json_val "$lane")"
  [ -z "${CLAUDE_CODE_SESSION_ID:-}" ] || line+=",\"session\":$(json_str "$CLAUDE_CODE_SESSION_ID")"
  for kv in "$@"; do
    case "$kv" in *=*) ;; *) echo "emit: ignoring '$kv' (not key=value)" >&2; continue ;; esac
    k="${kv%%=*}"; v="${kv#*=}"
    [[ "$k" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || { echo "emit: ignoring bad key '$k'" >&2; continue; }
    case "$k" in ts|repo|issue|slice|role|type|goal|goal_uid|lane|session) k="x_$k" ;; esac
    line+=",\"$k\":$(json_val "$v")"
  done
  printf '%s}\n' "$line" >> "$root/events.jsonl"
}

csv_field() { local s="${1//\"/\"\"}"; case "$s" in *,*|*\"*|*$'\n'*) printf '"%s"' "$s" ;; *) printf '%s' "$s" ;; esac; }

cmd_decision() {
  local n="${1:-}" slice="${2:-}" id="${3:-}" class="${4:-}" by="${5:-}" status="${6:-}" note="${7:-}"; n="${n#\#}"
  [ -n "$n" ] && [ -n "$id" ] && [ -n "$class" ] || {
    echo "usage: decision <n> <slice> <id> <class> <agent|owner> <taken|asked|answered|reversed> [note]" >&2; exit 1; }
  case "$by" in agent|owner) ;; *) echo "decision: by must be agent or owner" >&2; exit 1 ;; esac
  case "$status" in taken|asked|answered|reversed) ;; *) echo "decision: status must be taken, asked, answered or reversed" >&2; exit 1 ;; esac
  slice="$(slice_of "$n" "$slice")"
  # An owner question asked by a lane or the director must exist as a valid record
  # (<root>/<n>/questions/<id>.json, reference/questions.md): every surface renders from it.
  if [ "$by" = owner ] && [ "$status" = asked ]; then
    local qf="$root/$n/questions/$id.json" py
    case "${ROLE:-orchestrator}" in
      lane|director)
        [ -f "$qf" ] || { echo "decision: no question record $(out "$qf") — write it first (reference/questions.md, \"The record\")" >&2; exit 1; }
        py="$(find_python)" || { echo "decision: Python 3.9+ is needed to check $(out "$qf")" >&2; exit 1; }
        "$py" "$skill_dir/scripts/questions.py" check "$qf" >/dev/null || exit 1 ;;
      *) [ -f "$qf" ] || echo "note: no question record for $id; Bridge shows it only from $(out "$qf")" >&2 ;;
    esac
  fi
  mkdir -p "$root"
  local f="$root/decisions.csv"
  [ -s "$f" ] || echo "ts,repo,issue,slice,id,class,by,status,note" > "$f"
  printf '%s,%s,%s,%s,%s,%s,%s,%s,%s\n' "$(now_utc)" "$(csv_field "$REPO")" "$n" "$(csv_field "$slice")" \
    "$(csv_field "$id")" "$(csv_field "$class")" "$by" "$status" "$(csv_field "$note")" >> "$f"
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" decision "id=$id" "class=$class" "by=$by" "status=$status"
  echo "decision $id ($class) $by $status"
}

# Set "- Parked on:" in run.md's State, adding the line after "- Stage:" in older ledgers.
set_parked() {
  local f="$root/$1/run.md" val="$2"
  [ -f "$f" ] || { echo "no run.md for #$1 (run.sh issue $1 first)" >&2; exit 1; }
  local tmp="$f.tmp.$$"
  if grep -q '^- Parked on:' "$f"; then
    awk -v v="$val" '/^- Parked on:/ { print "- Parked on: " v; next } { print }' "$f" > "$tmp"
  else
    awk -v v="$val" '{ print } /^- Stage:/ && !done { print "- Parked on: " v; done = 1 }' "$f" > "$tmp"
  fi
  mv "$tmp" "$f"
}

cmd_park() {
  local n="${1:-}" slice="${2:-}" id="${3:-}"; n="${n#\#}"
  [ -n "$n" ] && [ -n "$id" ] || { echo "usage: park <n> <slice> <decision-id>" >&2; exit 1; }
  local ts; ts="$(now_utc)"
  set_parked "$n" "$id (since $ts)"
  slice="$(slice_of "$n" "$slice")"
  rj_lock "$n" "$slice"; rj_load "$n" "$slice"
  rj_parked_on="$(json_str "$id")"; rj_parked_since="$(json_str "$ts")"
  rj_write "$n" "$slice"; rj_unlock
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" park "decision=$id"
  echo "parked #$n on $id"
  ticket_refresh "$n"
}

cmd_unpark() {
  local n="${1:-}" slice="${2:-}"; n="${n#\#}"
  [ -n "$n" ] || { echo "usage: unpark <n> <slice>" >&2; exit 1; }
  set_parked "$n" ""
  slice="$(slice_of "$n" "$slice")"
  rj_lock "$n" "$slice"; rj_load "$n" "$slice"
  rj_parked_on=null; rj_parked_since=null
  if [ "$rj_outcome" = '"parked"' ]; then rj_outcome=null; fi
  rj_write "$n" "$slice"; rj_unlock
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" unpark
  echo "unparked #$n"
  ticket_refresh "$n"
}

# ---------- run.json (schema: ../schema/run.schema.json) ----------
# run.json is the machine-readable copy of a run's fields, written only here (reference/context.md).
# run.json layout (the only layout run.sh reads back): one top-level key per line, in schema
# order; nested objects on that line; one session per line inside "sessions": [ … ].
# The rj_* variables hold raw JSON fragments ('"text"', 7, true, null).

rj_lockdir=""

rj_file() { # <n> <slice-as-given> -> <root>/<n>/run.json, or run-<slice>.json when slice != n
  local n="$1" s; s="$(slice_of "$n" "${2:-}")"
  if [ "$s" = "$n" ]; then printf '%s/%s/run.json' "$root" "$n"; else printf '%s/%s/run-%s.json' "$root" "$n" "$s"; fi
}

rj_reset() { # the empty run for issue <n>
  rj_issue_number="$1"; rj_issue_title=null; rj_issue_type=null; rj_issue_url=null; rj_slice=null
  rj_mode='"interactive"'; rj_goal_label=null; rj_goal_uid=null; rj_stage=null; rj_stageSince=null
  rj_branch=null; rj_worktree=null; rj_slot=null; rj_parked_on=null; rj_parked_since=null
  rj_pr_number=null; rj_pr_draft=null; rj_outcome=null; rj_sessions=""
}

rj_lock() { # <n> <slice>: a mkdir lock per file; after 5 s of waiting it is taken over
  local f d b i=0
  f="$(rj_file "$1" "${2:-}")"; d="${f%/*}"; b="${f##*/}"
  mkdir -p "$d"
  rj_lockdir="$d/.$b.lock"
  trap rj_unlock EXIT
  until mkdir "$rj_lockdir" 2>/dev/null; do
    i=$((i + 1))
    if [ "$i" -ge 50 ]; then
      echo "note: the lock on $b was held for 5 s; taking it over" >&2
      rm -rf "$rj_lockdir"; mkdir -p "$rj_lockdir"; break
    fi
    sleep 0.1
  done
  printf '%s\n' "$$" > "$rj_lockdir/owner"
}

# Release the lock only while it is still ours (a taken-over lock belongs to its new holder).
rj_unlock() {
  if [ -n "$rj_lockdir" ] && [ "$(cat "$rj_lockdir/owner" 2>/dev/null || true)" = "$$" ]; then rm -rf "$rj_lockdir"; fi
  rj_lockdir=""
  return 0
}

rj_die() { rj_unlock; echo "$1" >&2; exit 1; }

# The value of "key" in a one-line JSON fragment, or null.
rj_get() {
  local frag="$1" key="$2" re
  re='"'"$key"'": ("([^"\\]|\\.)*"|-?[0-9]+|true|false|null)'
  if [[ $frag =~ $re ]]; then printf '%s' "${BASH_REMATCH[1]}"; else printf null; fi
}

rj_parse() { # <file>: read run.sh's own layout back into the rj_* variables
  local f="$1" line key val in_s=0 re_top='^  "([A-Za-z]+)": (.*)$'
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    if [ "$in_s" = 1 ]; then
      case "$line" in '  ],'*|'  ]') in_s=0; continue ;; esac
      line="${line#"${line%%[![:space:]]*}"}"; line="${line%,}"
      if [ -n "$line" ]; then rj_sessions="${rj_sessions:+$rj_sessions$'\n'}$line"; fi
      continue
    fi
    [[ $line =~ $re_top ]] || continue
    key="${BASH_REMATCH[1]}"; val="${BASH_REMATCH[2]}"; val="${val%,}"
    case "$key" in
      issue)  rj_issue_title="$(rj_get "$val" title)"; rj_issue_type="$(rj_get "$val" type)"; rj_issue_url="$(rj_get "$val" url)" ;;
      mode)   rj_mode="$val" ;;
      goal)   rj_goal_label="$(rj_get "$val" label)"; rj_goal_uid="$(rj_get "$val" uid)" ;;
      stage)  rj_stage="$val" ;;
      stageSince) rj_stageSince="$val" ;;
      branch) rj_branch="$val" ;;
      worktree) rj_worktree="$val" ;;
      slot)   rj_slot="$val" ;;
      parked) rj_parked_on="$(rj_get "$val" on)"; rj_parked_since="$(rj_get "$val" since)" ;;
      pr)     rj_pr_number="$(rj_get "$val" number)"; rj_pr_draft="$(rj_get "$val" draft)" ;;
      outcome) rj_outcome="$val" ;;
      sessions) [ "$val" != "[" ] || in_s=1 ;;
    esac
  done < "$f"
}

# The Issue section of run.md: prints "T<title>" and "U<url>" (the only run.md parser; see rj_backfill).
rj_issue_section() {
  awk -v needle="https://github.com/$REPO/issues/$1" '
    /^## Issue[ \t\r]*$/ { on = 1; next }
    on && /^## / { exit }
    !on { next }
    {
      sub(/\r$/, "")
      if (c) { if (index($0, "-->")) c = 0; next }
      line = $0; sub(/^[ \t]+/, "", line); sub(/[ \t]+$/, "", line)
      if (line == "") next
      if (substr(line, 1, 4) == "<!--") { if (!index(line, "-->")) c = 1; next }
      if (u == "") { i = index(line, needle); if (i) { r = substr(line, i + length(needle)); if (r !~ /^[0-9]/) u = needle } }
      if (substr(line, 1, 1) == "#") next
      if (line ~ /^(- )?([Uu][Rr][Ll]:[ \t]*)?https?:\/\/[^ \t]+$/ || line ~ /^\[.*\]\(.*\)$/) next
      if (t == "") {
        x = line; sub(/^- /, "", x)
        if (tolower(substr(x, 1, 6)) == "title:") { x = substr(x, 7); sub(/^[ \t]+/, "", x) }
        t = x
      }
    }
    END { if (t != "") print "T" t; if (u != "") print "U" u }' "$root/$2/run.md"
}

rj_backfill() { # <n> <slice>: the run's fields from run.md, usage-marks.tsv and events.jsonl
  local n="$1" slice="$2" md="$root/$1/run.md" marks="$root/$1/usage-marks.tsv" ev="$root/events.jsonl"
  local l v w re id ts
  rj_reset "$n"
  [ -f "$md" ] || return 0
  # issue
  local title="" url=""
  while IFS= read -r l; do
    case "$l" in T*) title="${l#T}" ;; U*) url="${l#U}" ;; esac
  done < <(rj_issue_section "$n" "$n")
  [ -z "$title" ] || rj_issue_title="$(json_str "$title")"
  [ -z "$url" ] || rj_issue_url="$(json_str "$url")"
  # stage and when it began
  v="$(state_field "$n" Stage)"; v="${v%% *}"
  case "$v" in prepare|plan|build|pr|merged|done) rj_stage="$(json_str "$v")" ;; *) v="" ;; esac
  if [ -n "$v" ] && [ -f "$marks" ]; then
    ts="$(awk -F'\t' -v s="$slice" -v st="$v" '!/^#/ && $3 == s && $4 == st { t = $1 } END { print t }' "$marks" | tr -d '\r')"
    if [[ $ts =~ ^[0-9]{4}-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z$ ]]; then rj_stageSince="$(json_str "$ts")"; fi
  fi
  # branch and worktree
  v="$(state_field "$n" Branch)"
  w="${v%% *}"; [ -z "$w" ] || rj_branch="$(json_str "$w")"
  re='\(worktree ([^,)]*)'
  if [[ $v =~ $re ]]; then w="${BASH_REMATCH[1]}"; w="${w%"${w##*[![:space:]]}"}"; [ -z "$w" ] || rj_worktree="$(json_str "$w")"; fi
  # goal
  v="$(state_field "$n" Goal)"; v="${v%% *}"
  if [ -n "$v" ]; then
    w="$(state_field "$n" "Goal uid")"; [ -n "$w" ] || w="$(goal_uid_of "$v")"
    rj_goal_label="$(json_str "$v")"; if [ -n "$w" ]; then rj_goal_uid="$(json_str "$w")"; fi
  fi
  # mode and slot
  v="$(state_field "$n" Lane)"
  if [ -n "$v" ]; then
    rj_mode='"lane"'
    re='slot (0|[1-9][0-9]*)'
    if [[ $v =~ $re ]]; then rj_slot="${BASH_REMATCH[1]}"; elif [[ $v =~ ^(0|[1-9][0-9]*)$ ]]; then rj_slot="$v"; fi
  fi
  # parked
  v="$(state_field "$n" "Parked on")"
  if [ -n "$v" ]; then
    re='^([^ ]+)( \(since ([^)]*)\))?'
    if [[ $v =~ $re ]]; then
      rj_parked_on="$(json_str "${BASH_REMATCH[1]}")"
      ts="${BASH_REMATCH[3]}"
      if [[ $ts =~ ^[0-9]{4}-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z$ ]]; then rj_parked_since="$(json_str "$ts")"; fi
    fi
  fi
  # the last pr event of this slice
  if [ -f "$ev" ]; then
    l="$(grep -F '"type":"pr"' "$ev" | grep -F "\"issue\":$n,\"slice\":\"$slice\"," | tail -n 1 || true)"
    re='"number":([0-9]+)'
    if [[ $l =~ $re ]]; then
      rj_pr_number="${BASH_REMATCH[1]}"; rj_pr_draft=false
      re='"draft":(true|false)'; if [[ $l =~ $re ]]; then rj_pr_draft="${BASH_REMATCH[1]}"; fi
    fi
  fi
  # outcome
  if [ "$rj_stage" = '"merged"' ]; then rj_outcome='"done"'
  else
    l="$(grep -E "LANE #$n $slice: (DONE|PARKED|FAILED)" "$md" | tail -n 1 || true)"
    re="LANE #$n $slice: (DONE|PARKED|FAILED)"
    if [[ $l =~ $re ]]; then rj_outcome="\"$(printf '%s' "${BASH_REMATCH[1]}" | tr 'A-Z' 'a-z')\""; fi
  fi
  # sessions: distinct, in order of first appearance
  if [ -f "$marks" ]; then
    local role=orchestrator; [ "$rj_mode" != '"lane"' ] || role=lane
    while IFS=$'\t' read -r id ts; do
      ts="${ts%$'\r'}"
      if [[ $ts =~ ^[0-9]{4}-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z$ ]]; then ts="$(json_str "$ts")"; else ts=null; fi
      rj_sessions="${rj_sessions:+$rj_sessions$'\n'}{\"id\": $(json_str "$id"), \"role\": \"$role\", \"since\": $ts}"
    done < <(awk -F'\t' -v s="$slice" '!/^#/ && $3 == s && $2 != "" && $2 != "unknown" && !seen[$2]++ { print $2 "\t" $1 }' "$marks")
  fi
}

rj_load() { # <n> <slice>: the run's current fields (from run.json; else from run.md)
  local n="$1" slice f sv
  slice="$(slice_of "$n" "${2:-}")"; f="$(rj_file "$n" "$slice")"
  rj_reset "$n"
  if [ -f "$f" ]; then
    sv="$(sed -n 's/^  "schema": \([0-9][0-9]*\).*/\1/p' "$f" | head -n 1)"
    if [ -z "$sv" ]; then
      mv -f "$f" "$f.unreadable"
      echo "note: ${f##*/} had no schema line; kept as ${f##*/}.unreadable and rebuilt from run.md" >&2
      rj_backfill "$n" "$slice"
    elif [ "$sv" -gt 1 ]; then rj_die "error: run.json written by a newer skill (schema $sv)"
    else rj_parse "$f"; fi
  else rj_backfill "$n" "$slice"; fi
  if [ "$slice" = "$n" ]; then rj_slice=null; else rj_slice="$(json_str "$slice")"; fi
}

rj_render() { # the file's text, in the layout above
  local v pj gj prj s sl
  v="$(skill_version)"; v="${v%%$'\t'*}"
  [[ $v =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || v=unknown
  if [ "$rj_goal_label" = null ]; then gj=null; else gj="{\"label\": $rj_goal_label, \"uid\": $rj_goal_uid}"; fi
  if [ "$rj_parked_on" = null ]; then pj=null; else pj="{\"on\": $rj_parked_on, \"since\": $rj_parked_since}"; fi
  if [ "$rj_pr_number" = null ]; then prj=null; else prj="{\"number\": $rj_pr_number, \"draft\": $([ "$rj_pr_draft" = true ] && echo true || echo false)}"; fi
  printf '{\n  "schema": 1,\n  "writer": {"skill": "implement", "version": %s},\n  "repo": %s,\n' "$(json_str "$v")" "$(json_str "$REPO")"
  printf '  "issue": {"number": %s, "title": %s, "type": %s, "url": %s},\n' "$rj_issue_number" "$rj_issue_title" "$rj_issue_type" "$rj_issue_url"
  printf '  "slice": %s,\n  "mode": %s,\n  "goal": %s,\n  "stage": %s,\n  "stageSince": %s,\n' "$rj_slice" "$rj_mode" "$gj" "$rj_stage" "$rj_stageSince"
  printf '  "branch": %s,\n  "worktree": %s,\n  "slot": %s,\n  "parked": %s,\n  "pr": %s,\n  "outcome": %s,\n' "$rj_branch" "$rj_worktree" "$rj_slot" "$pj" "$prj" "$rj_outcome"
  if [ -z "$rj_sessions" ]; then printf '  "sessions": [],\n'
  else
    printf '  "sessions": [\n'
    sl="$rj_sessions"
    while [ -n "$sl" ]; do
      case "$sl" in *$'\n'*) s="${sl%%$'\n'*}"; sl="${sl#*$'\n'}"; printf '    %s,\n' "$s" ;; *) printf '    %s\n' "$sl"; sl="" ;; esac
    done
    printf '  ],\n'
  fi
  printf '  "updatedAt": "%s"\n}\n' "$(now_utc)"
}

rj_write() { # <n> <slice>: print to a dot-file temp in the same folder, then rename it over run.json
  local f dir base tmp i
  f="$(rj_file "$1" "${2:-}")"; dir="${f%/*}"; base="${f##*/}"; tmp="$dir/.$base.tmp.$$"
  mkdir -p "$dir"
  rj_render > "$tmp"
  for i in 1 2 3 4 5; do
    if mv -f "$tmp" "$f"; then return 0; fi
    sleep 0.2
  done
  rj_die "error: could not rename $(out "$tmp") to $base (left in place)"
}

rj_add_session() { # the calling session, once, with its role
  local id="${CLAUDE_CODE_SESSION_ID:-}" role needle
  [ -n "$id" ] || return 0
  needle="{\"id\": $(json_str "$id"),"
  if [[ $rj_sessions == *"$needle"* ]]; then return 0; fi
  role="$(printf '%s' "${ROLE:-orchestrator}" | tr 'A-Z' 'a-z')"
  [[ $role =~ ^[a-z][a-z-]*$ ]] || role=orchestrator
  rj_sessions="${rj_sessions:+$rj_sessions$'\n'}$needle \"role\": \"$role\", \"since\": \"$(now_utc)\"}"
}

# Undo the escapes of jq's @tsv: \\ \t \n \r.
rj_tsv_unescape() {
  local s="$1" o=""
  while [ -n "$s" ]; do
    case "$s" in
      '\\'*) o+='\'; s="${s#??}" ;;
      '\t'*) o+=$'\t'; s="${s#??}" ;;
      '\n'*) o+=' '; s="${s#??}" ;;
      '\r'*) s="${s#??}" ;;
      *) o+="${s:0:1}"; s="${s:1}" ;;
    esac
  done
  printf '%s' "$o"
}

# The issue's title, url and type from GitHub (never fatal). Type: the Type field first
# (Feature, Bug, Task), else the first of the labels bug, enhancement, chore. The title is never read.
rj_fetch_issue() {
  local n="$1" line t u ty lb ty_j="" lab
  rf_title=""; rf_url=""; rf_type=""
  if ! line="$("${GH:-gh}" api "repos/$REPO/issues/$n" --jq '[.title, .html_url, (.type.name // ""), ([.labels[].name] | join(","))] | @tsv' 2>/dev/null)" || [ -z "$line" ]; then
    echo "note: issue #$n not fetched; run.json keeps its issue fields" >&2; return 0
  fi
  line="${line%$'\r'}"
  t="${line%%$'\t'*}"; line="${line#*$'\t'}"
  u="${line%%$'\t'*}"; line="${line#*$'\t'}"
  ty="${line%%$'\t'*}"; lb="${line#*$'\t'}"
  rf_title="$(json_str "$(rj_tsv_unescape "$t")")"
  [ -z "$u" ] || rf_url="$(json_str "$u")"
  case "$(printf '%s' "$ty" | tr 'A-Z' 'a-z')" in feature) ty_j=feature ;; bug) ty_j=bug ;; task) ty_j=chore ;; esac
  if [ -z "$ty_j" ]; then
    for lab in bug enhancement chore; do
      case ",$(printf '%s' "$lb" | tr 'A-Z' 'a-z')," in *",$lab,"*) ty_j="$lab"; break ;; esac
    done
    [ "$ty_j" != enhancement ] || ty_j=feature
  fi
  [ -z "$ty_j" ] || rf_type="\"$ty_j\""
}

# Fill the issue fields that are still null from the last rj_fetch_issue; never overwrite one.
rj_apply_fetched() {
  if [ "$rj_issue_title" = null ] && [ -n "$rf_title" ]; then rj_issue_title="$rf_title"; fi
  if [ "$rj_issue_url" = null ] && [ -n "$rf_url" ]; then rj_issue_url="$rf_url"; fi
  if [ "$rj_issue_type" = null ] && [ -n "$rf_type" ]; then rj_issue_type="$rf_type"; fi
}

cmd_lane_end() {
  local n="${1:-}" slice="${2:-}" outcome="${3:-}"; n="${n#\#}"
  case "$outcome" in parked|failed) ;; *) echo "usage: lane-end <n> <slice> <parked|failed>" >&2; exit 1 ;; esac
  [ -n "$n" ] || { echo "usage: lane-end <n> <slice> <parked|failed>" >&2; exit 1; }
  slice="$(slice_of "$n" "$slice")"
  rj_lock "$n" "$slice"; rj_load "$n" "$slice"
  rj_outcome="\"$outcome\""
  rj_write "$n" "$slice"; rj_unlock
  log_line "$n" "lane: ended $outcome"
  echo "lane #$n ended $outcome"
  ticket_refresh "$n"
}

cmd_set() {
  local n="${1:-}" slice="${2:-}" f="${3:-}" v="${4-}" j="" label uid; n="${n#\#}"
  { [ -n "$n" ] && [ -n "$f" ] && [ $# -ge 4 ]; } || { echo "usage: set <n> <slice> <field> <value>" >&2; exit 1; }
  slice="$(slice_of "$n" "$slice")"
  case "$f" in
    schema|writer|repo|issue.number|slice|stageSince|updatedAt) echo "set: $f is written by run.sh itself" >&2; exit 1 ;;
    parked|parked.*) echo "set: use run.sh park / unpark" >&2; exit 1 ;;
    sessions|sessions.*) echo "set: sessions join with run.sh begin" >&2; exit 1 ;;
    issue.title|issue.url|branch|worktree) if [ "$v" = null ]; then j=null; else j="$(json_str "$v")"; fi ;;
    issue.type) if [ "$v" = null ]; then j=null; elif [[ $v =~ ^[a-z]+$ ]]; then j="\"$v\""; else echo "set: $f must be lowercase letters or null" >&2; exit 1; fi ;;
    mode) case "$v" in interactive|lane) j="\"$v\"" ;; *) echo "set: mode must be interactive or lane" >&2; exit 1 ;; esac ;;
    goal) [ -n "$v" ] || { echo "set: goal must be a label or null" >&2; exit 1; } ;;
    stage) case "$v" in prepare|plan|build|pr|merged|done) j="\"$v\"" ;; null) j=null ;; *) echo "set: stage must be prepare, plan, build, pr, merged, done or null" >&2; exit 1 ;; esac ;;
    slot) if [ "$v" = null ] || [[ $v =~ ^(0|[1-9][0-9]*)$ ]]; then j="$v"; else echo "set: slot must be a non-negative integer or null" >&2; exit 1; fi ;;
    outcome) case "$v" in done|parked|failed) j="\"$v\"" ;; null) j=null ;; *) echo "set: outcome must be done, parked, failed or null" >&2; exit 1 ;; esac ;;
    pr) if [ "$v" = null ] || [[ $v =~ ^[1-9][0-9]*$ ]]; then j="$v"; else echo "set: pr must be a positive integer or null" >&2; exit 1; fi ;;
    pr.draft) case "$v" in true|false) j="$v" ;; *) echo "set: pr.draft must be true or false" >&2; exit 1 ;; esac ;;
    *) echo "set: run.json has no field '$f'" >&2; exit 1 ;;
  esac
  rj_lock "$n" "$slice"; rj_load "$n" "$slice"
  case "$f" in
    issue.title) rj_issue_title="$j" ;;
    issue.url) rj_issue_url="$j" ;;
    issue.type) rj_issue_type="$j" ;;
    branch) rj_branch="$j" ;;
    worktree) rj_worktree="$j" ;;
    mode) rj_mode="$j" ;;
    slot) rj_slot="$j" ;;
    outcome) rj_outcome="$j" ;;
    goal)
      if [ "$v" = null ]; then rj_goal_label=null; rj_goal_uid=null
      else
        label="${v%% *}"; uid="$(goal_uid_of "$label")"
        rj_goal_label="$(json_str "$label")"; if [ -n "$uid" ]; then rj_goal_uid="$(json_str "$uid")"; else rj_goal_uid=null; fi
      fi ;;
    stage)
      rj_stage="$j"
      if [ "$v" = null ]; then rj_stageSince=null; else rj_stageSince="$(json_str "$(now_utc)")"; set_state "$n" Stage "$v"; fi ;;
    pr)
      if [ "$v" = null ]; then rj_pr_number=null; rj_pr_draft=null
      else rj_pr_number="$v"; if [ "$rj_pr_draft" = null ]; then rj_pr_draft=false; fi; fi ;;
    pr.draft)
      [ "$rj_pr_number" != null ] || rj_die "set: pr.draft needs a pr; set pr first"
      rj_pr_draft="$j" ;;
  esac
  rj_write "$n" "$slice"; rj_unlock
  echo "set #$n $f"
}

# manifest --all: a run.json for every run (and slice) under the root that has none; existing ones stay.
cmd_manifest() {
  [ "${1:-}" = "--all" ] && [ $# -eq 1 ] || { echo "usage: manifest --all" >&2; exit 1; }
  local d n marks s f wrote=0 kept=0 slices
  for d in "$root"/*/; do
    [ -d "$d" ] || continue
    d="${d%/}"; n="${d##*/}"
    [[ $n =~ ^[0-9]+$ ]] && [ -f "$d/run.md" ] || continue
    marks="$d/usage-marks.tsv"; slices=""
    [ ! -f "$marks" ] || slices="$(awk -F'\t' '!/^#/ && $3 != "" && !seen[$3]++ { print $3 }' "$marks" | tr -d '\r')"
    [ -n "$slices" ] || slices="$n"
    while IFS= read -r s; do
      f="$(rj_file "$n" "$s")"
      if [ -f "$f" ]; then kept=$((kept + 1)); continue; fi
      rj_lock "$n" "$s"; rj_load "$n" "$s"; rj_write "$n" "$s"; rj_unlock
      wrote=$((wrote + 1))
    done <<< "$slices"
  done
  echo "manifest: wrote $wrote, kept $kept"
}

# ---------- warnings and runtime errors in check output (reference/metrics.md) ----------

# Lines that are a warning (eslint, MSBuild/dotnet, compilers, pytest, generic "warning:" markers)...
WARN_RE='(^|[^A-Za-z])warning([^A-Za-z]|$)|^[[:space:]]*warn([^A-Za-z]|$)|\[warn(ing)?\]'
# ...but not totals such as "3 Warning(s)", "0 warnings", "(0 errors, 5 warnings)".
WARN_SUMMARY_RE='(^|[[:space:](,])[0-9]+ (warning|warnings|warning\(s\))([^A-Za-z]|$)'
# Runtime errors seen while tests run the app: uncaught exceptions, browser page errors, console errors.
ERROR_RE='Unhandled|Uncaught|UnhandledPromiseRejection|pageerror|console\.error|\[console\][[:space:]]*error|^[[:space:]]*([A-Za-z]+\.)*[A-Za-z]*Exception:'

count_lines() {  # count_lines <file> <match RE> [<exclude RE>]
  if [ -n "${3:-}" ]; then grep -Ei -- "$2" "$1" 2>/dev/null | grep -Eiv -- "$3" | wc -l | tr -d ' '
  else grep -Eic -- "$2" "$1" 2>/dev/null || true; fi
}

scan_args() {  # sets warn_re and error_re from defaults plus --warn / --error
  warn_re="$WARN_RE" error_re="$ERROR_RE"
  while [ $# -gt 0 ]; do
    case "$1" in
      --warn) warn_re="$warn_re|$2"; shift 2 ;;
      --error) error_re="$error_re|$2"; shift 2 ;;
      *) echo "scan: unknown option $1" >&2; exit 1 ;;
    esac
  done
}

cmd_scan() {
  local n="${1:-}" slice="${2:-}" check="${3:-}" log="${4:-}"; n="${n#\#}"
  [ -n "$n" ] && [ -n "$check" ] && [ -f "$log" ] || { echo "usage: scan <n> <slice> <check> <logfile> [--warn RE] [--error RE]" >&2; exit 1; }
  shift 4
  scan_args "$@"
  local w e
  w="$(count_lines "$log" "$warn_re" "$WARN_SUMMARY_RE")"; e="$(count_lines "$log" "$error_re")"
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" checks "check=$check" "warnings=${w:-0}" "runtime_errors=${e:-0}"
  echo "scan $check: ${w:-0} warnings, ${e:-0} runtime errors"
}

cmd_baseline() {
  local check="${1:-}" log="${2:-}"
  [ -n "$check" ] && [ -f "$log" ] || { echo "usage: baseline <check> <logfile> [--warn RE]" >&2; exit 1; }
  shift 2
  scan_args "$@"
  local w f="$root/baseline.tsv" tmp
  w="$(count_lines "$log" "$warn_re" "$WARN_SUMMARY_RE")"
  mkdir -p "$root"
  [ -f "$f" ] || printf '# check\twarnings\trecorded\tsha\n' > "$f"
  tmp="$f.tmp.$$"
  awk -F'\t' -v c="$check" '$1 != c' "$f" > "$tmp"
  printf '%s\t%s\t%s\t%s\n' "$check" "${w:-0}" "$(now_utc)" "$(git rev-parse --short HEAD 2>/dev/null)" >> "$tmp"
  mv "$tmp" "$f"
  echo "baseline $check: ${w:-0} warnings"
}

# ---------- bundled steps: one call for a fixed sequence (reference/metrics.md, "Bundled steps") ----------
# Each runs exactly the commands and records the separate steps would; it only saves the
# coordinator the calls (and the re-read context) between them.

# Set a field of run.md's State ("- Stage: plan  <!-- … -->" keeps its comment).
set_state() {
  local f="$root/$1/run.md" field="$2" val="$3"
  [ -f "$f" ] || return 0
  local tmp="$f.tmp.$$"
  awk -v k="- $field:" -v v="$val" '
    !done && index($0, k) == 1 {
      c = ""; i = index($0, "<!--"); if (i) c = "    " substr($0, i)
      print k " " v c; done = 1; next }
    { print }' "$f" > "$tmp"
  mv "$tmp" "$f"
}

# Append one line to run.md's Log (the last section).
log_line() {
  local f="$root/$1/run.md"
  [ -f "$f" ] || return 0
  printf -- '- %s %s\n' "$(date -u +%Y-%m-%d)" "$2" >> "$f"
}

# The slice's latest total_cost in <root>/usage.csv (empty when not collected or no Python).
slice_cost() {
  local f="$root/usage.csv" py
  [ -f "$f" ] && py="$(find_python)" || return 0
  "$py" -c 'import csv, sys
rows = [r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8", newline="")) if (r.get("issue"), r.get("slice")) == (sys.argv[2], sys.argv[3])]
print(rows[-1]["total_cost"] if rows else "")' "$(out "$f")" "$1" "$2"
}

# begin <n> <slice> <plan|build|pr> [--budget <usd>] [--goal <label>] [--slot <k>]
#   = run.json (stage, session, and what the stage knows) + State Stage + mark + emit stage;
#   with --budget (lane mode: the machine's spend.per_slice_usd) also usage collect
#   and the budget comparison, printing "budget: $<cost> of $<usd> ok|over".
cmd_begin() {
  local n="${1:-}" slice="${2:-}" stage="${3:-}" budget="" goal="" slot=""; n="${n#\#}"
  [ -n "$n" ] && [ -n "$stage" ] || { echo "usage: begin <n> <slice> <stage> [--budget <usd>] [--goal <label>] [--slot <k>]" >&2; exit 1; }
  shift 3
  while [ $# -gt 0 ]; do
    case "$1" in
      --budget) budget="${2:-}"; shift 2 ;;
      --goal) goal="${2:-}"; goal="${goal%% *}"; shift 2 ;;
      --slot) slot="${2:-}"; [[ $slot =~ ^(0|[1-9][0-9]*)$ ]] || { echo "usage: begin: --slot must be a non-negative integer" >&2; exit 1; }; shift 2 ;;
      *) echo "begin: unknown option $1" >&2; exit 1 ;;
    esac
  done
  slice="$(slice_of "$n" "$slice")"
  # The GitHub call comes before the lock, so the lock is never held across the network.
  rf_title=""; rf_url=""; rf_type=""
  rj_load "$n" "$slice"
  if [ "$stage" = plan ] || [ "$rj_issue_title" = null ] || [ "$rj_issue_url" = null ]; then rj_fetch_issue "$n"; fi
  rj_lock "$n" "$slice"; rj_load "$n" "$slice"
  rj_apply_fetched
  case "$stage" in prepare|plan|build|pr|merged|done) rj_stage="\"$stage\"" ;; *) rj_stage=null ;; esac
  rj_stageSince="$(json_str "$(now_utc)")"
  set_state "$n" Stage "$stage"
  if [ "$rj_outcome" != '"done"' ]; then rj_outcome=null; fi
  if [ "${ROLE:-}" = lane ]; then rj_mode='"lane"'; fi
  if [ -n "$goal" ]; then
    local uid; uid="$(goal_uid_of "$goal")"
    rj_goal_label="$(json_str "$goal")"; if [ -n "$uid" ]; then rj_goal_uid="$(json_str "$uid")"; else rj_goal_uid=null; fi
  fi
  if [ "$stage" = build ]; then
    local top br
    top="$(git rev-parse --show-toplevel 2>/dev/null || true)"; br="$(git branch --show-current 2>/dev/null || true)"
    if [ -n "$top" ]; then rj_worktree="$(json_str "$(out "$top")")"; fi
    if [ -n "$br" ]; then rj_branch="$(json_str "$br")"; fi
    if [ -n "$slot" ]; then rj_slot="$slot"; fi
  fi
  rj_add_session
  rj_write "$n" "$slice"; rj_unlock
  cmd_mark "$n" "$slice" "$stage"
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" stage "stage=$stage"
  if [ -n "$budget" ]; then
    cmd_usage collect --repo "$REPO" --issue "$n" --slice "$slice" | tail -n 3
    local c; c="$(slice_cost "$n" "$slice")"
    if [ -z "$c" ]; then echo "budget: not collected yet, \$$budget allowed"
    elif awk -v c="$c" -v b="$budget" 'BEGIN { exit !(c + 0 > b + 0) }'; then echo "budget: \$$c of \$$budget over"
    else echo "budget: \$$c of \$$budget ok"; fi
  fi
  ticket_refresh "$n"
}

# checks <n> <slice> <list> [--only a,b] [--warn RE] [--error RE]
#   Runs the full check set (build.md step 11) from <list>: one line per check,
#   `<name><TAB><job or -><TAB><command>`, in order (slow end-to-end ones last), one at a time.
#   Each: loads ./.env.lane when present, runs through the harness's budget.sh when <job> is
#   not "-", keeps its output in <run dir>/checks/<name>.log, and scans it (run.sh scan). Then
#   one `checks first_pass=<bool> failed=<k>` event and one run.md Log line. Prints one line
#   per check and, for a failure, only the log's last 40 lines. Exits 1 if any check failed.
cmd_checks() {
  local n="${1:-}" slice="${2:-}" list="${3:-}" only=""; n="${n#\#}"
  [ -n "$n" ] && [ -f "$list" ] || { echo "usage: checks <n> <slice> <list file> [--only a,b] [--warn RE] [--error RE]" >&2; exit 1; }
  shift 3
  local scan_opts=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --only) only=",$2,"; shift 2 ;;
      --warn|--error) scan_opts+=("$1" "$2"); shift 2 ;;
      *) echo "checks: unknown option $1" >&2; exit 1 ;;
    esac
  done
  slice="$(slice_of "$n" "$slice")"
  local dir="$root/$n/checks" budget="$skill_dir/../harness/scripts/budget.sh"
  mkdir -p "$dir"
  local ran=0 failed=0 names_failed="" name job cmd rc start log
  while IFS=$'\t' read -r name job cmd <&3 || [ -n "$name" ]; do
    case "$name" in ''|'#'*) continue ;; esac
    [ -z "$only" ] || case "$only" in *",$name,"*) ;; *) continue ;; esac
    log="$dir/$name.log"; start=$SECONDS
    set +e
    if [ -n "$job" ] && [ "$job" != "-" ]; then
      ( [ ! -f ./.env.lane ] || { set -a; . ./.env.lane; set +a; }; bash "$budget" "$job" -- bash -c "$cmd" ) < /dev/null > "$log" 2>&1
    else
      ( [ ! -f ./.env.lane ] || { set -a; . ./.env.lane; set +a; }; bash -c "$cmd" ) < /dev/null > "$log" 2>&1
    fi
    rc=$?
    set -e
    ran=$((ran + 1))
    local scanned; scanned="$(ROLE="${ROLE:-orchestrator}" cmd_scan "$n" "$slice" "$name" "$log" ${scan_opts[@]+"${scan_opts[@]}"} | sed 's/^scan [^:]*: //')"
    if [ "$rc" -eq 0 ]; then
      echo "PASS $name ($((SECONDS - start))s; $scanned)"
    else
      failed=$((failed + 1)); names_failed+="${names_failed:+, }$name"
      echo "FAIL $name (exit $rc, $((SECONDS - start))s; $scanned) - last lines of $(out "$log"):"
      tail -n 40 "$log" | sed 's/^/    /'
    fi
  done 3< "$list"
  [ "$ran" -gt 0 ] || { echo "checks: nothing to run in $list${only:+ for $only}" >&2; exit 1; }
  local fp=true; [ "$failed" -eq 0 ] || fp=false
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" checks "first_pass=$fp" "failed=$failed"
  log_line "$n" "build: full checks${only:+ (re-run: ${only//,/ })}: $((ran - failed)) of $ran passed${names_failed:+; failed: $names_failed} (logs in checks/)"
  echo "checks: $((ran - failed)) of $ran passed"
  ticket_refresh "$n"
  [ "$failed" -eq 0 ]
}

# A slice named differently from the one `begin` marked would get a ledger row of its own, with
# the run's cost split or counted twice. An issue with no marks at all (an old run) is let through.
known_slice() {
  local f="$root/$1/usage-marks.tsv" slices
  [ -f "$f" ] || return 0
  slices="$(awk -F'\t' '!/^#/ && NF >= 4 && !seen[$3]++ { printf "%s%s", sep, $3; sep = ", " }' "$f" | tr -d '\r')"
  [ -n "$slices" ] || return 0
  case ", $slices, " in *", $2, "*) return 0 ;; esac
  echo "$3: #$1 has no slice '$2' (begun: $slices). Use one of those, or run \`begin\` or \`mark\` for a new slice first" >&2
  exit 1
}

# pr-opened <n> <slice> <pr> [--draft]
#   = emit stage=pr, emit pr number= draft=, mark pr, State Stage: pr, a Log line, usage collect --pr
#   (whose one-line result also goes to the Log).
cmd_pr_opened() {
  local n="${1:-}" slice="${2:-}" pr="${3:-}" draft=false; n="${n#\#}"; pr="${pr#\#}"
  { [ -n "$n" ] && [[ $pr =~ ^[1-9][0-9]*$ ]]; } || { echo "usage: pr-opened <n> <slice> <pr> [--draft]" >&2; exit 1; }
  [ "${4:-}" = "--draft" ] && draft=true
  slice="$(slice_of "$n" "$slice")"
  known_slice "$n" "$slice" pr-opened
  rj_lock "$n" "$slice"; rj_load "$n" "$slice"
  rj_pr_number="$pr"; rj_pr_draft="$draft"; rj_stage='"pr"'; rj_stageSince="$(json_str "$(now_utc)")"
  set_state "$n" Stage pr
  rj_write "$n" "$slice"; rj_unlock
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" stage stage=pr
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" pr "number=$pr" "draft=$draft"
  cmd_mark "$n" "$slice" pr
  log_line "$n" "pr: opened #$pr$([ "$draft" = true ] && echo ' (draft)')"
  local res; res="$(cmd_usage collect --repo "$REPO" --issue "$n" --slice "$slice" --pr "$pr" 2>&1 | tail -n 1)"
  log_line "$n" "usage: ${res:-nothing collected}"
  echo "$res"
  ticket_refresh "$n"
}

# merged <n> <slice> <pr> <auto|owner>   (a slice this issue's run never began is refused)
#   = emit merge route= pr=, emit stage=merged, State Stage: merged, a Log line, usage collect --pr.
cmd_merged() {
  local n="${1:-}" slice="${2:-}" pr="${3:-}" route="${4:-}"; n="${n#\#}"; pr="${pr#\#}"
  [ -n "$n" ] && [ -n "$pr" ] && case "$route" in auto|owner) true ;; *) false ;; esac \
    || { echo "usage: merged <n> <slice> <pr> <auto|owner>" >&2; exit 1; }
  slice="$(slice_of "$n" "$slice")"
  known_slice "$n" "$slice" merged
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" merge "route=$route" "pr=$pr"
  cmd_emit "$n" "$slice" "${ROLE:-orchestrator}" stage stage=merged
  rj_lock "$n" "$slice"; rj_load "$n" "$slice"
  rj_stage='"merged"'; rj_stageSince="$(json_str "$(now_utc)")"; rj_outcome='"done"'
  set_state "$n" Stage merged
  rj_write "$n" "$slice"; rj_unlock
  log_line "$n" "merged: #$pr ($route)"
  local res; res="$(cmd_usage collect --repo "$REPO" --issue "$n" --slice "$slice" --pr "$pr" 2>&1 | tail -n 1)"
  log_line "$n" "usage: ${res:-nothing collected}"
  echo "$res"
  ticket_refresh "$n"
}

# ---------- staging files to upload ----------

# A session may only upload files from its working folder (the repo checkout), not from
# <IMPLEMENT_HOME>. Uploads go from a staged copy.
stage_root() {
  if [ -n "${AI_SDLC_STAGING:-}" ]; then printf '%s
' "$AI_SDLC_STAGING"; return; fi
  local top; top="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "stage: run inside the repo, or set AI_SDLC_STAGING" >&2; exit 1; }
  local ex; ex="$(git rev-parse --git-path info/exclude)"
  case "$ex" in /*|?:*) ;; *) ex="$top/$ex" ;; esac
  mkdir -p "$(dirname "$ex")"
  grep -qxF '.claude/ai-sdlc-staging/' "$ex" 2>/dev/null || echo '.claude/ai-sdlc-staging/' >> "$ex"
  printf '%s
' "$top/.claude/ai-sdlc-staging"
}

# The ticket page (reference/ticket-page.md), re-made from the run's files after each bundled
# step when the repo turns it on. Never fatal; one line when the page changed.
ticket_refresh() {
  local n="$1" py res
  py="$(find_python)" || return 0
  res="$("$py" "$skill_dir/scripts/ticket.py" page "$root/$n" --if-enabled 2>/dev/null)" || return 0
  case "$res" in ''|*"(unchanged)") ;; *) echo "ticket page: re-made (publish: run.sh ticket-page $n)" ;; esac
}

cmd_ticket_page() {
  local n="${1:-}" py dest; n="${n#\#}"
  [ -n "$n" ] && [ -f "$root/$n/run.md" ] || { echo "usage: ticket-page <n> [--link <url> <slug> [<version>]]" >&2; exit 1; }
  py="$(find_python)" || { echo "ticket-page: needs Python 3.9+" >&2; exit 1; }
  if [ "${2:-}" = "--link" ]; then
    [ -n "${3:-}" ] && [ -n "${4:-}" ] || { echo "usage: ticket-page <n> --link <url> <slug> [<version>]" >&2; exit 1; }
    "$py" "$skill_dir/scripts/ticket.py" link "$root/$n" --url "$3" --slug "$4" --version "${5:-}"
    cmd_stage --clean "ticket-$n" >/dev/null
    return
  fi
  "$py" "$skill_dir/scripts/ticket.py" page "$root/$n" >/dev/null
  dest="$(cmd_stage "$root/$n/ticket" "ticket-$n")"
  echo "file: $dest/index.html"
  "$py" "$skill_dir/scripts/ticket.py" info "$root/$n"
}

# The plan for approval (reference/ticket-page.md, "The plan for approval"): the ticket page,
# made whatever ticket_page says, once brief.md is a whole plan. Every plan approval ask runs
# this, publishes, records with --link, and asks with the link plan-check prints.
cmd_plan_page() {
  local n="${1:-}" py; n="${n#\#}"
  [ -n "$n" ] && [ -f "$root/$n/run.md" ] || { echo "usage: plan-page <n> [--link <url> <slug> [<version>]]" >&2; exit 1; }
  py="$(find_python)" || { echo "plan-page: needs Python 3.9+" >&2; exit 1; }
  if [ "${2:-}" = "--link" ]; then
    cmd_ticket_page "$@"
    "$py" "$skill_dir/scripts/ticket.py" plan-check "$root/$n"
    return
  fi
  "$py" "$skill_dir/scripts/ticket.py" plan-check "$root/$n" --brief-only >/dev/null || exit 1
  cmd_ticket_page "$n"
}

cmd_plan_check() {
  local n="${1:-}" py; n="${n#\#}"
  [ -n "$n" ] && [ -d "$root/$n" ] || { echo "usage: plan-check <n>" >&2; exit 1; }
  py="$(find_python)" || { echo "plan-check: needs Python 3.9+" >&2; exit 1; }
  "$py" "$skill_dir/scripts/ticket.py" plan-check "$root/$n"
}

cmd_stage() {
  local clean=0
  [ "${1:-}" = "--clean" ] && { clean=1; shift; }
  local src name dest
  if [ "$clean" = 1 ]; then name="${1:-}"; else src="${1:-}"; name="${2:-}"; fi
  [[ "$name" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "usage: stage <dir> <name> | stage --clean <name>  (name: letters, digits, . _ -)" >&2; exit 1; }
  dest="$(stage_root)/$name"
  rm -rf -- "$dest"
  if [ "$clean" = 1 ]; then echo "removed $dest"; return; fi
  [ -d "$src" ] || { echo "stage: no such folder: $src" >&2; exit 1; }
  mkdir -p "$dest"
  cp -R "$src"/. "$dest"/
  out "$dest"
}

sub="${1:-}"; shift || true
case "$sub" in
  root)           cmd_root ;;
  issue)          cmd_issue "${1:-}" "${2:-}" ;;
  context-status) cmd_context_status ;;
  mark)           cmd_mark "$@" ;;
  usage)          cmd_usage "$@" ;;
  director-session) cmd_director_session "$@" ;;
  begin)          cmd_begin "$@" ;;
  checks)         cmd_checks "$@" ;;
  pr-opened)      cmd_pr_opened "$@" ;;
  merged)         cmd_merged "$@" ;;
  emit)           cmd_emit "$@" ;;
  decision)       cmd_decision "$@" ;;
  park)           cmd_park "$@" ;;
  unpark)         cmd_unpark "$@" ;;
  scan)           cmd_scan "$@" ;;
  baseline)       cmd_baseline "$@" ;;
  lane-end)       cmd_lane_end "$@" ;;
  set)            cmd_set "$@" ;;
  manifest)       cmd_manifest "$@" ;;
  stage)          cmd_stage "$@" ;;
  ticket-page)    cmd_ticket_page "$@" ;;
  plan-page)      cmd_plan_page "$@" ;;
  plan-check)     cmd_plan_check "$@" ;;
  *) echo "usage: REPO=<owner/name> run.sh {root|issue <n>|context-status|mark <n> <slice> <stage>|usage <collect|backfill|report|rollup|director|context|audit|enrich> ...|director-session [goal]|begin ...|checks ...|pr-opened ...|merged ...|emit ...|decision ...|park ...|unpark ...|scan ...|baseline ...|lane-end ...|set ...|manifest --all|stage ...|ticket-page <n> ...|plan-page <n> ...|plan-check <n>}" >&2; exit 1 ;;
esac
