"""Generate the teaching layer from quality-gate.yml so every artifact states the same rules.

Outputs: docs/code-quality.md, AGENTS.md, CLAUDE.md, .github/copilot-instructions.md, .pre-commit-config.yaml,
.clang-format. Used by `init` for projects and by the gate repo for its own docs.
"""

from __future__ import annotations

from quality_gate.common import DEFAULTS_DIR

SECTIONS = [
    ('Size', ['file-length', 'function-length', 'complexity', 'parameters', 'nesting']),
    ('Naming', ['naming', 'vague-names']),
    ('Style and types', ['formatting', 'type-errors', 'docstrings']),
    (
        'Leftovers',
        ['dead-code', 'commented-out-code', 'debug-output', 'todo-without-ticket', 'magic-numbers'],
    ),
    ('Errors', ['exception-handling']),
    ('Duplication and architecture', ['duplication', 'import-boundaries', 'circular-dependencies']),
    ('C++', ['cpp-safety', 'cpp-bugs', 'cpp-modernization', 'cpp-conventions']),
    ('React', ['react-hooks', 'react-a11y']),
    ('Security', ['secrets', 'sast']),
    ('Dependencies', ['new-dependency', 'vulnerable-dependency', 'license']),
    ('Tests', ['coverage', 'source-without-tests']),
    ('PR hygiene', ['pr-size', 'binary-files']),
]


def severity_text(cfg: dict) -> str:
    """Human-readable Warn/Block description for one rule."""
    if cfg.get('enabled', True) is False:
        return 'Off'
    if 'levels' in cfg:
        return (
            f'Warn: {", ".join(cfg["levels"]["warn"])} · Block: {", ".join(cfg["levels"]["block"])}'
        )
    if 'warn_below' in cfg:
        return f'Warn below {cfg["warn_below"]}%'
    if 'warn' in cfg and 'block' in cfg:
        return f'Warn above {cfg["warn"]} · Block above {cfg["block"]}'
    return {'block': 'Block', 'warn': 'Warn', 'auto': 'Warn or Block (depends on the finding)'}[
        cfg.get('severity', 'warn')
    ]


def code_quality_md(config: dict, meta: dict) -> str:
    """docs/code-quality.md: one section per rule with what, why, examples and fix."""
    out = [
        '# Code quality guide',
        '',
        'Every finding of the quality gate links to a section of this page. Each section says what the rule',
        'checks, why it matters and how to fix it. Thresholds come from `quality-gate.yml`.',
        '',
        '| Rule | Severity |',
        '| --- | --- |',
    ]
    for _, rules in SECTIONS:
        for rule in rules:
            out.append(
                f'| [{meta[rule]["title"]}](#{rule}) | {severity_text(config["rules"][rule])} |'
            )
    for title, rules in SECTIONS:
        out += ['', f'## {title}']
        for rule in rules:
            info, cfg = meta[rule], config['rules'][rule]
            tools = ', '.join(
                f'{lang}: {tool}' if lang != 'all' else str(tool)
                for lang, tool in info['tools'].items()
            )
            out += [
                '',
                f'### {rule}',
                '',
                f'**{info["title"]}** · {severity_text(cfg)}',
                '',
                f'**What:** {info["what"]}',
                '',
                f'**Why:** {info["why"]}',
                '',
                f'**Fix:** {info["fix"]}',
                '',
                f'**Checked by:** {tools}',
            ]
            if info.get('bad'):
                out += ['', 'Bad:', '', '```', info['bad'], '```']
            if info.get('good'):
                out += ['', 'Good:', '', '```', info['good'], '```']
    out += [
        '',
        '## Overrides',
        '',
        f'- `{config["labels"]["large_pr"]}`: allows a PR above the PR-size Block limit.',
        f'- `{config["labels"]["deps_approved"]}`: allows new dependencies.',
        f'- Only people with {"/".join(config["labels"]["allowed_permissions"])} permission can apply them; '
        'labels added by others are ignored.',
        '- Disagree with a finding? React with 👎 on the comment so the rule can be tuned.',
        '',
    ]
    return '\n'.join(out)


def rules_short(config: dict) -> list[str]:
    """The rules in short form for AI coding tools."""
    r, s = config['rules'], config['style']
    return [
        f'- Keep files under {r["file-length"]["warn"]} lines by splitting them by responsibility. '
        f'Never grow a file that is already over {r["file-length"]["block"]} lines.',
        f'- Keep functions under {r["function-length"]["warn"]} lines, complexity under {r["complexity"]["warn"]}, '
        f'at most {r["parameters"]["warn"]} parameters and nesting depth {r["nesting"]["warn"]}.',
        f'- Lines up to {s["line_length"]} characters, {s["indent"]} spaces per indent, {s["python_quotes"]} quotes '
        'in Python and TypeScript.',
        '- Python: PEP 8, snake_case, Google-style docstrings on public API, type hints on new code.',
        '- C++: snake_case functions, trailing return type (`auto f() -> int`), `#pragma once`, local includes before '
        'global ones, no raw new/delete, no C-style casts.',
        '- TypeScript/React: camelCase, PascalCase components and types, no `any`, follow the rules of hooks, '
        'accessible JSX (alt text, labels, real buttons).',
        '- Never add a dependency without asking first; reuse existing helpers before writing new ones.',
        '- No print/console.log/std::cout, no commented-out code, no TODO without a ticket (ABC-123), '
        'no magic numbers, no empty or bare catch blocks.',
        '- Names say what a value is: never data2, temp, foo or x outside short loops.',
        '- Every source change comes with a test change. Keep PRs under '
        f'{r["pr-size"]["warn"]} changed lines.',
        '- Never commit secrets, build output, minified bundles or files over 1 MB.',
    ]


def agents_md(config: dict, docs_url: str) -> str:
    """AGENTS.md: short rules for Claude, Copilot, Cursor and other AI coding tools."""
    return '\n'.join(
        [
            '# Rules for AI coding tools',
            '',
            'This repository is checked by a quality gate on every pull request. Code that breaks these rules is',
            'blocked or commented on, so follow them while writing code.',
            '',
            *rules_short(config),
            '',
            'Before you finish: run the formatter, run the tests, and keep the change small.',
            '',
            f'Every rule is explained in the [code quality guide]({docs_url}). The thresholds live in `quality-gate.yml`.',
            '',
        ]
    )


def claude_md() -> str:
    """CLAUDE.md that points to AGENTS.md."""
    return '# Claude instructions\n\nFollow the rules in [AGENTS.md](AGENTS.md). They are enforced by the quality gate.\n'


def copilot_md(config: dict, docs_url: str) -> str:
    """Copilot review instructions: the same rules plus what static tools cannot judge."""
    semantic = (DEFAULTS_DIR / 'ai-rules.md').read_text()
    return '\n'.join(
        [
            '# Copilot review instructions',
            '',
            'Static tools in the quality gate already enforce these rules; mention them only if the gate missed one:',
            '',
            *rules_short(config),
            '',
            '## What to review',
            '',
            semantic,
            '',
            f'Link findings to the [code quality guide]({docs_url}).',
            '',
        ]
    )


def clang_format(config: dict) -> str:
    """.clang-format generated from the style section."""
    s = config['style']
    return (
        f'# Generated from quality-gate.yml\nBasedOnStyle: Google\nIndentWidth: {s["indent"]}\n'
        f'ColumnLimit: {s["line_length"]}\nAccessModifierOffset: -2\nIncludeBlocks: Regroup\n'
        "IncludeCategories:\n  - Regex: '^\"'\n    Priority: 1\n  - Regex: '^<'\n    Priority: 2\n"
        'SortIncludes: CaseSensitive\n'
    )


def precommit_yaml(config: dict) -> str:
    """.pre-commit-config.yaml: format and check staged files before every commit."""
    s = config['style']
    ruff_cfg = [
        f'--config=line-length={s["line_length"]}',
        f'--config=format.quote-style="{s["python_quotes"]}"',
    ]
    return f"""# Generated from quality-gate.yml. Install once: pip install pre-commit && pre-commit install
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.16.9
    hooks:
      - id: ruff
        args: [--fix, --select=I,F401, {', '.join(ruff_cfg[:1])}]
      - id: ruff-format
        args: [{', '.join(ruff_cfg)}]
  - repo: https://github.com/pre-commit/mirrors-clang-format
    rev: v18.1.8
    hooks:
      - id: clang-format
        types_or: [c, c++]
  - repo: local
    hooks:
      - id: prettier
        name: prettier
        entry: npx --yes prettier@3.10.3 --write --print-width {s['line_length']} --tab-width {s['indent']} --single-quote --ignore-unknown
        language: system
        types_or: [javascript, jsx, ts, tsx]
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.30.1
    hooks:
      - id: gitleaks
"""
