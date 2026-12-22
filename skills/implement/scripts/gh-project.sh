#!/usr/bin/env bash
# gh-project.sh — thin wrapper over `gh` for a repo's Projects-v2 board.
# Resolves human-friendly names (Status/Size/Area/Iteration + option names) to the
# field/option ids that `gh project item-edit` requires.
#
# Needs only `gh` (it uses gh's built-in --jq; no separate jq install).
#
# Usage:
#   gh-project.sh discover                       # list the owner's projects (only when PROJECT_NUMBER is unknown)
#   gh-project.sh fields                         # refresh and print the field/option id map
#   gh-project.sh add <issue-url>                # add an issue to the board, print the item id
#   gh-project.sh item-for-issue <issue#>        # print the board item id for an issue (REPO required)
#   gh-project.sh set <item-id> <field> <value>  # set a field by NAME; for an iteration field,
#                                                # <value> is a title or @current
#
# Required env: OWNER, and PROJECT_NUMBER for every command except `discover`.
# There are NO defaults — an owner can have several projects, and silently picking one is
# exactly the cross-repo leak this script must never cause. Pass both from the repo's own
# .claude/implement.config.json.
#
# Optional env: CACHE — a file path. The field map (ids only, no content) is written there
# by `fields` and reused by `set`, so a run looks the board up once instead of on every
# mutation. The skill points it at <run root>/board.tsv. Delete it (or run `fields`)
# if a mutation says a field or option is missing.
set -euo pipefail

command -v gh >/dev/null 2>&1 || { echo "error: 'gh' not found on PATH" >&2; exit 1; }

require_owner() {
  [ -n "${OWNER:-}" ] || { echo "error: OWNER is required (no default); pass it from implement.config.json" >&2; exit 1; }
}
require_project_number() {
  require_owner
  [ -n "${PROJECT_NUMBER:-}" ] || { echo "error: PROJECT_NUMBER is required (no default); pass it from implement.config.json" >&2; exit 1; }
}

# The map, one row per line, tab separated:
#   PROJECT  <node id>
#   FIELD    <field name>  <type>  <field id>  <option name>  <option id>
# (an iteration field has one row per iteration; a plain field has empty option columns)
build_map() {
  local nid
  nid="$(gh project view "$PROJECT_NUMBER" --owner "$OWNER" --format json --jq '.id')"
  printf 'PROJECT\t%s\n' "$nid"
  gh project field-list "$PROJECT_NUMBER" --owner "$OWNER" --format json --limit 100 --jq '
    .fields[] | . as $f |
    if ((.options // []) | length) > 0
    then .options[] | ["FIELD", $f.name, $f.type, $f.id, .name, .id] | @tsv
    else ["FIELD", $f.name, $f.type, $f.id, "", ""] | @tsv end'
  # field-list does not return iterations; fetch them per iteration field.
  local fid
  for fid in $(gh project field-list "$PROJECT_NUMBER" --owner "$OWNER" --format json --limit 100 \
                 --jq '.fields[] | select(.type == "ProjectV2IterationField") | .id'); do
    gh api graphql -f id="$fid" -f query='
      query($id: ID!) { node(id: $id) { ... on ProjectV2IterationField {
        name configuration { iterations { id title startDate duration } } } } }' \
      --jq '.data.node as $n | $n.configuration.iterations[] |
        ["ITER", $n.name, "'"$fid"'", (.startDate + "T00:00:00Z" | fromdate | tostring),
         ((.startDate + "T00:00:00Z" | fromdate) + .duration * 86400 | tostring), .title, .id] | @tsv'
  done
}

map() {
  if [ -n "${CACHE:-}" ] && [ -s "$CACHE" ]; then cat "$CACHE"; return; fi
  if [ -n "${CACHE:-}" ]; then
    mkdir -p "$(dirname "$CACHE")"
    build_map | tee "$CACHE"
  else
    build_map
  fi
}

lc() { tr '[:upper:]' '[:lower:]'; }

cmd_discover() {
  require_owner
  gh project list --owner "$OWNER" --format json --jq '.projects[] | "#\(.number)\t\(.title)"'
  echo "note: if there is more than one, ask the user which belongs to this repo; never guess." >&2
}

cmd_fields() {
  require_project_number
  if [ -n "${CACHE:-}" ]; then rm -f "$CACHE"; fi
  map | awk -F'\t' -v now="$(date -u +%s)" '
    $1=="PROJECT" { print "project node id: " $2; next }
    $1=="FIELD" && $5=="" { print "FIELD  " $2 "  [" $3 "]  id=" $4; next }
    $1=="FIELD" { if ($2 != last) print "FIELD  " $2 "  [" $3 "]  id=" $4; last=$2; print "    option  " $5 "  id=" $6; next }
    $1=="ITER"  { print "    iteration (" $2 ")  " $6 "  id=" $7 "  " ($4 <= now && now < $5 ? "(@current)" : "") }'
}

cmd_add() {
  require_project_number
  [ -n "${1:-}" ] || { echo "usage: add <issue-url>" >&2; exit 1; }
  gh project item-add "$PROJECT_NUMBER" --owner "$OWNER" --url "$1" --format json --jq '.id'
}

# One small GraphQL query on the issue itself, instead of listing the whole board.
cmd_item_for_issue() {
  require_project_number
  [ -n "${REPO:-}" ] || { echo "error: REPO (owner/name) is required for item-for-issue" >&2; exit 1; }
  local n="${1:-}"; n="${n#\#}"
  [ -n "$n" ] || { echo "usage: item-for-issue <issue#>" >&2; exit 1; }
  gh api graphql -F n="$n" -f owner="${REPO%%/*}" -f name="${REPO#*/}" -f query='
    query($owner: String!, $name: String!, $n: Int!) { repository(owner: $owner, name: $name) {
      issue(number: $n) { projectItems(first: 20) { nodes { id project { number } } } } } }' \
    --jq ".data.repository.issue.projectItems.nodes[] | select(.project.number == $PROJECT_NUMBER) | .id"
}

cmd_set() {
  require_project_number
  local item="${1:-}" field="${2:-}" value="${3:-}"
  [ -n "$item" ] && [ -n "$field" ] && [ -n "$value" ] || { echo "usage: set <item-id> <field> <value>" >&2; exit 1; }
  local m nid lfield lvalue row ftype fid
  m="$(map)"
  nid="$(printf '%s\n' "$m" | awk -F'\t' '$1=="PROJECT"{print $2; exit}')"
  lfield="$(printf '%s' "$field" | lc)"; lvalue="$(printf '%s' "$value" | lc)"
  row="$(printf '%s\n' "$m" | awk -F'\t' -v f="$lfield" '$1=="FIELD" && tolower($2)==f {print; exit}')"
  [ -n "$row" ] || { echo "error: no field '$field' on project #$PROJECT_NUMBER (owner $OWNER); run: gh-project.sh fields" >&2; exit 1; }
  ftype="$(printf '%s' "$row" | cut -f3)"; fid="$(printf '%s' "$row" | cut -f4)"

  case "$ftype" in
    *SingleSelect*)
      local opt
      # exact (case-insensitive) match only: a prefix match could pick the wrong option
      opt="$(printf '%s\n' "$m" | awk -F'\t' -v f="$lfield" -v v="$lvalue" '$1=="FIELD" && tolower($2)==f && tolower($5)==v {print $6; exit}')"
      [ -n "$opt" ] || { echo "error: no option '$value' on '$field'. Options:" >&2
        printf '%s\n' "$m" | awk -F'\t' -v f="$lfield" '$1=="FIELD" && tolower($2)==f {print "  " $5}' >&2; exit 1; }
      gh project item-edit --id "$item" --project-id "$nid" --field-id "$fid" --single-select-option-id "$opt" >/dev/null ;;
    *Iteration*)
      local it now
      it="$(printf '%s\n' "$m" | awk -F'\t' -v f="$lfield" -v v="$lvalue" '$1=="ITER" && tolower($2)==f && tolower($6)==v {print $7; exit}')"
      if [ -z "$it" ] && [ "$lvalue" = "@current" ]; then
        now="$(date -u +%s)"
        it="$(printf '%s\n' "$m" | awk -F'\t' -v f="$lfield" -v t="$now" '$1=="ITER" && tolower($2)==f && $4<=t && t<$5 {print $7; exit}')"
      fi
      [ -n "$it" ] || { echo "error: no iteration '$value' on '$field'. Iterations:" >&2
        printf '%s\n' "$m" | awk -F'\t' -v f="$lfield" '$1=="ITER" && tolower($2)==f {print "  " $6}' >&2; exit 1; }
      gh project item-edit --id "$item" --project-id "$nid" --field-id "$fid" --iteration-id "$it" >/dev/null ;;
    *Number*)
      gh project item-edit --id "$item" --project-id "$nid" --field-id "$fid" --number "$value" >/dev/null ;;
    *)
      gh project item-edit --id "$item" --project-id "$nid" --field-id "$fid" --text "$value" >/dev/null ;;
  esac
  echo "set $field = $value on $item (project #$PROJECT_NUMBER, owner $OWNER)"
}

sub="${1:-}"; shift || true
case "$sub" in
  discover)       cmd_discover ;;
  fields)         cmd_fields ;;
  add)            cmd_add "${1:-}" ;;
  item-for-issue) cmd_item_for_issue "${1:-}" ;;
  set)            cmd_set "${1:-}" "${2:-}" "${3:-}" ;;
  *) echo "usage: OWNER=<owner> PROJECT_NUMBER=<n> [CACHE=<file>] gh-project.sh {discover|fields|add|item-for-issue|set}" >&2; exit 1 ;;
esac
