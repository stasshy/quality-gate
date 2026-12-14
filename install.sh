#!/usr/bin/env bash
# Add the quality gate to a repository: writes .github/workflows/quality-gate.yml and, if you give it,
# stores your Google Gemini API key as the repository secret GEMINI_KEY (for the AI review).
#
# Usage, from inside the project folder (no download needed, the workflow is inside this file):
#   bash install.sh --key           asks for the Gemini API key (hidden) and stores it as GEMINI_KEY
#   bash install.sh --key AIza...   same, key given on the command line (it stays in your shell history)
#   bash install.sh                 only the workflow file; add the key on GitHub yourself later
#   bash install.sh --enforce       Block findings fail the PR check (default: shadow mode, report only)
#   bash install.sh --no-ai         no AI review, no key needed
#   bash install.sh --branch dev    PRs into `dev` instead of the default branch
#
# Getting a Gemini API key (free tier available):
#   1. Open https://aistudio.google.com/apikey and sign in with a Google account.
#   2. Click "Create API key" (choose or create a Google Cloud project if asked).
#   3. Copy the key (it starts with "AIza"). The free tier allows a few requests per minute;
#      add billing in Google AI Studio if AI reviews often hit the limit.
#
# Storing the key needs the GitHub CLI (https://cli.github.com), logged in with `gh auth login`.
# Without it the script prints the link where you paste the key yourself. The key is never written to a file.
set -euo pipefail

GATE="stasshy/quality-gate/.github/workflows/gate.yml@v1"
FILE=".github/workflows/quality-gate.yml"
KEY_URL="https://aistudio.google.com/apikey"
ENFORCE=false
AI=true
BRANCH=""
WANT_KEY=false
KEY=""

while [ $# -gt 0 ]; do
  case "$1" in
    --key)
      WANT_KEY=true
      if [ $# -gt 1 ] && [ "${2#--}" = "$2" ]; then KEY="$2"; shift; fi ;;
    --enforce) ENFORCE=true ;;
    --no-ai) AI=false ;;
    --branch) BRANCH="${2:?--branch needs a name}"; shift ;;
    -h|--help) sed -n '2,24p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (use --key, --enforce, --no-ai, --branch NAME or --help)" >&2; exit 2 ;;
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
case "$slug" in */*) settings="https://github.com/$slug/settings" ;; *) settings="your repo's Settings"; slug="" ;; esac

# ---------------------------------------------------------------- the AI key
key_stored=false
if [ "$AI" = true ] && [ "$WANT_KEY" = true ]; then
  if [ -z "$KEY" ]; then
    echo
    echo "Gemini API key: create one at $KEY_URL (Create API key, then copy it)."
    printf 'Paste the key (hidden): '
    IFS= read -rs KEY < /dev/tty || KEY=""
    echo
  fi
  if [ -z "$KEY" ]; then
    echo "No key given; skipping the secret."
  elif ! printf '%s' "$KEY" | grep -Eq '^[A-Za-z0-9_-]{20,}$'; then
    echo "That does not look like an API key (expected letters, digits, - or _). Skipping the secret." >&2
  elif command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1 && [ -n "$slug" ]; then
    if printf '%s' "$KEY" | gh secret set GEMINI_KEY --repo "$slug" >/dev/null; then
      echo "Stored the key as the repository secret GEMINI_KEY in $slug"
      key_stored=true
    else
      echo "Could not store the secret with gh (do you have admin rights on $slug?)." >&2
    fi
  else
    echo "The GitHub CLI is not installed or not logged in, so the key was not stored automatically."
  fi
  KEY=""
fi

echo
echo "On GitHub, once:"
if [ "$AI" = true ] && [ "$key_stored" = false ]; then
  echo "  - Settings > Secrets and variables > Actions > New repository secret"
  echo "    Name: GEMINI_KEY   Secret: your Gemini API key (get one at $KEY_URL)"
  echo "    $settings/secrets/actions/new"
fi
echo "  - Settings > Actions > General > Workflow permissions > Read and write > Save"
echo "    $settings/actions"
[ "$AI" = true ] && [ "$key_stored" = false ] && echo "  (Without the key the gate still runs every check; only the AI review is skipped.)"
true
