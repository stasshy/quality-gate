# Design: why the gate is built this way

This page records the December 2026 redesign of the gate, which followed a code review of the first
version, the technical-debt tracking added after a second review point, the cost review and on-request
AI review that followed a third, and the action packaging that followed a fourth.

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

7. **Reusable, not single-shot:**
   - give the repository the action format and metadata, so projects use it with a plain `uses:`;
   - work on the ruleset, not on execution; call SonarQube and handle its answer;
   - separate the static analysis, which always runs automatically, from the AI tools, which run on
     request;
   - find out whether PR-Agent can be requested on a PR the way Copilot is.

## What changed

| Before | After |
| --- | --- |
| About 15 Python modules (`tools/quality_gate/`) ran the tools, converted their output, filtered changed lines, classified findings and posted comments | No gate code. Each tool runs in a bash step or a Marketplace action; **reviewdog** posts the findings on changed lines |
| A rule catalog (`quality-gate.yml`) from which Python generated each tool's config | Each tool's own config file (`configs/ruff.toml`, `node/eslint.config.mjs`, `configs/clang-tidy.yaml`, …) plus environment variables |
| Per-repo overrides of any rule in the project's `quality-gate.yml` | **Two levels:** company policy fixed in `configs/policy.env`; per-repo limits as action **inputs** (`max-nesting`, `max-complexity`, …) |
| A reusable workflow called at job level | Two actions, used as steps (`uses: stasshy/quality-gate@v1`, `.../ai-review@v1`); not published on the Marketplace |
| Warn/Block decided per finding by `classify.py` | Each check runs as a *block* group and a *warn* group. The block group's step fails on findings; `enforce` decides whether that fails the PR |
| Custom detection of changed languages, compile databases, SARIF conversion | Marketplace actions: `dorny/paths-filter`, `actions/dependency-review-action`, `pypa/gh-action-pip-audit`, `github/codeql-action`, `marocchino/sticky-pull-request-comment`, `reviewdog/action-setup` |
| Comments in one house format (Why / Fix / Read more) | Each tool's own message and rule link; formatting as one-click suggested fixes; one summary comment per PR |
| A generated docs page and generated AGENTS.md / Copilot instructions | One hand-written [code quality guide](code-quality.md) |
| Python cycle detection and PR checks written in Python | pylint `cyclic-import`, dependency-cruiser, import-linter; the PR checks with no existing tool (size, new dependencies, binaries, tests, file length, header guards) are short bash steps |

**Unchanged:** the one-file setup in each project, the tools themselves, checking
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

## Packaging and AI on request (review points 6 and 7)

- **Two actions, one repository.** `action.yml` at the root is the static gate (`uses:
  stasshy/quality-gate@v1`). `ai-review/action.yml` is the AI review (`uses: stasshy/quality-gate/ai-review@v1`). Static analysis
  runs on every PR update and push. The AI review only runs on request. The reusable workflow
  (`gate.yml`) is gone.
- **The ruleset is the product.** Company policy is one file, [`configs/policy.env`](../configs/policy.env)
  (style, which rules block, licences, who may override), plus each tool's config. Running the tools is a
  sequence of short, standard bash steps. Because an action's own files are available to it, the gate
  no longer checks out its own repository.
- **Asked for with a label, by default.** Adding the label `ai-review` sends a `labeled` event; the
  project's workflow runs the AI job only for that label, and the action removes the label afterwards so
  adding it again asks for a new review. This needs no extra account.
- **Requested like Copilot (optional).** GitHub sends a `review_requested` event when someone is requested
  as a reviewer. PR-Agent's GitHub Action already treats `review_requested` as a trigger: it is in its
  default `pr_actions` list, and on it PR-Agent runs its automatic review. But the request API and the
  Reviewers menu accept only users and teams: Copilot is a built-in exception, and neither GitHub Apps
  nor workflows can be picked there. So this mode needs a second GitHub account (a "machine user") with
  write access; teams exist only in organisations. With that account's token, PR-Agent posts as the
  account and the account submits a review, so it shows under Reviewers like Copilot.
- **Once before merge.** The AI action adds the label `ai-reviewed` and sets the status
  `quality-gate/ai-review`. On every later push, the static action sets that status again from the
  label. The label counts only when the bot, the AI reviewer account or a maintainer added it.
- **SonarQube: not yet.** Calling SonarQube and handling its quality-gate answer is the next step, once
  the SonarQube edition is chosen. The free self-hosted Community Build cannot analyse pull requests.
  SonarQube Cloud or the Developer Edition can. The ruleset would then live as SonarQube quality profiles
  and a quality gate, and the action would read SonarQube's result instead of running the linters.
- **Trade-off.** An action's steps run in one job, so the languages are checked one after another
  instead of in parallel jobs. A run takes about as long overall (no per-job setup), and the repository
  is checked out once.

## Marketplace actions considered

The reviewer prefers a ready-made action over a bash call when a good one exists. Each was checked against
what the gate needs from a tool: the company config, comments on changed lines only, the raw output for
the debt count, and not stopping the other checks when it finds something.

| Need | Action | Used? | Why |
| --- | --- | --- | --- |
| Python, Node | `actions/setup-python`, `actions/setup-node` | yes | official |
| reviewdog | `reviewdog/action-setup` | yes | installs the pinned reviewdog |
| ruff | `astral-sh/ruff-action` (official, verified creator) | yes, to install ruff | the gate then runs ruff with its config and keeps the output for comments and debt |
| CodeQL | `github/codeql-action` | yes | official |
| Dependency vulnerabilities and licences | `actions/dependency-review-action` | yes | official; `warn-only` so the gate decides |
| Summary comment | `marocchino/sticky-pull-request-comment` | yes | one comment, updated on every run |
| Debt reports between runs | `actions/upload-artifact` | yes | official |
| pip-audit | `pypa/gh-action-pip-audit` (official) | no, bash | it can only continue on findings through inputs it marks as internal and returns results as base64 text; `pip-audit` in bash gives a clean exit code |
| ESLint | `reviewdog/action-eslint` | no | runs the project's own ESLint, not the company config and plugins; the output is not kept for the debt count |
| mypy, tsc | `tsuyoshicho/action-mypy`, `EPMatt/reviewdog-action-tsc` | no | community actions that post directly; the output is not kept for the debt count |
| clang-tidy, clang-format | `cpp-linter/cpp-linter-action` | no | reports only pass/fail, so blocking checks and debt cannot be separated |
| Secrets | `gitleaks/gitleaks-action` (official) | no | needs a paid licence for organisation repositories and posts its own comments; the official gitleaks binary is used instead |
| Semgrep | official setup is the `semgrep/semgrep` container image | no | a container job cannot run inside a composite action; `pip install semgrep` instead |
| Duplication (jscpd) | none suitable | — | jscpd from npm |

## Platforms and AI reviewers compared

**Instead of our own tool set (the "SonarQube" question):**

| Option | What it is | Fit |
| --- | --- | --- |
| CodeQL / GitHub Code Security | security analysis (SAST) only, $30 per committer per month on private repos | Not a replacement: no style, naming, size or debt rules. The gate already uses it for security |
| GitHub Code Quality | GitHub's newer quality product built on CodeQL plus Copilot (paid, GA July 2026) | Young; worth re-checking later |
| SonarQube (Cloud or Developer Edition) | rules, quality gate, debt, coverage, PR decoration, C/C++ included | Strongest fit for rules + debt + PR gate |
| Qodana (JetBrains) | IntelliJ inspections in CI, quality gate, baseline; from about $5–6 per developer per month | Cheap per developer; TypeScript only in paid tiers; free C/C++ limited |
| Codacy, DeepSource, Qlty | hosted quality platforms, per-user pricing (about $24 per user) | Simpler than SonarQube, shallower rules or weaker gates |

**Instead of PR-Agent:**

| Option | Cost model | Fit |
| --- | --- | --- |
| PR-Agent (this gate) | open source; you pay the model's tokens (a few cents per review) | own key, any model, runs in your Actions, on request |
| Claude Code Action (`anthropics/claude-code-action`, official) | open-source action; you pay Claude tokens | more agentic (reads the repository, follows a review prompt or CLAUDE.md); can be started on a label or comment the same way; higher token cost per review |
| Gemini Code Assist on GitHub | free consumer GitHub App by Google | no key and no workflow; reviews new PRs and on `/gemini review`; adds itself as reviewer; rules in `.gemini/styleguide.md`; runs outside the gate and the code goes to Google under consumer terms |
| GitHub Copilot code review | Copilot seats plus AI credits per review | native "pick as reviewer" experience; per-seat cost |
| CodeRabbit, Qodo Merge (hosted PR-Agent), Greptile, Graphite | per-user or per-review subscriptions | polished, but recurring cost |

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

Example: 100 PRs a month with two AI reviews each is 200 requests, about **$6 a month** with PR-Agent
at 2027 prices. Running automatically on every push (say 6 pushes per PR, review plus improve) would be
about 1,200 requests, around $36. The token estimates are assumptions: the PR-Agent
step log shows the real token counts of a run, so measure them on a few real PRs.

## How the two levels work

- **Company policy** lives in `configs/policy.env`. Examples: `LINE_LENGTH`, `QUOTE_STYLE`,
  `PY_BLOCK_RULES`, `CPP_BLOCK_CHECKS`, `LICENSE_DENY`. The action loads it itself and it is not an
  input, so projects cannot change these. Changing one is a commit to the gate, and every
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
