#!/usr/bin/env bash
# graph.sh — the dependency graph of a goal's tickets: the one rule every skill uses (implement
# skill's reference/ready.md, "How structure is read"). It reads all three ways a repo may
# record structure, and merges them:
#   lines in the issue body   Part of: #<epic>        Depends on: #a, #b | none
#                             (every #number on the Depends line counts; prose after them is fine)
#   GitHub sub-issues         an epic's sub-issues are its children
#   GitHub "blocked by"       an issue's blocked-by issues are its dependencies
#
#   graph.sh --epic 120 [--epic 135 ...] [--ignore 122:98 ...] [--no-native]
#   graph.sh --issues 121,122,123        [--ignore 122:98 ...] [--no-native]
#
#   --ignore I:D   drop the dependency of issue I on D (a link the owner overruled for this
#                  goal; goals.yaml ignore_dependencies)
#   --no-native    lines only: skip the sub-issue and blocked-by lookups (faster, offline-ish)
#
# Prints TSV, one ticket a line, sorted for dispatch (ready first, longest tail first):
#   number  state  status  tail  part_of  depends_on  labels  title  source
# status: done | ready | blocked:#a,#b (open dependencies) | epic
# tail:   how many open tickets wait on this one, transitively (the critical path runs
#         through the largest tails)
# source: where its structure came from: lines, sub-issue, blocked-by (comma-separated), or
#         prose-only when its body names other issues but has no Part of / Depends on line
#         (a candidate for adding the links)
#
# Needs REPO=<owner/name> and gh (its built-in --jq; no separate jq). Reads up to
# GRAPH_LIMIT issues (default 1000), open and closed.
set -euo pipefail

[ -n "${REPO:-}" ] || { echo "error: REPO (owner/name) is required" >&2; exit 1; }
epics=() issues=() ignores=() native=1
while [ $# -gt 0 ]; do
  case "$1" in
    --epic) shift; epics+=("${1#\#}") ;;
    --issues) shift; IFS=',' read -r -a more <<<"${1//#/}"; issues+=("${more[@]}") ;;
    --ignore) shift; ignores+=("${1//#/}") ;;
    --no-native) native=0 ;;
    *) echo "usage: graph.sh --epic <n> [--epic <n> ...] | --issues <n,n,...>  [--ignore I:D ...] [--no-native]" >&2; exit 1 ;;
  esac
  shift
done
[ "${#epics[@]}" -gt 0 ] || [ "${#issues[@]}" -gt 0 ] || { echo "graph.sh: give --epic or --issues" >&2; exit 1; }
for n in "${epics[@]}" "${issues[@]}"; do [[ "$n" =~ ^[0-9]+$ ]] || { echo "graph.sh: not an issue number: $n" >&2; exit 1; }; done
for p in "${ignores[@]}"; do [[ "$p" =~ ^[0-9]+:[0-9]+$ ]] || { echo "graph.sh: --ignore takes ISSUE:DEPENDENCY, got $p" >&2; exit 1; }; done

join() { local IFS=,; echo "$*"; }

# GitHub's own links (skipped with --no-native). Failures (an API the repo or gh lacks) are
# treated as "no links".
subp="{}" extra="{}"
if [ "$native" = 1 ]; then
  pairs=()
  for e in "${epics[@]}"; do
    for c in $(gh api "repos/$REPO/issues/$e/sub_issues" --paginate --jq '.[].number' 2>/dev/null || true); do
      [[ "$c" =~ ^[0-9]+$ ]] && pairs+=("\"$c\":$e") && issues+=("$c")
    done
  done
  [ "${#pairs[@]}" -eq 0 ] || subp="{$(join "${pairs[@]}")}"
fi

E="[$(join "${epics[@]}")]"; I="[$(join "${issues[@]}")]"
IG="[$(for p in "${ignores[@]}"; do printf '[%s,%s],' "${p%%:*}" "${p#*:}"; done | sed 's/,$//')]"

membership() {  # the issue numbers in the set, from the body lines and the sub-issues found
  gh issue list --repo "$REPO" --state all --limit "${GRAPH_LIMIT:-1000}" --json number,body --jq "
    def parent: ((.body // \"\") | capture(\"(?m)^Part of:\\\\s*#(?<p>[0-9]+)\").p // null) | if . == null then null else tonumber end;
    ${E} as \$epics | ${I} as \$only
    | .[] | . as \$x | (parent) as \$p
    | select((\$only | index(\$x.number)) or (\$p != null and (\$epics | index(\$p))) or (\$epics | index(\$x.number)))
    | .number"
}

if [ "$native" = 1 ]; then
  deps=()
  for n in $(membership); do
    b="$(gh api "repos/$REPO/issues/$n/dependencies/blocked_by" --paginate --jq '[.[].number] | join(",")' 2>/dev/null | tr '\n' ',' | sed 's/,$//; s/,,*/,/g' || true)"
    [ -n "$b" ] && deps+=("\"$n\":[$b]")
  done
  [ "${#deps[@]}" -eq 0 ] || extra="{$(join "${deps[@]}")}"
fi

read -r -d '' program <<JQ || true
def linedeps: [(.body // "") | capture("(?m)^Depends on:(?<d>[^\\\\r\\\\n]*)").d // "" | scan("#([0-9]+)")[0] | tonumber];
def lineparent: ((.body // "") | capture("(?m)^Part of:\\\\s*#(?<p>[0-9]+)").p // null) | if . == null then null else tonumber end;
def haslines: ((.body // "") | test("(?m)^(Part of|Depends on):"));
def mentions: ((.body // "") | test("#[0-9]+"));
${E} as \$epics | ${I} as \$only | ${subp} as \$subp | ${extra} as \$extra | ${IG} as \$ign
| [ .[] | . as \$r | (\$r.number | tostring) as \$k
    | (\$extra[\$k] // []) as \$bb
    | (lineparent // \$subp[\$k]) as \$p
    | {n: \$r.number, s: \$r.state, t: \$r.title, p: \$p, l: [\$r.labels[].name],
       d: ((linedeps + \$bb) | unique | map(. as \$dd | select(([\$r.number, \$dd] as \$pair | \$ign | index([\$pair])) | not))),
       src: ([ (if haslines then "lines" else empty end), (if \$subp[\$k] then "sub-issue" else empty end),
               (if (\$bb | length) > 0 then "blocked-by" else empty end) ]
             | if length == 0 then (if (\$r | mentions) then ["prose-only"] else [] end) else . end | join(","))} ] as \$all
| (\$all | map({key: (.n | tostring), value: .}) | from_entries) as \$by
| [ \$all[] | . as \$x | select( (\$only | index(\$x.n)) or (\$x.p != null and (\$epics | index(\$x.p))) or (\$epics | index(\$x.n)) ) ] as \$set
| def tail(\$n; \$k): if \$k > 50 then 0 else
    ([ \$set[] | select(.s == "OPEN" and (.d | index(\$n))) | 1 + tail(.n; \$k + 1) ] | max // 0) end;
  \$set[]
| . as \$i
| ([ \$i.d[] | select((\$by[tostring] // {s: "OPEN"}).s == "OPEN") ]) as \$open
| [ \$i.n, \$i.s,
    (if (\$epics | index(\$i.n)) then "epic"
     elif \$i.s != "OPEN" then "done"
     elif (\$open | length) == 0 then "ready"
     else "blocked:" + (\$open | map("#" + tostring) | join(",")) end),
    tail(\$i.n; 0), (\$i.p // ""), (\$i.d | map("#" + tostring) | join(",")), (\$i.l | join(",")), \$i.t, \$i.src ]
| @tsv
JQ

printf 'number\tstate\tstatus\ttail\tpart_of\tdepends_on\tlabels\ttitle\tsource\n'
gh issue list --repo "$REPO" --state all --limit "${GRAPH_LIMIT:-1000}" \
  --json number,state,title,body,labels --jq "$program" \
| awk -F'\t' '{ r = ($3 == "ready") ? 0 : ($3 ~ /^blocked/) ? 1 : ($3 == "epic") ? 3 : 2; printf "%d\t%06d\t%s\n", r, 999999 - $4, $0 }' \
| sort -t$'\t' -k1,1n -k2,2 | cut -f3-
