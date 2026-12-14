# Code quality guide

Every finding of the quality gate links to a section of this page. Each section says what the rule
checks, why it matters and how to fix it. Thresholds come from `quality-gate.yml`.

| Rule | Severity |
| --- | --- |
| [File length](#file-length) | Warn above 500 · Block above 1000 |
| [Function length](#function-length) | Warn above 50 · Block above 100 |
| [Cyclomatic and cognitive complexity](#complexity) | Warn above 10 · Block above 15 |
| [Number of parameters](#parameters) | Warn above 5 · Block above 8 |
| [Nesting depth](#nesting) | Warn above 4 · Block above 6 |
| [Naming conventions](#naming) | Block |
| [Vague names](#vague-names) | Warn |
| [Formatting](#formatting) | Block |
| [Type errors](#type-errors) | Block |
| [Docstrings on public API](#docstrings) | Warn |
| [Dead code](#dead-code) | Warn |
| [Commented-out code](#commented-out-code) | Warn |
| [Debug output](#debug-output) | Warn |
| [TODO without a ticket](#todo-without-ticket) | Warn |
| [Magic numbers](#magic-numbers) | Warn |
| [Exception handling](#exception-handling) | Warn or Block (depends on the finding) |
| [Duplicated code](#duplication) | Warn |
| [Import boundaries](#import-boundaries) | Block |
| [Circular dependencies](#circular-dependencies) | Block |
| [C++ safety](#cpp-safety) | Warn |
| [C++ suspicious patterns](#cpp-bugs) | Warn or Block (depends on the finding) |
| [C++ modernization](#cpp-modernization) | Warn |
| [C++ team conventions](#cpp-conventions) | Block |
| [React hooks rules](#react-hooks) | Warn or Block (depends on the finding) |
| [React accessibility](#react-a11y) | Warn |
| [Secrets](#secrets) | Block |
| [Security issues (SAST)](#sast) | Warn: medium · Block: high, critical |
| [New dependency](#new-dependency) | Block |
| [Vulnerable dependency](#vulnerable-dependency) | Warn: moderate, medium, unknown · Block: high, critical |
| [Dependency license](#license) | Block |
| [Coverage of changed lines](#coverage) | Warn below 80% |
| [Source changed without tests](#source-without-tests) | Warn |
| [PR size](#pr-size) | Warn above 400 · Block above 1000 |
| [Generated or binary files](#binary-files) | Block |

## Size

### file-length

**File length** · Warn above 500 · Block above 1000

**What:** Files must stay under the line limit. A legacy file already over the limit must not grow.

**Why:** Long files mix several responsibilities and are hard to navigate, review and test.

**Fix:** Split the file by responsibility (for example models, services, helpers) before adding more code.

**Checked by:** check_pr.py

### function-length

**Function length** · Warn above 50 · Block above 100

**What:** Functions must stay under the line limit.

**Why:** Long functions are hard to test and usually do several jobs.

**Fix:** Extract each step (validation, calculation, saving) into its own well-named function.

**Checked by:** lizard

### complexity

**Cyclomatic and cognitive complexity** · Warn above 10 · Block above 15

**What:** The number of independent paths (branches, loops, boolean operators) in a function.

**Why:** Complex functions hide bugs and need many tests to cover every path.

**Fix:** Use early returns, split the function, or replace condition chains with a lookup table.

**Checked by:** python: ruff C901, cpp: clang-tidy readability-function-cognitive-complexity, typescript: ESLint complexity + sonarjs/cognitive-complexity

Bad:

```
if a:
    if b:
        if c:
            ...
```

Good:

```
if not (a and b and c):
    return
...
```

### parameters

**Number of parameters** · Warn above 5 · Block above 8

**What:** Functions must not take too many parameters.

**Why:** Long parameter lists are easy to call in the wrong order and usually mean the function does too much.

**Fix:** Group related values into a dataclass, struct or options object, or split the function.

**Checked by:** python: ruff PLR0913, cpp: clang-tidy readability-function-size, typescript: ESLint max-params

### nesting

**Nesting depth** · Warn above 4 · Block above 6

**What:** Blocks (if, for, while, try) must not be nested too deeply.

**Why:** Deep nesting is hard to read and to reason about.

**Fix:** Use guard clauses and early returns, or move the inner block into its own function.

**Checked by:** python: ruff PLR1702, cpp: clang-tidy readability-function-size, typescript: ESLint max-depth

## Naming

### naming

**Naming conventions** · Block

**What:** Names follow the language convention (snake_case functions in Python and C++, camelCase in TypeScript, PascalCase types).

**Why:** Consistent names make code predictable to read and search.

**Fix:** Rename to the convention; your editor's rename refactoring updates every use.

**Checked by:** python: ruff N, cpp: clang-tidy readability-identifier-naming, typescript: @typescript-eslint/naming-convention

Bad:

```
def getReportTotal(): ...
```

Good:

```
def get_report_total(): ...
```

### vague-names

**Vague names** · Warn

**What:** Names such as data2, temp, foo or x (outside short loops) say nothing about the value.

**Why:** Readers must open the code to learn what a vague name holds.

**Fix:** Name the value for what it is, for example orders, unit_price, retry_count.

**Checked by:** python: Semgrep, cpp: Semgrep, typescript: ESLint id-denylist

## Style and types

### formatting

**Formatting** · Block

**What:** Code matches the formatter output (line length, quotes, indentation, include order).

**Why:** Formatting differences create noisy diffs and pointless review comments.

**Fix:** Run the formatter (ruff format, clang-format, prettier). The pre-commit hook does it automatically.

**Checked by:** python: ruff format, cpp: clang-format, typescript: Prettier

### type-errors

**Type errors** · Block

**What:** Changed code must type-check (mypy, tsc strict, compiler warnings as errors).

**Why:** Type errors are bugs found before the code runs.

**Fix:** Fix the type at its source; avoid `Any`, `any` and casts that hide the problem.

**Checked by:** python: mypy, cpp: compiler warnings, typescript: tsc --strict, no-explicit-any: None

### docstrings

**Docstrings on public API** · Warn

**What:** Public modules, classes and functions have a Google-style docstring.

**Why:** Docstrings tell callers what a function does without reading its body.

**Fix:** Add a one-line summary, then Args:, Returns: and Raises: sections as needed.

**Checked by:** python: ruff D (google convention)

## Leftovers

### dead-code

**Dead code** · Warn

**What:** Unused functions, variables, imports, exports and files.

**Why:** Dead code misleads readers and must still be maintained.

**Fix:** Delete it. Version control keeps the history if you need it back.

**Checked by:** python: vulture, cpp: clang-tidy misc-unused-* and -Wunused, typescript: knip

### commented-out-code

**Commented-out code** · Warn

**What:** Blocks of code left in comments.

**Why:** Nobody knows whether it is still needed, so it stays forever.

**Fix:** Delete it. Use version control to bring old code back.

**Checked by:** python: ruff ERA001, cpp: Semgrep, typescript: sonarjs/no-commented-code

### debug-output

**Debug output** · Warn

**What:** print, console.log, std::cout and printf left in production code.

**Why:** Debug output leaks data, pollutes logs and slows code down.

**Fix:** Remove it, or use the project's logger with the right level.

**Checked by:** python: ruff T20, cpp: Semgrep, typescript: ESLint no-console

### todo-without-ticket

**TODO without a ticket** · Warn

**What:** TODO and FIXME comments must reference a ticket (ABC-123, #123 or a URL).

**Why:** TODOs without a ticket are never planned and never done.

**Fix:** Create a ticket and add its ID, for example "TODO(ABC-123) make this faster".

**Checked by:** python: ruff TD003, cpp: Semgrep, typescript: ESLint no-warning-comments

### magic-numbers

**Magic numbers** · Warn

**What:** Unexplained numeric literals in logic.

**Why:** A bare 1.24 or 86400 hides its meaning and is easy to change in one place only.

**Fix:** Give the value a named constant, for example VAT_RATE = 0.24.

**Checked by:** python: ruff PLR2004, cpp: clang-tidy readability-magic-numbers, typescript: @typescript-eslint/no-magic-numbers

## Errors

### exception-handling

**Exception handling** · Warn or Block (depends on the finding)

**What:** No bare or empty catch blocks; broad catches are flagged.

**Why:** Swallowed errors hide failures and make bugs very hard to find.

**Fix:** Catch the specific exception you expect and log or handle it; let the rest propagate.

**Checked by:** python: ruff E722 BLE001 S110, cpp: clang-tidy bugprone-empty-catch, typescript: ESLint no-empty

Bad:

```
try:
    send()
except:
    pass
```

Good:

```
try:
    send()
except SMTPException:
    logger.exception('email failed')
```

## Duplication and architecture

### duplication

**Duplicated code** · Warn

**What:** Blocks of 10 or more lines copied elsewhere in the repository.

**Why:** Copies drift apart; a bug fixed in one copy stays in the others.

**Fix:** Reuse the existing code or extract a shared helper.

**Checked by:** jscpd

### import-boundaries

**Import boundaries** · Block

**What:** Lower layers must not import higher layers (once layers are defined in quality-gate.yml).

**Why:** Keeps the architecture clean and modules replaceable.

**Fix:** Move the shared code down a layer, or depend on an interface instead.

**Checked by:** python: import-linter, typescript: dependency-cruiser

### circular-dependencies

**Circular dependencies** · Block

**What:** Modules that import each other directly or through a chain.

**Why:** Cycles cause import-order bugs and make modules impossible to use separately.

**Fix:** Move the shared part into a third module that both import.

**Checked by:** python: check_cycles.py, typescript: dependency-cruiser no-circular

## C++

### cpp-safety

**C++ safety** · Warn

**What:** Raw new/delete, owning raw pointers and C-style casts.

**Why:** Manual memory management and unchecked casts cause leaks and undefined behaviour.

**Fix:** Use std::unique_ptr / std::make_unique and static_cast.

**Checked by:** cpp: clang-tidy cppcoreguidelines-*

### cpp-bugs

**C++ suspicious patterns** · Warn or Block (depends on the finding)

**What:** Patterns that are very likely bugs (bugprone-* checks, cppcheck errors).

**Why:** These usually crash or misbehave at runtime.

**Fix:** Follow the check's explanation; the linked clang-tidy docs show the correct pattern.

**Checked by:** cpp: clang-tidy bugprone-*, cppcheck: None

### cpp-modernization

**C++ modernization** · Warn

**What:** Older idioms with a safer modern replacement (nullptr, override, range-for, auto).

**Why:** Modern idioms are safer and clearer.

**Fix:** Apply the suggested modern form; clang-tidy --fix can do most of it.

**Checked by:** cpp: clang-tidy modernize-*

### cpp-conventions

**C++ team conventions** · Block

**What:** Headers use #pragma once; functions use a trailing return type.

**Why:** Our C++ conventions page requires both, so the codebase stays uniform.

**Fix:** Add #pragma once at the top of the header; write `auto f() -> int` instead of `int f()`.

**Checked by:** cpp: check_cpp_conventions.py, clang-tidy modernize-use-trailing-return-type: None

## React

### react-hooks

**React hooks rules** · Warn or Block (depends on the finding)

**What:** Hooks are called unconditionally at the top level, with complete dependency lists.

**Why:** Breaking the rules of hooks causes stale state and hard-to-reproduce bugs.

**Fix:** Move hooks out of conditions and loops; add every used value to the dependency array.

**Checked by:** typescript: react-hooks/rules-of-hooks, react-hooks/exhaustive-deps: None

### react-a11y

**React accessibility** · Warn

**What:** JSX follows accessibility rules (alt text, labels, keyboard handlers).

**Why:** Inaccessible UI excludes users and can be a legal risk.

**Fix:** Add the missing alt, label or role; use a real <button> for clickable elements.

**Checked by:** typescript: eslint-plugin-jsx-a11y

## Security

### secrets

**Secrets** · Block

**What:** API keys, passwords and tokens committed to the repository.

**Why:** Anyone with read access can use a leaked secret, and git history keeps it forever.

**Fix:** Remove it, rotate the secret immediately, and load it from an environment variable or secret store.

**Checked by:** gitleaks

### sast

**Security issues (SAST)** · Warn: medium · Block: high, critical

**What:** Code patterns with known security risks (injection, unsafe deserialization, weak crypto).

**Why:** These are exploitable vulnerabilities.

**Fix:** Follow the linked CodeQL or Bandit explanation for the safe pattern.

**Checked by:** python: ruff S (Bandit rules) + CodeQL, cpp: CodeQL, typescript: CodeQL

## Dependencies

### new-dependency

**New dependency** · Block

**What:** A new package was added to a manifest (requirements, pyproject, package.json, vcpkg, conan).

**Why:** Every dependency adds security, license and maintenance cost.

**Fix:** Check if existing code or the standard library already covers it; otherwise ask a tech lead to add the deps-approved label.

**Checked by:** check_pr.py + dependency-review-action

### vulnerable-dependency

**Vulnerable dependency** · Warn: moderate, medium, unknown · Block: high, critical

**What:** A dependency with a known security advisory.

**Why:** Known vulnerabilities are the easiest way into a system.

**Fix:** Upgrade to the fixed version listed in the advisory.

**Checked by:** python: dependency-review-action + pip-audit, cpp: dependency-review-action, typescript: dependency-review-action + npm audit

### license

**Dependency license** · Block

**What:** A dependency with a license that is not allowed (for example GPL or AGPL).

**Why:** Copyleft licenses can force you to publish your own code.

**Fix:** Choose an alternative package with a permissive license (MIT, BSD, Apache-2.0).

**Checked by:** dependency-review-action

## Tests

### coverage

**Coverage of changed lines** · Warn below 80%

**What:** Share of changed lines executed by tests.

**Why:** Untested changes are where regressions come from.

**Fix:** Add tests that execute the new lines.

**Checked by:** python: diff-cover + coverage.py

### source-without-tests

**Source changed without tests** · Warn

**What:** Source files changed but no test file changed.

**Why:** Behaviour changes without tests are unverified.

**Fix:** Add or update a test that covers the change.

**Checked by:** check_pr.py

## PR hygiene

### pr-size

**PR size** · Warn above 400 · Block above 1000

**What:** Total changed lines in the PR.

**Why:** Large PRs get shallow reviews and hide bugs.

**Fix:** Split the PR into smaller ones that each make sense on their own, or ask a tech lead for the large-pr label.

**Checked by:** check_pr.py

### binary-files

**Generated or binary files** · Block

**What:** Build output, minified bundles, compiled files or files over 1 MB.

**Why:** Generated files bloat the repository and cause merge conflicts.

**Fix:** Remove the file and add its folder or pattern to .gitignore.

**Checked by:** check_pr.py

## Overrides

- `large-pr`: allows a PR above the PR-size Block limit.
- `deps-approved`: allows new dependencies.
- Only people with admin/maintain permission can apply them; labels added by others are ignored.
- Disagree with a finding? React with 👎 on the comment so the rule can be tuned.
