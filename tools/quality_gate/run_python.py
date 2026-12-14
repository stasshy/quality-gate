"""Python job: ruff, ruff format, mypy, vulture, import cycles, import-linter, coverage."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from quality_gate import check_cycles
from quality_gate.common import (
    PY_EXT,
    Finding,
    added_files,
    base_ref,
    changed_files,
    filter_ext,
    format_diff_ranges,
    load_config,
    numbers_in,
    run,
    tool_available,
    write_findings,
    write_notes,
)
from quality_gate.rule_map import ruff_rule

RUFF_SELECT = [
    'E',
    'W',
    'F',
    'N',
    'D',
    'I',
    'C90',
    'ERA001',
    'T20',
    'TD003',
    'PLR0913',
    'PLR1702',
    'PLR2004',
    'E722',
    'BLE001',
    'S',
]


def ruff_config(config: dict) -> str:
    """Generate a ruff.toml from quality-gate.yml and return its path."""
    rules, style, paths = config['rules'], config['style'], config['paths']
    tests_globs = [f'{t.rstrip("/")}/**' for t in paths['python_tests']] + [
        '**/test_*.py',
        '**/*_test.py',
    ]
    per_file = '\n'.join(f'"{g}" = ["D", "S101", "PLR2004"]' for g in tests_globs)
    quotes = style['python_quotes']
    text = f"""
line-length = {style['line_length']}
indent-width = {style['indent']}
src = {json.dumps(paths['python_source'])}

[format]
quote-style = "{quotes}"

[lint]
preview = true
explicit-preview-rules = true
select = {json.dumps(RUFF_SELECT)}
ignore = ["D203", "D213", "E501"]  # quotes and wrapping belong to ruff format

[lint.per-file-ignores]
{per_file}

[lint.pydocstyle]
convention = "google"

[lint.flake8-quotes]
inline-quotes = "{quotes}"

[lint.mccabe]
max-complexity = {rules['complexity']['warn']}

[lint.pylint]
max-args = {rules['parameters']['warn']}
max-nested-blocks = {rules['nesting']['warn']}
"""
    path = Path(tempfile.mkdtemp()) / 'ruff.toml'
    path.write_text(text)
    return str(path)


def run_ruff(files: list[str], cfg_path: str, config: dict) -> list[Finding]:
    """Run ruff check and convert its JSON output."""
    out = run(
        ['ruff', 'check', '--no-fix', '--output-format', 'json', '--config', cfg_path, *files]
    ).stdout
    findings = []
    ticket = re.compile(config['rules']['todo-without-ticket']['ticket_pattern'])
    for item in json.loads(out or '[]'):
        code = item.get('code') or 'syntax'
        rule, hint = ruff_rule(code)
        if code == 'TD003' and ticket.search(item.get('message', '')):
            continue
        value = (
            numbers_in(item['message']) if rule in ('complexity', 'parameters', 'nesting') else None
        )
        start = item['location']['row']
        end = item.get('end_location', {}).get('row', start)
        level = None
        if rule == 'sast':
            level = 'medium'  # Bandit rules in ruff carry no severity; CodeQL decides high/critical
        findings.append(
            Finding(
                rule=rule,
                message=item['message'],
                tool='ruff',
                code=code,
                file=os.path.relpath(item['filename']),
                line=start,
                end_line=end if rule in ('complexity', 'parameters', 'nesting') else None,
                scope='line',
                value=value,
                severity_hint=hint,
                level=level,
            )
        )
    return findings


def run_ruff_format(files: list[str], cfg_path: str) -> list[Finding]:
    """Report the line ranges ruff format would change."""
    findings = []
    for path in files:
        original = Path(path).read_text()
        result = subprocess.run(
            ['ruff', 'format', '--config', cfg_path, '--stdin-filename', path, '-'],
            input=original,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            continue  # syntax errors are reported by ruff check
        for start, end in format_diff_ranges(original, result.stdout):
            findings.append(
                Finding(
                    rule='formatting',
                    tool='ruff format',
                    code='format',
                    file=path,
                    line=start,
                    end_line=end,
                    scope='range',
                    message=f'Lines {start}-{end} are not formatted. Run `ruff format {path}`.',
                )
            )
    return findings


MYPY_SOURCE = 'mypy'


def run_mypy(files: list[str], config: dict) -> list[Finding]:
    """Run mypy: strict for new files, normal for changed legacy files."""
    new = added_files()
    findings = []
    env = dict(os.environ, MYPYPATH=os.pathsep.join(config['paths']['python_source']))
    groups = [
        ([f for f in files if f in new], ['--strict']),
        ([f for f in files if f not in new], []),
    ]
    for group, extra in groups:
        if not group:
            continue
        cmd = [
            'mypy',
            '--output',
            'json',
            '--no-error-summary',
            '--ignore-missing-imports',
            '--follow-imports=silent',
            '--explicit-package-bases',
            *extra,
            *group,
        ]
        out = subprocess.run(cmd, capture_output=True, text=True, env=env).stdout
        for row in out.splitlines():
            try:
                item = json.loads(row)
            except json.JSONDecodeError:
                continue
            if item.get('severity') != 'error':
                continue
            findings.append(
                Finding(
                    rule='type-errors',
                    tool='mypy',
                    code=item.get('code') or 'error',
                    file=item['file'],
                    line=item['line'],
                    scope='line',
                    message=f'{item["message"]}' + (' (strict: new file)' if extra else ''),
                )
            )
    return findings


VULTURE_RE = re.compile(r'^(?P<file>.+?):(?P<line>\d+): (?P<msg>.+)$')


def run_vulture(files: list[str]) -> list[Finding]:
    """Run vulture for unused code."""
    out = run(['vulture', '--min-confidence', '80', *files]).stdout
    findings = []
    for row in out.splitlines():
        match = VULTURE_RE.match(row)
        if match:
            findings.append(
                Finding(
                    rule='dead-code',
                    tool='vulture',
                    code='unused',
                    file=match['file'],
                    line=int(match['line']),
                    scope='line',
                    message=match['msg'],
                )
            )
    return findings


def run_import_linter(config: dict) -> tuple[list[Finding], list[str]]:
    """Check layer boundaries with import-linter when layers are defined."""
    layers = config['architecture'].get('python_layers') or []
    if not layers or not config['rules']['import-boundaries'].get('enabled', True):
        return [], []
    root = layers[0].split('.')[0]
    ini = Path(tempfile.mkdtemp()) / '.importlinter'
    ini.write_text(
        f'[importlinter]\nroot_package = {root}\n\n'
        '[importlinter:contract:layers]\nname = Layers\ntype = layers\nlayers =\n'
        + ''.join(f'    {layer}\n' for layer in layers)
    )
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(config['paths']['python_source']))
    result = subprocess.run(
        ['lint-imports', '--config', str(ini), '--no-cache'],
        capture_output=True,
        text=True,
        env=env,
    )
    findings = []
    for row in result.stdout.splitlines():
        match = re.match(r'^-\s+(\S+)\s+->\s+(\S+)\s+\(l\.(\d+)', row.strip())
        if match:
            module = match.group(1)
            path = _module_file(module, config)
            findings.append(
                Finding(
                    rule='import-boundaries',
                    tool='import-linter',
                    code='layers',
                    file=path,
                    line=int(match.group(3)),
                    scope='line',
                    message=f'`{module}` imports `{match.group(2)}`, which is a higher layer.',
                )
            )
    notes = (
        []
        if result.returncode in (0, 1)
        else [f'import-linter failed: {result.stderr.strip()[:300]}']
    )
    return findings, notes


def _module_file(module: str, config: dict) -> str | None:
    for src in config['paths']['python_source']:
        for candidate in (
            Path(src, *module.split('.')).with_suffix('.py'),
            Path(src, *module.split('.'), '__init__.py'),
        ):
            if candidate.exists():
                return str(candidate)
    return None


def run_coverage(config: dict) -> tuple[list[Finding], list[str]]:
    """Run tests with coverage and report the share of changed lines covered (diff-cover)."""
    tests = [t for t in config['paths']['python_tests'] if Path(t).is_dir()]
    if not tests:
        return [], ['coverage: no test folder found, skipped']
    sources = [s for s in config['paths']['python_source'] if Path(s).is_dir()] or ['.']
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sources))
    cov = [f'--cov={s}' for s in sources]
    result = subprocess.run(
        ['python', '-m', 'pytest', '-q', *cov, '--cov-report=xml:qg-coverage.xml', *tests],
        capture_output=True,
        text=True,
        env=env,
    )
    findings = []
    if result.returncode not in (0, 5):
        findings.append(
            Finding(
                rule='type-errors',
                tool='pytest',
                code='tests-failed',
                scope='pr',
                severity_hint='block',
                message='Python tests failed. See the Python job log for details.',
            )
        )
    if not Path('qg-coverage.xml').exists():
        return findings, ['coverage: pytest produced no coverage report, skipped']
    report = Path(tempfile.mkdtemp()) / 'diff-cover.json'
    subprocess.run(
        [
            'diff-cover',
            'qg-coverage.xml',
            f'--compare-branch={base_ref()}',
            f'--format=json:{report}',
        ],
        capture_output=True,
        text=True,
    )
    if not report.exists():
        return findings, ['coverage: diff-cover produced no report, skipped']
    data = json.loads(report.read_text())
    percent = data.get('total_percent_covered')
    if percent is not None and data.get('total_num_lines', 0) > 0:
        findings.append(
            Finding(
                rule='coverage',
                tool='diff-cover',
                code='coverage',
                scope='pr',
                value=float(percent),
                message=f'{percent}% of changed Python lines are covered by tests.',
            )
        )
    return findings, []


def main() -> None:
    """Run every Python check on the changed Python files."""
    config = load_config()
    files = filter_ext(changed_files(), PY_EXT, config)
    findings: list[Finding] = []
    notes: list[str] = []
    if not files:
        write_findings(findings, 'python')
        return
    cfg = ruff_config(config)
    findings += run_ruff(files, cfg, config)
    findings += run_ruff_format(files, cfg)
    findings += run_mypy(files, config)
    if tool_available('vulture'):
        findings += run_vulture(files)
    findings += check_cycles.find_cycles(config, files)
    found, extra = run_import_linter(config)
    findings += found
    notes += extra
    if os.environ.get('QG_COVERAGE', 'true') == 'true':
        found, extra = run_coverage(config)
        findings += found
        notes += extra
    write_findings(findings, 'python')
    write_notes(notes, 'python')


if __name__ == '__main__':
    main()
