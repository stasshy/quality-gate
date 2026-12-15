# Design: why the gate is built this way

This page records the December 2026 redesign of the gate, which followed a code review of the first
version, the technical-debt tracking added after a second review point, and the cost review and
on-request AI review that followed a third.

## The review

1. **Keep:** one shared pipeline that every project reuses as a GitHub Action.
2. **Change:** the Python wrappers around the tools (for ESLint and the others) are unnecessary and
   fragile. Call each tool directly in bash with its configuration passed as environment variables, or
   use a ready-made Marketplace action, which is preferred when one exists.
3. **Change:** don't build anything linter-like yourself; good linters exist.
4. **Change:** some configuration is company-wide and fixed (for example line length). Some can be
   customised per repo (for example control depth).

5. **Change:** reviewing only the changes is useful but not enough, because technical debt grows when
   nobody tracks it. The linters already scanned the whole code and threw away everything outside the
   PR's changeset.

6. **Cost:** diff analysis, language detection, rulesets, debt tracking, coverage gates and CVE tracking
   are already solved by platforms such as CodeQL and SonarQube, so the question is price. The AI review
   should not run on every commit of a PR, because that is expensive. It should run on request, with a
   gate such as "it ran once before merge".

## What changed

| Before | After |
| --- | --- |
| About 15 Python modules (`tools/quality_gate/`) ran the tools, converted their output, filtered changed lines, classified findings and posted comments | No gate code. Each tool runs in a bash step or a Marketplace action; **reviewdog** posts the findings on changed lines |
| A rule catalog (`quality-gate.yml`) from which Python generated each tool's config | Each tool's own config file (`configs/ruff.toml`, `node/eslint.config.mjs`, `configs/clang-tidy.yaml`, …) plus environment variables |
| Per-repo overrides of any rule in the project's `quality-gate.yml` | **Two levels:** company policy fixed in `gate.yml`'s `env:`; per-repo limits as workflow **inputs** (`max-nesting`, `max-complexity`, …) |
| Warn/Block decided per finding by `classify.py` | Each check runs as a *block* group and a *warn* group. The block group's step fails on findings; `enforce` decides whether that fails the PR |
| Custom detection of changed languages, compile databases, SARIF conversion | Marketplace actions: `dorny/paths-filter`, `actions/dependency-review-action`, `pypa/gh-action-pip-audit`, `github/codeql-action`, `marocchino/sticky-pull-request-comment`, `reviewdog/action-setup` |
| Comments in one house format (Why / Fix / Read more) | Each tool's own message and rule link; formatting as one-click suggested fixes; one summary comment per PR |
| A generated docs page and generated AGENTS.md / Copilot instructions | One hand-written [code quality guide](code-quality.md) |
| Python cycle detection and PR checks written in Python | pylint `cyclic-import`, dependency-cruiser, import-linter; the PR checks with no existing tool (size, new dependencies, binaries, tests, file length, header guards) are short bash steps |

**Unchanged:** the reusable workflow and the one-file setup in each project, the tools themselves, checking
only changed lines, shadow mode, the override labels, the AI review with PR-Agent, and `install.sh`.

## Technical debt (review point 5)

- **One scan, two uses.** Each tool scans the whole repository once and saves its raw output. reviewdog
  turns it into comments on the PR's changed lines. `scripts/gate-lib.sh` (a few bash/jq functions)
  counts every finding as a debt row: area, tool/rule, file.
- **Baseline from main.** Each push to main stores the count as an artifact and shows a report in the
  job summary. A PR fetches main's latest report and shows the change per area and which rules grew.
  The rows include the file, so "top files" shows where the debt is.
- **Policy.** A PR that increases debt gets a warning. A repo can make that blocking
  (`block-debt-increase`) once its numbers are stable, so debt can only go down (a ratchet).
- **Cost.** Whole-repository scans take longer than changed-files scans on large repos. A language the PR
  does not touch is not scanned again; main's count is reused. clang-tidy now runs directly, once,
  with `--warnings-as-errors` marking the blocking checks. The cpp-linter action reports only pass/fail,
  not the findings themselves, so it could not count debt.

## AI review on request (review point 6)

- PR-Agent no longer runs automatically. It runs when a repo member (owner, member or collaborator)
  comments `/review`, `/improve`, `/describe` or `/ask "..."` on a PR. Comments by others are ignored, so
  outsiders cannot spend the token budget.
- A successful `/review` adds the label `ai-reviewed` and sets the commit status `quality-gate/ai-review`.
  On every later push, the `decision` job sets that status again from the label. So one review counts
  until merge, however many fix-up commits follow.
- With `require-ai-review` (default on) and `enforce`, the status stays *pending* until a review ran.
  Making `quality-gate/ai-review` a required check in branch protection turns that into a merge gate.
  In shadow mode the status is green with a note. The label counts only when the gate's bot or a
  maintainer added it.

## Cost comparison (December 2026)

Public list prices, December 2026. Check the vendors' pages before deciding.

| Option | Price | Covers | Gaps for this use |
| --- | --- | --- | --- |
| GitHub Code Security (CodeQL, dependency review, premium Dependabot) | $30 per active committer per month; Secret Protection +$19 | SAST, CVEs in dependencies, PR annotations | No style/naming/size rules, no debt tracking; per-seat cost grows with the team |
| SonarQube Cloud Team | from about $32–34 per month, by lines of code (free up to 50k LOC; ~$7,560/year at 1M LOC) | Rules, PR decoration, quality gate, debt, coverage | Paid tiers grow with the codebase; some rules are fixed by Sonar |
| SonarQube Server Community Build (self-hosted) | free licence, plus a server to run | Rules, debt dashboard for the **main branch** | No branch or pull-request analysis, so it can't be a PR gate. That needs the paid Developer Edition |
| This gate | no licences; GitHub Actions minutes on private repos (about 10–15 min per run, more with whole-repo scans) | Rules, PR comments, debt vs main, CVEs, secrets, AI on request | Our own workflow to maintain; no dashboard UI (job summaries and artifacts) |

**AI review cost per request**

| Tool | Cost |
| --- | --- |
| PR-Agent with Gemini 3.8 Flash (this gate) | $0.75 input / $3.75 output per million tokens until 31 Dec 2026, then $1.50 / $7.50. A `/review` of a typical PR is roughly 10k tokens in and 2k out: about **$0.015** now, **$0.03** from 2027. A large PR (40k in, 4k out) is about $0.05–0.09 |
| GitHub Copilot code review | about $0.25 average per review at the "lite" effort level, $1.50 at "balanced" (plus Copilot seats) |
| CodeRabbit and similar | about $1–3 per review (per the reviewer's note) |

Example: 100 PRs a month with one `/review` and one `/improve` each is 200 requests, about **$6 a month**
with PR-Agent at 2027 prices. Running automatically on every push (say 6 pushes per PR, review plus
improve) would be about 1,200 requests, around $36. The token estimates are assumptions: the PR-Agent
step log shows the real token counts of a run, so measure them on a few real PRs.

## How the two levels work

- **Company policy** lives in `gate.yml` under `env:`. Examples: `LINE_LENGTH`, `QUOTE_STYLE`,
  `PY_BLOCK_RULES`, `CPP_BLOCK_CHECKS`, `LICENSE_DENY`. A calling workflow cannot set a reusable
  workflow's `env`, so projects cannot change these. Changing one is a commit to the gate, and every
  project on `@v1` gets it with its next PR.
- **Per-repo settings** are the workflow's `inputs:`. The gate turns them into environment variables
  (`MAX_NESTING`, `MAX_COMPLEXITY`, …), which each tool reads natively:
  - ruff: `--config "lint.pylint.max-nested-blocks=$MAX_NESTING"`;
  - ESLint: the config reads `process.env.MAX_NESTING`;
  - clang-tidy: `sed` fills the value into `.clang-tidy`.
- **Architecture rules** belong to a project and stay in that tool's own config file in the repo
  (`.importlinter`, `.dependency-cruiser.cjs`).

## Why it matters

- **Less code of our own to maintain.** No Python layer has to keep up with each tool's output
  format. A tool upgrade is a version bump in a requirements file or `package.json`.
- **Standard and familiar.** Engineers can read and change a `ruff.toml` or an ESLint config without
  learning the gate. The bash steps are short enough to read in the workflow file.
- **Easier to trust and debug.** Each step's log shows the exact tool command and its raw output.
- **A clear split of ownership.** The company owns policy in one place; teams tune limits in their own
  workflow file; nothing in between.

## Trade-offs accepted

- **Less uniform comments.** Each tool's message is used as it is, and the house "Why / Fix" text is
  gone. The guide and the tools' rule links take its place.
- **Block/Warn by rule group, not per finding.** A metric has one limit per repo, and `size-limits-block`
  decides whether size findings warn or block. The old warn and block thresholds per metric are gone.
- **Some checks are file- or PR-level.** These are circular imports, import contracts, PR size, new
  dependencies and header guards. They appear as job annotations rather than line comments.
- **Debt is a count, not a judgement.** A rule with many cheap findings weighs as much as a rare serious
  one. The per-rule breakdown in the reports is there to read the numbers properly.

## Testing the gate

`tests/run_local.py` runs the gate's real bash steps against a local checkout, with reviewdog printing
instead of posting. CI runs it on the sample PR from `tests/sample-pr.sh`. It checks that a blocking
rule fires, that a per-repo limit fires, that unchanged lines get no comments, and that their findings
are still counted as debt. `QG_EVENT=push` simulates a push to main, and `QG_BASELINE=debt.tsv` a saved
main report.
