# Code quality guide

What the quality gate checks on every pull request, which findings block, and what each repository may
change. Every check is a standard tool; each review comment names the tool and rule and links to the
tool's own documentation for that rule.

## How a finding is decided

- **Each tool scans the whole repository once.** Its output is used twice:
  - **review comments** go only on lines the PR adds or changes, so a PR is never asked to fix old code;
  - **technical debt** counts every finding, everywhere (see below).
- **Block or Warn.** Each check runs in two groups. *Block* findings make the job report "block
  findings"; *Warn* findings are comments only.
- **Shadow mode first.** While `enforce` is `false` (the default), nothing fails: the summary comment
  says what *would* block. With `enforce: true`, a Block finding fails the PR's `quality-gate`
  check, which branch protection can require.
- **Formatting** findings come as one-click suggested fixes in the review.

## Company policy (fixed)

Set in the gate's [`configs/policy.env`](../configs/policy.env) and tool config files. Projects cannot change these.

| Policy | Value |
| --- | --- |
| Line length | 100 |
| Indentation | 4 spaces |
| Quotes (Python, TypeScript) | single |
| Naming | Python PEP 8 (`N`); TypeScript camelCase / PascalCase types; C++ `lower_case` functions, `CamelCase` types, `k` constants, trailing `_` private members |
| Licences that fail the dependency review | GPL and AGPL family |
| Vulnerabilities that block | `high` and `critical` |
| Who may add override labels | admin, maintain |

## Per-repo settings

Set under `with:` of the `stasshy/quality-gate@v1` step in the project's `.github/workflows/quality-gate.yml`. The installer writes them as
comments with their defaults.

| Input | Default | Meaning |
| --- | --- | --- |
| `enforce` | `false` | Block findings fail the PR (`false` = shadow mode) |
| `max-nesting` | 4 | Control depth: nested if/for/while blocks per function |
| `max-complexity` | 10 | Cyclomatic/cognitive complexity per function |
| `max-params` | 5 | Parameters per function |
| `max-statements` | 50 | Statements per function |
| `max-file-lines` | 500 | Lines per file (checked when a PR makes a file longer) |
| `size-limits-block` | `false` | The size limits above block instead of warn |
| `block-debt-increase` | `false` | A PR that increases the whole repository's debt is blocked (otherwise a warning) |
| `pr-size-warn` / `pr-size-block` | 400 / 1000 | Changed lines per PR |
| `coverage` / `coverage-min` | `true` / 80 | Python tests with coverage of changed lines |
| `codeql` | `true` | CodeQL (private repos need GitHub Advanced Security) |
| `python-install-command` | auto | How to install the project's Python dependencies |
| `require-ai-review` | `true` | One AI review before merge (status `quality-gate/ai-review`) |
| `ai-label` | `ai-review` | Label that asks for an AI review |
| `ai-reviewer` | empty | Optional login of an AI reviewer account (shown in the summary) |
| `ai-model`, `ai-provider`, `ai-fallback-models` | Gemini 3.8 Flash | AI model |

Architecture rules belong to the project and use each tool's own config file:

- **Python import boundaries:** an [import-linter](https://import-linter.readthedocs.io) contract in
  `.importlinter`, `setup.cfg` or `pyproject.toml`. The gate runs `lint-imports` if one exists.
- **TypeScript import rules:** a `.dependency-cruiser.cjs` in the package folder. Without one, the
  company default only forbids circular imports.

## The checks

| Area | Python | TypeScript/React | C++ | Block or Warn |
| --- | --- | --- | --- | --- |
| Likely bugs | ruff `B`, `F` (undefined names) | ESLint recommended | clang-tidy `bugprone-*`, `clang-analyzer-*`; cppcheck errors | Block |
| Naming | ruff `N` | `@typescript-eslint/naming-convention` | clang-tidy `readability-identifier-naming` | Block |
| Error handling | ruff `E722` bare except, `S110` swallowed; `BLE001` broad (warn) | `no-empty` catch | clang-tidy `bugprone-empty-catch` | Block (broad catch warns) |
| Types | mypy | `tsc --strict` | compiler errors (reported by clang-tidy) | Block |
| Formatting | ruff format | Prettier | clang-format | Block, as suggested fixes |
| Size: complexity, nesting, parameters, statements | ruff `C901`, `PLR1702`, `PLR0913`, `PLR0915` | ESLint `complexity`, `max-depth`, `max-params`, `max-statements`, sonarjs cognitive complexity | clang-tidy `readability-function-size`, `readability-function-cognitive-complexity` | Warn (Block with `size-limits-block`) |
| Docstrings | ruff `D1` (not in tests) | – | – | Warn |
| Debug output | ruff `T20` | `no-console` | Semgrep `debug-output.cpp-stream` | Warn |
| Commented-out code | ruff `ERA001` | `sonarjs/no-commented-code` | Semgrep | Warn |
| TODO without ticket | ruff `TD003` | `no-warning-comments` | Semgrep | Warn |
| Magic numbers | ruff `PLR2004` | `@typescript-eslint/no-magic-numbers` | clang-tidy `readability-magic-numbers` | Warn |
| Vague names | Semgrep | `id-denylist` | Semgrep | Warn |
| Dead code | vulture, ruff `F401`/`F841` | `@typescript-eslint/no-unused-vars` | cppcheck style | Warn |
| Security | ruff `S` (warn), CodeQL (error level blocks) | CodeQL | CodeQL | see left |
| C++ conventions | – | – | `#pragma once` (gate step), clang-tidy `modernize-use-trailing-return-type` | Block |
| Modern C++, performance, guidelines | – | – | clang-tidy `modernize-*`, `performance-*`, `cppcoreguidelines-*`, `readability-*` | Warn |
| React hooks | – | `react-hooks/rules-of-hooks` (block), `exhaustive-deps` (warn) | – | see left |
| Accessibility | – | `jsx-a11y` recommended | – | Warn |
| Circular imports | pylint `cyclic-import` | dependency-cruiser `no-circular` | – | Block |
| Duplication | jscpd (10+ lines) | jscpd | jscpd | Warn |
| Secrets | gitleaks | gitleaks | gitleaks | Block |
| Vulnerable dependencies | pip-audit, dependency review | npm audit, dependency review | dependency review | Block at high/critical |
| Licences | dependency review | dependency review | dependency review | Block |
| Tests | pytest must pass; changed-line coverage below `coverage-min` warns | – | – | Block / Warn |

### PR hygiene (gate bash steps)

| Check | Block or Warn | Override |
| --- | --- | --- |
| PR size above `pr-size-block` changed lines (warning above `pr-size-warn`) | Block | `large-pr` label |
| New dependency in `requirements*.txt`, `pyproject.toml`, `package.json`, `vcpkg.json` | Block | `deps-approved` label |
| Generated or build files committed (`dist/`, `build/`, `*.min.js`, `*.pyc`, …) or binaries over 1 MiB | Block | – |
| Source changed without any test change | Warn | – |
| A file grows beyond `max-file-lines` | Warn (Block with `size-limits-block`) | – |
| C++ header without `#pragma once` | Block | – |

Override labels count only when someone with **admin** or **maintain** permission adds them; otherwise
the job log says the label was ignored.

## Technical debt

Commenting only on changed lines keeps reviews focused, but debt elsewhere would go unseen. So the gate
also counts **every** finding in the repository:

- **Push to main:** the job summary shows the repository's debt: totals per area, top rules and top files.
  The count is saved as the `quality-gate-debt` artifact (kept 90 days), one per push, which gives the
  history.
- **Pull request:** the summary comment compares the whole repository after the PR with main's latest
  saved count, per area, and lists the rules that grew. An increase is a warning, or blocks with
  `block-debt-increase: true`.
- **What counts:** every finding of ruff, mypy, vulture, ESLint, tsc, clang-tidy, cppcheck, Semgrep,
  jscpd, gitleaks (current files) and CodeQL, plus unformatted files, circular imports, broken import
  contracts, files over `max-file-lines` and headers without `#pragma once`. Dependency vulnerabilities,
  test results and coverage are not counted.
- A language the PR does not touch keeps main's count, since its code did not change.
- The caller workflow needs the `push` trigger and `actions: read` permission (the installer writes both).

## AI review

The separate `stasshy/quality-gate/ai-review@v1` action runs PR-Agent on the semantic rules in
[`configs/ai-rules.md`](../configs/ai-rules.md): meaningful names, single responsibility, wrong layer,
docstring accuracy, duplicated helpers and the Zen of Python.

- **On request only.** Add the label `ai-review` to the PR (it is removed after the review; add it again
  for new commits). Optionally, with an AI reviewer account, request it in the Reviewers menu like
  Copilot. It does not run on commits.
- **Once before merge.** With `require-ai-review` (default on), a review labels the PR `ai-reviewed` and
  turns the status check `quality-gate/ai-review` green; it stays green for later commits. While
  `enforce` is on and no review has run, the check is pending; make it a required check to block the merge.
- It comments, and never blocks on its findings. A project can replace the rules with
  `.github/quality-gate/ai-rules.md`. The AI action's inputs: `api-key`, `reviewer`, `bot-token`,
  `label`, `provider`, `model`, `fallback-models`.

## Disagreeing with a finding

- A single line: use the tool's own suppression (`# noqa: RULE`, `// eslint-disable-next-line rule`,
  `// NOLINT(check)`, `// cppcheck-suppress id`) with a short reason.
- A limit that does not fit the repo: change the per-repo setting in the workflow file.
- A company rule that seems wrong: open an issue on the gate repository.
