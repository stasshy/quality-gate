# quality-gate

A shared code quality gate for pull requests in GitHub Actions. It checks **Python, C++ and
TypeScript/React**, keeps findings on **changed lines only**, classifies each one as **Warn** or **Block**
from one rule file, explains every finding inline, and blocks the merge only on Block findings.

Any repository uses it with one small workflow file. Nothing else is copied.

## Use it in a project

1. **Get a Gemini API key** (for the AI review; free tier available):
   open <https://aistudio.google.com/apikey>, sign in with a Google account, click **Create API key**
   and copy it (it starts with `AIza`).

2. **Copy [`install.sh`](install.sh) into your project folder and run it:**

   ```bash
   bash install.sh --key
   ```

   It creates `.github/workflows/quality-gate.yml` (with your real main-branch name) and asks for the key
   (hidden). If the [GitHub CLI](https://cli.github.com) is installed and logged in (`gh auth login`), the
   key is stored as the repository secret `GEMINI_KEY`; otherwise the script prints the link where you paste
   it. The key is never written to a file.

3. **On GitHub, once:** Settings → Actions → General → Workflow permissions → *Read and write* → Save
   (the script prints the link), so the gate can comment on PRs.

4. **Commit the new file.** From then on, every PR is checked.

| Option | Effect |
| --- | --- |
| `--key` / `--key AIza...` | Store the Gemini key as `GEMINI_KEY` (asks if no value is given) |
| `--enforce` | Block findings fail the PR right away (default: shadow mode, report only) |
| `--no-ai` | No AI review, no key needed |
| `--branch NAME` | PRs into another branch than the default one |

Without a key the gate still runs every rule check; only the AI review is skipped. The Gemini free tier
allows only a few requests per minute: if AI reviews often say "unavailable", add billing in Google AI
Studio or comment `/review` on the PR a bit later.

No script? Copy [`templates/caller-workflow.yml`](templates/caller-workflow.yml) to
`.github/workflows/quality-gate.yml` yourself and add the `GEMINI_KEY` secret under Settings → Secrets and
variables → Actions.

The gate starts in **shadow mode**: every finding is reported, nothing is blocked. After tuning, set
`enforce: true` in `quality-gate.yml` and require the **gate / decision** check in Settings → Branches.
Folders are detected automatically; `quality-gate.yml` is only for tuning.

## How it works

```mermaid
flowchart TD
    PR["PR opened or updated"] --> D["Detect changed languages"]
    D --> PY["Python<br/>ruff, ruff format, mypy, vulture,<br/>import cycles, import-linter, coverage"]
    D --> TS["TypeScript/React<br/>ESLint, tsc strict, Prettier,<br/>knip, dependency-cruiser"]
    D --> CPP["C++<br/>compiler warnings, clang-tidy,<br/>clang-format, cppcheck, conventions"]
    D --> X["Cross-language<br/>lizard, jscpd, Semgrep, gitleaks,<br/>PR size, tests, binary files, new deps"]
    D --> DEP["Dependencies<br/>dependency-review, pip-audit, npm audit"]
    D --> CQL["CodeQL SAST"]
    PR --> AI["AI review: PR-Agent<br/>semantic rules, comments only"]
    PY --> C["Decision<br/>changed lines only · Warn or Block from quality-gate.yml<br/>override labels · enforce flag"]
    TS --> C
    CPP --> C
    X --> C
    DEP --> C
    CQL --> C
    C --> OUT["Inline comments · summary comment · check passes or blocks"]
```

- Each language job runs only when the PR touches that language. Jobs run in parallel.
- Every tool writes findings in one format; `classify.py` keeps findings on changed lines (functions if
  any of their lines changed; legacy files only for growth), applies severities, honours override labels,
  posts comments and decides.
- Inline comments follow one format:

  ```
  🔴 Block · function-length · `process_order()` is 142 lines long. (limit 100)
  Why: Long functions are hard to test and usually do several jobs.
  Fix: Extract each step (validation, calculation, saving) into its own well-named function.
  Read more: docs/code-quality.md#function-length
  ```

## The rules

34 rules, defined once in [`defaults/quality-gate.yml`](defaults/quality-gate.yml) and explained in the
[code quality guide](docs/code-quality.md). Tool configs (ruff, clang-tidy, ESLint, Prettier, clang-format,
Semgrep) are **generated from that file at run time**, so thresholds are never repeated.

A project overrides only what it needs in its own `quality-gate.yml`. Paths are optional; set them only
if auto-detection guesses wrong:

```yaml
enforce: true
paths:                  # optional, default: auto
  ts_root: web          # folder with package.json
  cpp_root: cpp         # folder with CMakeLists.txt
rules:
  function-length: {warn: 60, block: 120}
  debug-output: {enabled: false}
architecture:
  python_layers: [orders.api, orders.services, orders.domain]   # turns on import boundaries
```

## Overrides

| Label | Effect |
| --- | --- |
| `large-pr` | PR-size Block becomes Warn |
| `deps-approved` | New-dependency Block becomes Warn |

Labels count only when added by someone with **admin** or **maintain** permission (configurable). Others
are ignored and the summary says why. Developers react 👎 on a comment they disagree with, for tuning.

## AI review

PR-Agent runs on every PR with the semantic rules in [`defaults/ai-rules.md`](defaults/ai-rules.md)
(meaningful names, single responsibility, wrong layer, docstring accuracy, duplicated helpers, Zen of
Python). It posts a review and one-click fix suggestions, and never blocks. If the AI provider is busy or
over its rate limit, the job shows a warning instead of failing; comment `/review` to retry. Commands on a PR: `/review`,
`/improve`, `/describe`, `/ask "..."`. Choose the model with the `ai-provider` and `ai-model` inputs. A
project can replace the rules with `.github/quality-gate/ai-rules.md`.

## Teaching layer

`python -m quality_gate.init` writes these files into a project from the same rules:

| File | When it acts |
| --- | --- |
| `AGENTS.md` (+ `CLAUDE.md`) | While Claude, Copilot or Cursor writes code |
| `.pre-commit-config.yaml`, `.clang-format` | On every local commit (ruff, clang-format, Prettier, gitleaks) |
| `.github/copilot-instructions.md` | During Copilot review |
| [docs/code-quality.md](docs/code-quality.md) | After a finding (linked from every comment) |

`python -m quality_gate.init --check` reports files that no longer match the rules.

## Inputs

| Input | Default | Purpose |
| --- | --- | --- |
| `gate-ref` | `v1` | Tool version; keep equal to the `@ref` in `uses:` |
| `python-version` / `node-version` | `3.12` / `22` | Runtimes |
| `python-install-command` | auto | Installs project deps for mypy and coverage |
| `coverage` | `true` | Python coverage of changed lines (diff-cover) |
| `codeql` | `true` | CodeQL SAST |
| `ai-review` | `true` | PR-Agent semantic review |
| `ai-provider` / `ai-model` | `gemini` / `gemini/gemini-3.8-flash` | AI model |
| `ai-fallback-models` | `[]` | Models to try when the main one is busy |
| `ai-auto-describe` / `ai-auto-improve` | `false` / `true` | Automatic PR description and code suggestions |
| `license-deny` | GPL/AGPL family | Licenses that fail the dependency review |

## Repository layout

| Path | Contents |
| --- | --- |
| `.github/workflows/gate.yml` | The reusable workflow |
| `defaults/` | Rule catalog, teaching text, AI rules, Semgrep rules |
| `tools/quality_gate/` | One runner per job, `classify.py`, `init.py`, `teaching.py` |
| `node/` | Pinned ESLint/Prettier/knip/dependency-cruiser/jscpd and the ESLint config |
| `docs/code-quality.md` | Generated guide, one section per rule |
| `install.sh` | Creates the workflow file in a project |
| `templates/caller-workflow.yml` | The file projects add (the installer writes it) |
| `tests/` | Unit tests (`python -m pytest tests`) |

## Releasing a change

1. Change rules or code, run `python -m pytest tests` and `PYTHONPATH=tools python -m quality_gate.build_docs`.
2. Merge to `main`, then move the tag: `git tag -f v1 && git push -f origin v1`.
   Every project on `@v1` gets the change on its next PR. Use `v2` for breaking changes.

## Not included yet (plan phase 8)

C++ sanitizers, React bundle-size limit, coverage for C++ and TypeScript, and the quality dashboard. Every
run uploads `quality-gate-results` (JSON) as a workflow artifact for that dashboard.
