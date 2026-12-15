#!/usr/bin/env bash
# Shared bash helpers for the gate's steps (no tool logic here). Sourced as:  . "$QG_HOME/scripts/gate-lib.sh"
#
# Every tool scans the whole repository once and saves its raw output. The same output feeds:
#   - comment_on_pr: review comments on the PR, keeping only findings on changed lines, and
#   - debt_*:        the technical-debt count, which keeps every finding everywhere.
# A debt row is one finding:  <job> TAB <tool>/<rule> TAB <file>
# Rows go to $QG_TMP/debt/<area>.tsv; the summary step adds them up and compares with main's saved report.
# Temporary files live outside the checkout ($QG_TMP), so no tool scans them.

QG_TMP="${QG_TMP:-${RUNNER_TEMP:-/tmp}/qg}"
DEBT_FILE="$QG_TMP/debt/${DEBT_JOB:-other}.tsv"
mkdir -p "$QG_TMP/debt"

# A blocking group found something: record it (the summary decides whether the PR is blocked).
mark_blocked() {
  echo "${DEBT_JOB:-other}	$1" >> "$QG_TMP/blocked.tsv"
  echo "::warning title=Block findings (${DEBT_JOB:-other})::$1: see the review comments."
}

# reviewdog with the gate's settings. Does nothing outside pull requests (pushes only count debt).
# The step's block/warn group is chosen with -fail-level (error = block group, none = warn group).
comment_on_pr() {
  [ "${IS_PR:-false}" = true ] || { cat > /dev/null; return 0; }
  local diff=()
  [ -n "${QG_DIFF_CMD:-}" ] && diff=(-diff="$QG_DIFF_CMD")    # local test runs only
  reviewdog -reporter="${QG_REPORTER:-github-pr-review}" -filter-mode=added "${diff[@]}" "$@"
}

_debt_rows() {  # stdin: "rule TAB file" lines; $1 = tool
  local root="${PWD}/"
  awk -F'\t' -v job="${DEBT_JOB:?set DEBT_JOB}" -v tool="$1" -v root="$root" 'NF {
      gsub(/ /, "-", $1); file = $2; sub("^file://", "", file); if (index(file, root) == 1) file = substr(file, length(root) + 1)
      sub("^\\./", "", file); print job "\t" tool "/" $1 "\t" file }' >> "$DEBT_FILE"
}

# Reviewdog JSON (ruff, ESLint):  debt_rdjson TOOL FILE
debt_rdjson() {
  [ -s "$2" ] || return 0
  jq -r '.diagnostics[]? | [(.code.value // "unknown"), .location.path] | @tsv' "$2" | _debt_rows "$1"
}

# SARIF (Semgrep, gitleaks, jscpd, CodeQL):  debt_sarif TOOL FILE
debt_sarif() {
  [ -s "$2" ] || return 0
  jq -r '.runs[]?.results[]? | [(.ruleId // "unknown" | sub("^.*configs\\."; "")),
                                 (.locations[0].physicalLocation.artifactLocation.uri // "-")] | @tsv' "$2" \
    | _debt_rows "$1"
}

# Text output:  debt_text TOOL SED_EXPRESSION FILE   (the sed expression prints "rule TAB file")
debt_text() {
  [ -s "$3" ] || return 0
  sed -nE "$2" "$3" | _debt_rows "$1"
}

# Markdown report.  debt_report CURRENT_ROWS [BASELINE_ROWS]   prints the report, sets DEBT_DELTA.
# Jobs that did not run in this PR keep main's rows (their code did not change).
debt_report() {
  local current="$1" baseline="${2:-}" merged
  merged=$(mktemp)
  if [ -s "$baseline" ]; then
    local ran
    ran=$(cut -f1 "$current" | sort -u | paste -sd'|' -)
    { grep -Ev "^(${ran:-__none__})"$'\t' "$baseline" || true; cat "$current"; } > "$merged"
  else
    cp "$current" "$merged"
  fi
  local now_total base_total
  now_total=$(wc -l < "$merged" | tr -d ' ')
  if [ -s "$baseline" ]; then
    base_total=$(wc -l < "$baseline" | tr -d ' ')
    DEBT_DELTA=$((now_total - base_total))
    echo "### Technical debt (whole repository)"
    echo
    echo "| Area | main | this PR | change |"
    echo "| --- | ---: | ---: | ---: |"
    join -t$'\t' -a1 -a2 -e0 -o0,1.2,2.2 \
        <(cut -f1 "$baseline" | sort | uniq -c | awk '{print $2 "\t" $1}') \
        <(cut -f1 "$merged" | sort | uniq -c | awk '{print $2 "\t" $1}') \
      | awk -F'\t' '{d = $3 - $2; printf "| %s | %d | %d | %s%d |\n", $1, $2, $3, (d > 0 ? "+" : ""), d}'
    printf '| **Total** | **%d** | **%d** | **%s%d** |\n' "$base_total" "$now_total" \
      "$([ "$DEBT_DELTA" -gt 0 ] && echo +)" "$DEBT_DELTA"
    local grew
    grew=$(join -t$'\t' -a2 -e0 -o0,1.2,2.2 \
        <(cut -f2 "$baseline" | sort | uniq -c | awk '{print $2 "\t" $1}') \
        <(cut -f2 "$merged" | sort | uniq -c | awk '{print $2 "\t" $1}') \
      | awk -F'\t' '$3 > $2 {print $3 - $2 "\t" $1}' | sort -rn | head -10 \
      | awk -F'\t' '{printf "%s`%s` +%d", (NR > 1 ? ", " : ""), $2, $1}')
    echo
    if [ -n "$grew" ]; then echo "Rules that grew: $grew"; else echo "No rule grew."; fi
  else
    DEBT_DELTA=0
    echo "### Technical debt (whole repository)"
    echo
    echo "**$now_total** findings in total. No saved report from the main branch yet, so there is no comparison:"
    echo "the first push to main creates one (the caller workflow needs the \`push\` trigger)."
  fi
  rm -f "$merged"
}

# Full report for a push to main: totals per area, top rules, top files.  debt_main_report ROWS
debt_main_report() {
  local rows="$1"
  echo "## Technical debt on $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)"
  echo
  echo "**$(wc -l < "$rows" | tr -d ' ')** findings in the whole repository ($(git rev-parse --short HEAD 2>/dev/null))."
  echo
  echo "| Area | Findings |"
  echo "| --- | ---: |"
  cut -f1 "$rows" | sort | uniq -c | sort -rn | awk '{printf "| %s | %d |\n", $2, $1}'
  echo
  echo "Top rules: $(cut -f2 "$rows" | sort | uniq -c | sort -rn | head -10 | awk '{printf "%s`%s` %d", (NR > 1 ? ", " : ""), $2, $1}')"
  echo
  echo "Top files: $(cut -f3 "$rows" | grep -v '^-$' | sort | uniq -c | sort -rn | head -10 | awk '{printf "%s`%s` %d", (NR > 1 ? ", " : ""), $2, $1}')"
}
