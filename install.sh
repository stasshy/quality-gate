#!/usr/bin/env bash
# Add the quality gate to a repository: writes .github/workflows/quality-gate.yml, which uses the gate's
# two actions (static checks on every PR; AI review when someone asks for it), and, if you give it,
# stores your Google Gemini API key as the repository secret GEMINI_KEY.
#
# Usage, from inside the project folder (no download needed, the workflow is inside this file):
#   bash install.sh --key           asks for the Gemini API key (hidden) and stores it as GEMINI_KEY
#   bash install.sh --key AQ....    same, key given on the command line (it stays in your shell history)
#   bash install.sh                 only the workflow file; add the key on GitHub yourself later
#   bash install.sh --enforce       Block findings fail the PR check (default: shadow mode, report only)
#   bash install.sh --no-ai         no AI review, no key needed
#   bash install.sh --ai-reviewer NAME   optional: also run the AI review when the account NAME is
#                                   requested as a reviewer (like Copilot; needs a second GitHub account)
#   bash install.sh --no-codeql     no CodeQL (needed for private repos without GitHub Advanced Security;
#                                   chosen automatically when the GitHub CLI says the repo is private)
#   bash install.sh --branch dev    PRs into `dev` instead of the default branch
#
# Getting a Gemini API key (free tier available):
#   1. Open https://aistudio.google.com/apikey and sign in with a Google account.
#   2. Click "Create API key" (choose or create a Google Cloud project if asked).
#   3. Copy the key (new keys start with "AQ.", older ones with "AIza"). The free tier has daily limits;
#      add billing in Google AI Studio if AI reviews often hit the limit.
#
# Storing the key needs the GitHub CLI (https://cli.github.com), logged in with `gh auth login`.
# Without it the script does not ask for the key; it prints the link where you paste it yourself.
# The key is never written to a file.
#
# Asking for the AI review: add the label `ai-review` to the PR (the gate creates the label). Optional:
# with --ai-reviewer, requesting that GitHub account as a reviewer also runs it; the optional secret
# AI_REVIEWER_TOKEN (a token of that account) makes the comments come from it, like Copilot's.
#
# Run it inside a git clone (git clone https://github.com/OWNER/REPO.git), not a "Download ZIP" folder.
set -euo pipefail

GATE="stasshy/quality-gate"
REVIEWER=""
FILE=".github/workflows/quality-gate.yml"
KEY_URL="https://aistudio.google.com/apikey"
ENFORCE=false
AI=true
CODEQL=true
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
    --no-codeql) CODEQL=false ;;
    --ai-reviewer) REVIEWER="${2:?--ai-reviewer needs a GitHub login}"; shift ;;
    --branch) BRANCH="${2:?--branch needs a name}"; shift ;;
    -h|--help) sed -n '2,35p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (use --key, --enforce, --no-ai, --ai-reviewer NAME, --no-codeql, --branch NAME or --help)" >&2; exit 2 ;;
  esac
  shift
done

root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "Run this inside your project's git folder (a git clone, not a 'Download ZIP' copy):" >&2
  echo "  git clone https://github.com/OWNER/REPO.git && cd REPO" >&2
  exit 1
}
cd "$root"

if [ -z "$BRANCH" ]; then
  BRANCH="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null | sed 's|^origin/||')" || true
  for b in main master; do
    [ -n "$BRANCH" ] && break
    if git show-ref --verify --quiet "refs/heads/$b" || git show-ref --verify --quiet "refs/remotes/origin/$b"; then
      BRANCH="$b"
    fi
  done
  [ -n "$BRANCH" ] || BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null)" || true
  [ -n "$BRANCH" ] && [ "$BRANCH" != "HEAD" ] || BRANCH="main"
fi

slug="$(git remote get-url origin 2>/dev/null | sed -E 's#(git@github\.com:|https://github\.com/)##; s#\.git$##')" || true
case "$slug" in */*) settings="https://github.com/$slug/settings" ;; *) settings="your repo's Settings"; slug="" ;; esac

have_gh=false
if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1 && [ -n "$slug" ]; then have_gh=true; fi
if [ "$CODEQL" = true ] && [ "$have_gh" = true ] && \
   [ "$(gh repo view "$slug" --json isPrivate --jq .isPrivate 2>/dev/null)" = "true" ]; then
  CODEQL=false
  echo "$slug is private: CodeQL is turned off (it needs GitHub Advanced Security there)."
fi

mkdir -p .github/workflows
cat > "$FILE" <<EOF
# Quality gate: every check lives in the shared gate (https://github.com/stasshy/quality-gate).
# This file only calls its two actions and sets this repo's limits.
name: Quality gate

on:
  pull_request:
    branches: [$BRANCH]
    types: [opened, synchronize, reopened, ready_for_review, labeled, unlabeled, review_requested]
  push:                   # saves the whole repository's technical-debt report; PRs compare against it
    branches: [$BRANCH]

permissions:
  contents: read
  pull-requests: write
  issues: write
  actions: read           # lets a PR read the debt report saved by the last push
  statuses: write         # the quality-gate/ai-review status (AI review ran before merge)

jobs:
  # Static analysis: runs automatically on every PR update and every push to $BRANCH.
  checks:
    name: quality-gate
    # Not for AI requests (the ai-review label or a review request): those only start the AI job.
    if: >-
      github.event.action != 'review_requested' &&
      !((github.event.action == 'labeled' || github.event.action == 'unlabeled') && startsWith(github.event.label.name, 'ai-review'))
    runs-on: ubuntu-24.04
    timeout-minutes: 60
    concurrency:
      group: quality-gate-\${{ github.event.pull_request.number || github.ref }}
      cancel-in-progress: true
    steps:
      - uses: $GATE@v1
        with:
          ai-label: ai-review       # the label that asks for an AI review
          # Per-repo settings (defaults shown). Uncomment and change the ones this repo needs;
          # company policy (line length, naming, which rules block) is fixed in the gate.
          # max-nesting: 4          # control depth: nested if/for/while blocks per function
          # max-complexity: 10
          # max-params: 5
          # max-statements: 50
          # max-file-lines: 500
          # size-limits-block: false
          # block-debt-increase: false  # true = a PR may not increase the whole repo's debt
          # pr-size-warn: 400
          # pr-size-block: 1000
          # coverage-min: 80
          # require-ai-review: true   # one AI review before merge (make quality-gate/ai-review a required check)
EOF
[ "$ENFORCE" = true ] && printf '          enforce: true\n' >> "$FILE"
[ "$CODEQL" = true ] || printf '          codeql: false\n' >> "$FILE"
if [ "$AI" = true ]; then
  [ -n "$REVIEWER" ] && printf '          ai-reviewer: %s\n' "$REVIEWER" >> "$FILE"
  if [ -n "$REVIEWER" ]; then
    when="(github.event.action == 'labeled' && github.event.label.name == 'ai-review') ||
      (github.event.action == 'review_requested' && github.event.requested_reviewer.login == '$REVIEWER')"
    how="add the label ai-review, or request $REVIEWER as a reviewer (re-request to run again)"
  else
    when="github.event.action == 'labeled' && github.event.label.name == 'ai-review'"
    how="add the label ai-review (it is removed afterwards; add it again to run again)"
  fi
  cat >> "$FILE" <<EOF

  # AI review: only on request: $how.
  ai-review:
    name: ai-review
    if: >-
      $when
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    steps:
      - uses: $GATE/ai-review@v1
        with:
          api-key: \${{ secrets.GEMINI_KEY }}
EOF
  if [ -n "$REVIEWER" ]; then
    cat >> "$FILE" <<EOF
          reviewer: $REVIEWER
          bot-token: \${{ secrets.AI_REVIEWER_TOKEN }}   # optional: comments come from $REVIEWER
EOF
  fi
else
  printf '          require-ai-review: false\n' >> "$FILE"
fi
echo "Created $FILE (PRs into '$BRANCH')"
[ "$AI" = true ] && echo "AI review on request: add the label ai-review to a PR${REVIEWER:+, or request $REVIEWER as a reviewer}."

[ "$ENFORCE" = true ] && echo "enforce: true is set: Block findings fail the PR."


# ---------------------------------------------------------------- the AI key
key_stored=false
if [ "$AI" = true ] && [ "$WANT_KEY" = true ] && [ "$have_gh" = false ]; then
  echo
  echo "The GitHub CLI is not installed or not logged in, so the key can't be stored from here."
  echo "Add it on GitHub instead (link below). Nothing was saved."
  KEY=""
elif [ "$AI" = true ] && [ "$WANT_KEY" = true ]; then
  if [ -z "$KEY" ]; then
    echo
    echo "Gemini API key: create one at $KEY_URL (Create API key, then copy it)."
    printf 'Paste the key (hidden): '
    IFS= read -rs KEY < /dev/tty || KEY=""
    echo
  fi
  if [ -z "$KEY" ]; then
    echo "No key given; skipping the secret."
  elif ! printf '%s' "$KEY" | grep -Eq '^[A-Za-z0-9._-]{20,}$'; then
    echo "That does not look like an API key (expected letters, digits, ., - or _). Skipping the secret." >&2
  else
    if printf '%s' "$KEY" | gh secret set GEMINI_KEY --repo "$slug" >/dev/null; then
      echo "Stored the key as the repository secret GEMINI_KEY in $slug"
      key_stored=true
    else
      echo "Could not store the secret with gh (do you have admin rights on $slug?)." >&2
    fi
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
if [ "$AI" = true ] && [ -n "$REVIEWER" ]; then
  echo "  - AI reviewer account $REVIEWER needs write access to be requested as a reviewer:"
  echo "    $settings/access  (invite it as a collaborator, then accept the invite from that account)"
  echo "    Optional: a token of that account as the secret AI_REVIEWER_TOKEN, so its comments come from it."
fi
echo "  - Settings > Actions > General > Workflow permissions > Read and write > Save"
echo "    $settings/actions"
if [ "$CODEQL" = true ]; then
  echo "  - Private repo without GitHub Advanced Security? Run again with --no-codeql."
fi
[ "$AI" = true ] && [ "$key_stored" = false ] && echo "  (Without the key the gate still runs every check; only the AI review is skipped.)"
true
