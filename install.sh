#!/usr/bin/env bash
# Add the quality gate to a repository: writes .github/workflows/quality-gate.yml. Nothing else.
#
# Usage, from inside the project folder (no download needed, the workflow is inside this file):
#   bash install.sh                 shadow mode: findings are reported, nothing is blocked
#   bash install.sh --enforce       Block findings fail the PR check
#   bash install.sh --no-ai         no AI review (no API key needed)
#   bash install.sh --branch dev    PRs into `dev` instead of the default branch
set -euo pipefail

GATE="stasshy/quality-gate/.github/workflows/gate.yml@v1"
FILE=".github/workflows/quality-gate.yml"
ENFORCE=false
AI=true
BRANCH=""

while [ $# -gt 0 ]; do
  case "$1" in
    --enforce) ENFORCE=true ;;
    --no-ai) AI=false ;;
    --branch) BRANCH="${2:?--branch needs a name}"; shift ;;
    *) echo "Unknown option: $1 (use --enforce, --no-ai or --branch NAME)" >&2; exit 2 ;;
  esac
  shift
done

root="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "Run this inside your project's git folder." >&2; exit 1; }
cd "$root"

if [ -z "$BRANCH" ]; then
  BRANCH="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null | sed 's|^origin/||')" || true
  [ -n "$BRANCH" ] || BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null)"
  [ -n "$BRANCH" ] && [ "$BRANCH" != "HEAD" ] || BRANCH="main"
fi

mkdir -p .github/workflows
cat > "$FILE" <<EOF
# Quality gate: every check lives in the shared gate (https://github.com/stasshy/quality-gate).
name: Quality gate

on:
  pull_request:
    branches: [$BRANCH]
    types: [opened, synchronize, reopened, labeled, unlabeled, ready_for_review]
  issue_comment:          # type /review, /improve, /describe or /ask on a PR
    types: [created]

permissions:
  contents: read
  pull-requests: write
  issues: write

concurrency:
  group: quality-gate-\${{ github.event_name }}-\${{ github.event.pull_request.number || github.event.issue.number }}
  cancel-in-progress: true

jobs:
  gate:
    uses: $GATE
    with:
      gate-ref: v1
EOF
if [ "$AI" = true ]; then
  # shellcheck disable=SC2016  # ${{ }} is GitHub syntax and must stay literal
  printf '    secrets:\n      AI_API_KEY: ${{ secrets.GEMINI_KEY }}\n' >> "$FILE"
else
  printf '      ai-review: false\n' >> "$FILE"
fi
echo "Created $FILE (PRs into '$BRANCH')"

if [ "$ENFORCE" = true ]; then
  if [ -f quality-gate.yml ] && grep -q '^enforce:' quality-gate.yml; then
    sed -i.bak 's/^enforce:.*/enforce: true/' quality-gate.yml && rm -f quality-gate.yml.bak
  else
    printf 'enforce: true\n' >> quality-gate.yml
  fi
  echo "Created quality-gate.yml with enforce: true (Block findings fail the PR)"
fi

slug="$(git remote get-url origin 2>/dev/null | sed -E 's#(git@github\.com:|https://github\.com/)##; s#\.git$##')" || true
case "$slug" in */*) settings="https://github.com/$slug/settings" ;; *) settings="your repo's Settings" ;; esac
echo
echo "On GitHub, once:"
[ "$AI" = true ] && echo "  - add the secret GEMINI_KEY: $settings/secrets/actions"
echo "  - Actions > General > Workflow permissions > Read and write: $settings/actions"
