"""Map each tool's codes to a rule ID from quality-gate.yml, with a severity hint for 'auto' rules."""

from __future__ import annotations

# ----------------------------------------------------------------- ruff for Python
# Exact codes are matched first, then prefixes. Each value is a rule and a severity hint.
RUFF_EXACT = {
    'C901': ('complexity', None),
    'PLR0913': ('parameters', None),
    'PLR0917': ('parameters', None),
    'PLR1702': ('nesting', None),
    'ERA001': ('commented-out-code', None),
    'TD003': ('todo-without-ticket', None),
    'PLR2004': ('magic-numbers', None),
    'E722': ('exception-handling', 'block'),
    'S110': ('exception-handling', 'block'),
    'S112': ('exception-handling', 'block'),
    'BLE001': ('exception-handling', 'warn'),
    'E501': ('formatting', None),
    'F401': ('dead-code', None),
    'F841': ('dead-code', None),
}
RUFF_PREFIX = [
    ('N', 'naming'),
    ('D', 'docstrings'),
    ('T20', 'debug-output'),
    ('Q', 'formatting'),
    ('I', 'formatting'),
    ('S', 'sast'),
    ('F', 'type-errors'),  # undefined names and similar pyflakes errors
]


def ruff_rule(code: str) -> tuple[str, str | None]:
    """Return (rule, severity_hint) for a ruff code."""
    if code in RUFF_EXACT:
        return RUFF_EXACT[code]
    for prefix, rule in RUFF_PREFIX:
        if code.startswith(prefix):
            return rule, None
    return 'type-errors', None


# ----------------------------------------------------------------- clang-tidy for C++
TIDY_EXACT = {
    'readability-function-cognitive-complexity': ('complexity', None),
    'readability-identifier-naming': ('naming', None),
    'readability-magic-numbers': ('magic-numbers', None),
    'cppcoreguidelines-avoid-magic-numbers': ('magic-numbers', None),
    'bugprone-empty-catch': ('exception-handling', 'block'),
    'modernize-use-trailing-return-type': ('cpp-conventions', None),
    'clang-diagnostic-unused-variable': ('dead-code', None),
    'clang-diagnostic-unused-parameter': ('dead-code', None),
    'clang-diagnostic-unused-function': ('dead-code', None),
}
TIDY_PREFIX = [
    ('misc-unused-', 'dead-code', None),
    ('bugprone-', 'cpp-bugs', 'block'),
    ('cppcoreguidelines-', 'cpp-safety', None),
    ('google-readability-casting', 'cpp-safety', None),
    ('modernize-', 'cpp-modernization', None),
    ('clang-analyzer-', 'cpp-bugs', 'block'),
    ('clang-diagnostic-', 'type-errors', None),
]


def tidy_rule(check: str) -> tuple[str, str | None]:
    """Return (rule, severity_hint) for a clang-tidy check name."""
    if check in TIDY_EXACT:
        return TIDY_EXACT[check]
    for prefix, rule, hint in TIDY_PREFIX:
        if check.startswith(prefix):
            return rule, hint
    return 'cpp-bugs', 'warn'


# ----------------------------------------------------------------- ESLint for TypeScript and React
ESLINT_EXACT = {
    'complexity': ('complexity', None),
    'sonarjs/cognitive-complexity': ('complexity', None),
    'max-params': ('parameters', None),
    'max-depth': ('nesting', None),
    '@typescript-eslint/naming-convention': ('naming', None),
    'id-denylist': ('vague-names', None),
    'no-console': ('debug-output', None),
    'no-warning-comments': ('todo-without-ticket', None),
    '@typescript-eslint/no-magic-numbers': ('magic-numbers', None),
    'no-empty': ('exception-handling', 'block'),
    'sonarjs/no-commented-code': ('commented-out-code', None),
    'react-hooks/rules-of-hooks': ('react-hooks', 'block'),
    'react-hooks/exhaustive-deps': ('react-hooks', 'warn'),
    '@typescript-eslint/no-explicit-any': ('type-errors', None),
    '@typescript-eslint/no-unused-vars': ('dead-code', None),
}


def eslint_rule(rule_id: str | None) -> tuple[str, str | None]:
    """Return (rule, severity_hint) for an ESLint rule ID."""
    if not rule_id:
        return 'type-errors', None  # parse errors
    if rule_id in ESLINT_EXACT:
        return ESLINT_EXACT[rule_id]
    if rule_id.startswith('jsx-a11y/'):
        return 'react-a11y', None
    if rule_id.startswith('react-hooks/'):
        return 'react-hooks', 'warn'
    return 'type-errors', 'warn'


# ----------------------------------------------------------------- cppcheck
def cppcheck_rule(severity: str) -> tuple[str, str | None]:
    """Return (rule, severity_hint) for a cppcheck severity."""
    if severity in ('error', 'warning'):
        return 'cpp-bugs', 'block'
    return 'cpp-bugs', 'warn'
