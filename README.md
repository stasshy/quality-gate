# quality-gate

A shared code quality gate for pull requests in GitHub Actions. It checks **Python, C++ and
TypeScript/React** with standard tools (ruff, mypy, ESLint, tsc, Prettier, clang-tidy, clang-format,
cppcheck, Semgrep, gitleaks, CodeQL and others), comments on the **changed lines only**, blocks the merge
only on **Block** findings, and tracks the **technical debt** of the whole repository from PR to PR.
An AI review (PR-Agent) adds semantic comments.

It is packaged as **two GitHub Actions** in this repository:

| Action | Runs | What it does |
| --- | --- | --- |
| `stasshy/quality-gate@v1` | automatically, on every PR update and push to main | static analysis under the company ruleset, PR comments, technical debt |
| `stasshy/quality-gate/ai-review@v1` | on request: when someone adds the label **`ai-review`** (optional: requests an AI reviewer account, like Copilot) | PR-Agent review of the semantic rules |

```yaml
steps:
  - uses: stasshy/quality-gate@v1
    with:
      max-nesting: 5          # this repo's limits; company policy is fixed in the gate
```

`uses:` tells GitHub to download this repository at the tag `v1` and run the action defined in its
`action.yml`, inside the project's own job; `with:` passes the inputs. The gate is not published on the
GitHub Marketplace and does not need to be. The installer writes the whole workflow file for you.

## Use it in a project

You need: a GitHub account with admin rights on the repository, `git`, and about 10 minutes.
The gate runs on GitHub, so nothing else is installed on your computer.

1. **Get a Gemini API key** (for the AI review; free tier available):
   open <https://aistudio.google.com/apikey>, sign in with a Google account, click **Create API key**
   and copy it (it starts with `AIza`). Skip this if you don't want the AI review (`--no-ai`).

2. **Work in a git clone of the project**, on a new branch. A folder from GitHub's *Download ZIP* is not a
   git repository and will not work:

   ```bash
   git clone https://github.com/OWNER/REPO.git
   cd REPO
   git checkout -b add-quality-gate
   ```

   If git asks for a password, use a **personal access token**, not your GitHub password: create a
   fine-grained token at <https://github.com/settings/personal-access-tokens>, add this repository under
   *Repository access*, and set **Contents** and **Workflows** to *Read and write* (Workflows is needed
   because you are adding a file under `.github/workflows/`). A `403` or "Write access to repository not
   granted" error means the token does not include this repository yet: edit the token and add it.

3. **Run the installer** from the project folder (copy [`install.sh`](install.sh) there, or run it from
   your clone of this repo):

   ```bash
   bash install.sh --key            # public repository
   bash install.sh --key --no-codeql   # private repository (see below)
   ```

   It creates `.github/workflows/quality-gate.yml` for PRs into your main branch. If the
   [GitHub CLI](https://cli.github.com) is installed and logged in (`gh auth login`), it asks for the key
   (hidden), stores it as the repository secret `GEMINI_KEY`, and turns CodeQL off by itself for private
   repositories. Without the CLI it does not ask for the key and prints the links for the next step instead.
   The key is never written to a file.

4. **On GitHub, once** (the installer prints the links):
   - **Settings → Secrets and variables → Actions → New repository secret**: name `GEMINI_KEY`, value your
     Gemini key. Not needed if the installer stored it.
   - **Settings → Actions → General → Workflow permissions → Read and write permissions → Save**, so the
     gate can comment on PRs.

5. **Commit, push and open a PR:**

   ```bash
   git add .github/workflows/quality-gate.yml
   git commit -m "Add the quality gate"
   git push -u origin add-quality-gate
   ```

   Open the link git prints and create the pull request (*Create draft pull request* if you don't want to
   ask teammates for a review yet). The gate runs in a few minutes and posts a summary comment.
   From then on, every PR into the main branch is checked.

| Option | Effect |
| --- | --- |
| `--key` / `--key AIza...` | Store the Gemini key as `GEMINI_KEY` (needs the GitHub CLI; asks if no value is given) |
| `--no-codeql` | No CodeQL scan (for private repositories without GitHub Advanced Security) |
| `--enforce` | Block findings fail the PR right away (default: shadow mode, report only) |
| `--no-ai` | No AI review, no key needed |
| `--ai-reviewer NAME` | Optional: also run the AI review when the GitHub account NAME is requested as a reviewer (see AI review) |
| `--branch NAME` | PRs into another branch than the default one |

No script? Copy [`templates/caller-workflow.yml`](templates/caller-workflow.yml) to
`.github/workflows/quality-gate.yml` yourself and add the `GEMINI_KEY` secret as in step 4.

### Private repositories

- **CodeQL** needs GitHub Advanced Security (paid) on private repositories. Use `--no-codeql`, or add
  `codeql: false` under `with:` in the workflow file. Every other check works without it.
- **Dependency review** also depends on Advanced Security there; without it that step reports nothing and
  the rest of the dependency checks (pip-audit, npm audit) still run.
- **Actions minutes**: private repositories use the account's monthly allowance (2,000 minutes on a free
  account). One gate run takes roughly 10–20 minutes, depending on the languages and repository size.
- The gate repository itself is public, so private projects can use it without extra access settings.

### What the first PR shows

- Only the languages the PR changes are checked. A PR that adds just the workflow file shows the language
  areas as **not run**; that is correct. Push a code change to see real findings.
- Only changed lines get comments, so existing code is not flagged. The summary also shows the whole
  repository's debt; the comparison with main starts after the first push to main.
- Pushing more commits to the same branch re-runs the gate on the same PR.
- The gate starts in **shadow mode**: findings are reported, nothing is blocked. After tuning, set
  `enforce: true` under `with:` in the workflow file and require the **quality-gate** check (and, for the
  AI review, **quality-gate/ai-review**) in Settings → Branches.
- Folders are detected automatically. Per-repo limits are commented out in the workflow file: uncomment
  and change the ones you need.

### Troubleshooting

| You see | Fix |
| --- | --- |
| `fatal: not a git repository` / "Run this inside your project's git folder" | You are in a *Download ZIP* folder or outside the project. `git clone` it and `cd` into the clone. |
| `403` / "Write access to repository not granted" on clone or push | The token does not include this repository. Edit it, add the repository, Contents + Workflows *Read and write*. |
| Push rejected: "refusing to allow ... to create or update workflow" | The token lacks the **Workflows** permission. |
| "1 file changed" after `git add` of a code file | The file was not saved, or you edited a different copy of the project. Check with `git diff --stat`. |
| All language areas "not run" | The PR has no code changes in those languages (see above). |
| CodeQL fails on a private repository | Set `codeql: false` (`--no-codeql`). The other checks still run either way. |
| Log says "Dependency review is not supported on this repository" | Turn on *Dependency graph* in Settings → Security (Code security). Until then that one check is skipped with a note; pip-audit and npm audit still run. |
| No gate comments, job log says "Resource not accessible by integration" | Workflow permissions are not *Read and write* (step 4). |
| The AI reviewer cannot be requested (not in the Reviewers list) | It has no write access yet: invite it as a collaborator and accept the invitation from that account. |
| ai-review job fails with a rate limit or "unavailable" | Gemini free tier limit. Re-request the AI reviewer a bit later, or add billing in Google AI Studio. |
| AI review skipped | The `GEMINI_KEY` secret is missing or misspelled. |

## How it works

```mermaid
flowchart TD
    PR["PR opened or updated"] --> D["Detect changed languages"]
    D --> PY["Python<br/>ruff, ruff format, mypy, vulture,<br/>pylint cycles, import-linter, pytest + diff-cover"]
    D --> TS["TypeScript/React<br/>ESLint, tsc --strict, Prettier,<br/>dependency-cruiser"]
    D --> CPP["C++<br/>clang-tidy, clang-format, cppcheck"]
    D --> X["Hygiene<br/>gitleaks, Semgrep, jscpd,<br/>PR size, new deps, binaries, tests"]
    D --> DEP["Dependencies<br/>dependency-review, pip-audit, npm audit"]
    D --> CQL["CodeQL"]
    REQ["label ai-review added<br/>(or AI reviewer requested)"] -.-> AI["ai-review action: PR-Agent<br/>on request, comments only"]
    PY --> R["reviewdog<br/>comments on changed lines"]
    TS --> R
    CPP --> R
    X --> R
    CQL --> R
    PY --> DEBT["debt count<br/>every finding, whole repo"]
    TS --> DEBT
    CPP --> DEBT
    X --> DEBT
    CQL --> DEBT
    R --> DEC["summary and decision<br/>summary comment · debt vs main · blocks only if enforce"]
    DEBT --> DEC
    DEP --> DEC
```

- Each tool runs **directly in a bash step**, or through a ready-made action from the GitHub Marketplace
  where a good one exists (see [docs/design.md](docs/design.md#marketplace-actions-considered)). There is
  no gate code between the tools and GitHub.
- Each tool scans the **whole repository once**, and its output is used twice:
  - **reviewdog** turns it into review comments, keeping only findings on lines the PR changed;
  - the **technical-debt count** keeps every finding. Each push to main saves a report, and each PR's
    summary shows whether the PR makes the whole repository's debt go up or down.
- Every check runs as a **block** group and a **warn** group. A block group's step fails when it finds
  something, and the job reports `blocked`. Warn groups only comment.
- The last steps post one summary comment, which lists the blocking checks that fired in each area. They
  fail the job only when `enforce` is on; blocking groups never stop the other checks.
- Formatting findings come as one-click **suggested fixes**.

Why it is built this way, and what changed from the first version: [docs/design.md](docs/design.md).

## Company policy and per-repo settings

| Level | Where | Examples |
| --- | --- | --- |
| **Company policy** (fixed) | [`configs/policy.env`](configs/policy.env) and the tool configs in `configs/` and `node/` | line length 100, single quotes, naming, which rules block, denied licences |
| **Per-repo settings** | the project's workflow file → `with:` | `enforce`, `max-nesting`, `max-complexity`, `max-params`, `max-statements`, `max-file-lines`, `size-limits-block`, `block-debt-increase`, `pr-size-*`, `coverage-min`, `codeql` |
| **Project architecture** | the tool's own config in the project | `.importlinter` (Python layers), `.dependency-cruiser.cjs` (TypeScript layers) |

```yaml
    steps:
      - uses: stasshy/quality-gate@v1
        with:
          enforce: true
          max-nesting: 5
          max-complexity: 12
```

Every check, its tool and whether it blocks: [code quality guide](docs/code-quality.md).

## Technical debt

- **Push to main:** the run's summary shows the whole repository's debt (totals per area, top rules, top
  files) and saves it as the `quality-gate-debt` artifact. One artifact per push gives the history.
- **Pull request:** the summary comment compares the repository after the PR with main's latest report:

  | Area | main | this PR | change |
  | --- | ---: | ---: | ---: |
  | python | 120 | 117 | -3 |
  | typescript | 64 | 66 | +2 |
  | **Total** | **184** | **183** | **-1** |

  An increase is a warning; `block-debt-increase: true` makes it block, so debt can only go down.
- The workflow file needs `push:` on the main branch, `actions: read` and `statuses: write` (the
  installer writes all three). **Projects set up before the action format:** run the installer again.

## Overrides

| Label | Effect |
| --- | --- |
| `large-pr` | PR-size Block becomes Warn |
| `deps-approved` | New-dependency Block becomes Warn |

Labels count only when added by someone with **admin** or **maintain** permission. For a single line, use
the tool's own suppression comment (`# noqa: RULE`, `// eslint-disable-next-line`, `// NOLINT`).

## AI review

The `ai-review` action runs PR-Agent on the semantic rules in [`configs/ai-rules.md`](configs/ai-rules.md)
(meaningful names, single responsibility, wrong layer, docstring accuracy, duplicated helpers, Zen of
Python). It never runs on its own:

- **Ask for it with a label:** in the PR's **Labels** menu, pick `ai-review` (the gate creates the label).
  The review is posted a minute or two later and the label is removed again. To review new commits, add
  it again.
- **Optional, like Copilot:** GitHub's Reviewers menu only lists people (user accounts with write
  access), so picking the AI there needs a second GitHub account, for example `qg-ai-reviewer`. Run the
  installer with `--ai-reviewer qg-ai-reviewer`, invite that account as a collaborator with *Write*
  access, and accept the invitation as that account. Then requesting it runs the review, and ↻
  (re-request) runs it again. With a token of that account as the secret `AI_REVIEWER_TOKEN`, the comments
  and the review come from it.
- **Once before merge:** with `require-ai-review` (default on), a review labels the PR `ai-reviewed` and
  turns the status check **quality-gate/ai-review** green. It stays green for later commits. While
  `enforce` is on and no review has run, the check is pending; make it required in Settings → Branches to
  block the merge.
- If the AI provider is busy, the action tries fallback models (for Gemini: `gemini-3.7-flash`, then
  `gemini-3.5-flash`) and retries once after a minute. If it still gets no answer, the job shows a warning,
  the `ai-review` label stays, and you can remove and add it again later.
- The AI never blocks on its findings. A project can replace the rules with
  `.github/quality-gate/ai-rules.md`.

Cost per review, and other AI reviewers compared: see [docs/design.md](docs/design.md).

## Repository layout

| Path | Contents |
| --- | --- |
| `action.yml` | The static gate action: per-repo inputs and every check, as short bash steps |
| `ai-review/action.yml` | The AI review action (PR-Agent when the AI reviewer is requested) |
| `configs/policy.env` | Company policy: style, which rules block, licences, who may override |
| `configs/` | Company configs: `ruff.toml`, `mypy.ini`, `clang-tidy.yaml`, `semgrep.yml`, `gitleaks.toml`, `ai-rules.md`, pinned Python tools |
| `scripts/gate-lib.sh` | Shared bash helpers for the steps: `comment_on_pr` (reviewdog) and the debt counting and reports |
| `node/` | Pinned ESLint/Prettier/tsc/jscpd/dependency-cruiser, `eslint.config.mjs`, `prettier.config.cjs`, `dependency-cruiser.cjs` |
| `docs/code-quality.md` | The rules: what is checked, by which tool, block or warn |
| `docs/design.md` | Why the gate is built this way |
| `install.sh` | Creates the workflow file in a project (`--key`, `--no-codeql`, `--enforce`, `--no-ai`, `--branch`) |
| `templates/caller-workflow.yml` | The workflow file projects add (the installer writes it) |
| `tests/` | `run_local.py` runs the action's bash steps on a local checkout; `sample-pr.sh` makes a test PR; `shellcheck_actions.py` lints the actions' bash |

## Changing the gate

1. Change the ruleset (`configs/policy.env`, a tool config) or a step in `action.yml`. Test locally:
   `bash tests/sample-pr.sh /tmp/sample && python tests/run_local.py /tmp/sample`
   (any checkout works; `QG_EVENT=push` simulates a push to main).
2. Merge to `main`, then move the tag: `git tag -f v1 && git push -f origin v1`.
   Every project on `@v1` gets the change on its next PR. Use `v2` for breaking changes.

## Not included yet

C++ sanitizers, React bundle-size limit, coverage for C++ and TypeScript, and a quality dashboard.
