#!/usr/bin/env bash
# Install the quality gate in the current repository.
#
#   curl -fsSL https://raw.githubusercontent.com/stasshy/quality-gate/v1/install.sh | bash
#
# What it does:
#   1. writes .github/workflows/quality-gate.yml (calls the shared gate; nothing else is copied)
#   2. if the GitHub CLI (gh) is installed and logged in: saves your AI key as the GEMINI_KEY secret and
#      lets workflows comment on PRs; otherwise prints the two settings links to do it by hand
#   3. prints the commands to commit and open your first PR
#
# Options (pass after `bash -s --` when piping, e.g. `| bash -s -- --enforce`):
#   --enforce        block merges on Block findings right away (default: shadow mode, report only)
#   --branch NAME    branch that PRs target (default: the repository's default branch)
#   --no-ai          skip the AI review (no key needed)
#   --yes            do not ask questions (skip the secret prompt)
set -euo pipefail

GATE_REPO="stasshy/quality-gate"
GATE_REF="v1"
WORKFLOW=".github/workflows/quality-gate.yml"
ENFORCE=false
BRANCH=""
AI=true
ASK=true

while [ $# -gt 0 ]; do
  case "$1" in
    --enforce) ENFORCE=true ;;
    --branch) BRANCH="${2:?--branch needs a name}"; shift ;;
    --no-ai) AI=false ;;
    --yes|-y) ASK=false ;;
    -h|--help) sed -n '2,18p' "$0" 2>/dev/null || true; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
ok() { printf '  \033[32m✓\033[0m %s\n' "$*"; }
todo() { printf '  \033[33m→\033[0m %s\n' "$*"; }

# ---------------------------------------------------------------- checks
if ! root="$(git rev-parse --show-toplevel 2>/dev/null)"; then
  echo "Run this inside a git repository (the project that should get the quality gate)." >&2
  exit 1
fi
cd "$root"

if [ -z "$BRANCH" ]; then
  BRANCH="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null | sed 's|^origin/||')" || true
  [ -z "$BRANCH" ] && BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)"
  [ "$BRANCH" = "HEAD" ] && BRANCH="main"
fi

remote="$(git remote get-url origin 2>/dev/null || true)"
slug="$(printf '%s' "$remote" | sed -E 's#(git@github\.com:|https://github\.com/)##; s#\.git$##')"
case "$slug" in */*) ;; *) slug="" ;; esac

bold "Installing the quality gate in $(basename "$root")  (PRs into '$BRANCH')"

# ---------------------------------------------------------------- 1. workflow file
mkdir -p .github/workflows
if [ -f "$WORKFLOW" ]; then
  cp "$WORKFLOW" "$WORKFLOW.bak"
  todo "$WORKFLOW existed; the old version is saved as $WORKFLOW.bak"
fi
if [ "$AI" = true ]; then
  secrets_block="    secrets:
      AI_API_KEY: \${{ secrets.GEMINI_KEY }}"
  ai_input=""
else
  secrets_block=""
  ai_input="      ai-review: false"
fi
cat > "$WORKFLOW" <<EOF
# Quality gate: every check lives in the shared gate (https://github.com/$GATE_REPO).
# Tune rules in an optional quality-gate.yml at the repo root.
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
    uses: $GATE_REPO/.github/workflows/gate.yml@$GATE_REF
    with:
      gate-ref: $GATE_REF
EOF
[ -n "$ai_input" ] && printf '%s\n' "$ai_input" >> "$WORKFLOW"
[ -n "$secrets_block" ] && printf '%s\n' "$secrets_block" >> "$WORKFLOW"
ok "wrote $WORKFLOW"

if [ "$ENFORCE" = true ]; then
  if [ -f quality-gate.yml ] && grep -q '^enforce:' quality-gate.yml; then
    sed -i.tmp 's/^enforce:.*/enforce: true/' quality-gate.yml && rm -f quality-gate.yml.tmp
  else
    printf '# Quality gate settings (defaults: https://github.com/%s/blob/%s/defaults/quality-gate.yml)\nenforce: true\n' \
      "$GATE_REPO" "$GATE_REF" >> quality-gate.yml
  fi
  ok "quality-gate.yml: enforce: true (Block findings fail the check)"
else
  ok "shadow mode: findings are reported, nothing is blocked (re-run with --enforce to block)"
fi

# ---------------------------------------------------------------- 2. repository settings
manual_secret=true
manual_perms=true
if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1 && [ -n "$slug" ]; then
  if gh api -X PUT "repos/$slug/actions/permissions/workflow" -f default_workflow_permissions=write \
       >/dev/null 2>&1; then
    ok "workflows can comment on PRs (read and write permissions)"
    manual_perms=false
  fi
  if [ "$AI" = true ]; then
    if gh secret list --repo "$slug" 2>/dev/null | grep -q '^GEMINI_KEY'; then
      ok "secret GEMINI_KEY already exists"
      manual_secret=false
    elif [ "$ASK" = true ] && [ -r /dev/tty ]; then
      printf '  Paste your Gemini API key (https://aistudio.google.com/apikey), or press Enter to skip: '
      IFS= read -rs key < /dev/tty || key=""
      echo
      if [ -n "$key" ]; then
        printf '%s' "$key" | gh secret set GEMINI_KEY --repo "$slug" >/dev/null && ok "saved secret GEMINI_KEY" \
          && manual_secret=false
      fi
      unset key
    fi
  else
    manual_secret=false
  fi
else
  [ "$AI" = true ] || manual_secret=false
fi

settings="https://github.com/${slug:-OWNER/REPO}/settings"
if [ "$manual_secret" = true ] || [ "$manual_perms" = true ]; then
  echo
  bold "Two clicks left on GitHub:"
  [ "$manual_secret" = true ] && todo "Add the secret GEMINI_KEY (your AI key): $settings/secrets/actions/new"
  [ "$manual_perms" = true ] && todo "Workflow permissions -> Read and write -> Save: $settings/actions"
fi

# ---------------------------------------------------------------- 3. next steps
echo
bold "Done. Commit it and open a PR:"
echo "  git checkout -b add-quality-gate"
echo "  git add $WORKFLOW $( [ -f quality-gate.yml ] && echo quality-gate.yml )"
echo "  git commit -m 'Add the quality gate' && git push -u origin add-quality-gate"
echo
echo "The PR will show the gate's checks, inline comments and a summary."
echo "Rules and how to tune them: https://github.com/$GATE_REPO#readme"
