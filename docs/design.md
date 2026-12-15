# Design: why the gate is built this way

This page records the December 2026 redesign of the gate, which followed a code review of the first
version, and the technical-debt tracking added after a second review point.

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
