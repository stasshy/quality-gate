"""TypeScript/React job: ESLint, tsc --strict, Prettier, knip, dependency-cruiser."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from quality_gate.check_pr import is_test
from quality_gate.common import (
    GATE_DIR,
    TS_EXT,
    Finding,
    changed_files,
    filter_ext,
    format_diff_ranges,
    is_ignored,
    load_config,
    run,
    write_findings,
    write_notes,
)
from quality_gate.rule_map import eslint_rule

NODE_DIR = GATE_DIR / 'node'
BIN = NODE_DIR / 'node_modules' / '.bin'


def repo_path(root: str, path: str) -> str:
    """Return a path relative to the repo root from one relative to (or absolute under) the TS root."""
    full = path if os.path.isabs(path) else os.path.join(root, path)
    return os.path.relpath(os.path.realpath(full), os.path.realpath('.'))


def install_project(root: str) -> list[str]:
    """Install the project's own dependencies so tsc, knip and dependency-cruiser can resolve imports."""
    if os.environ.get('QG_SKIP_NPM_INSTALL') == 'true' or not Path(root, 'package.json').exists():
        return []
    if Path(root, 'node_modules').is_dir():
        return []
    lock = Path(root, 'package-lock.json').exists()
    cmd = ['npm', 'ci' if lock else 'install', '--no-audit', '--no-fund', '--ignore-scripts']
    result = run(cmd, cwd=root)
    return (
        []
        if result.returncode == 0
        else [f'TypeScript: `{" ".join(cmd)}` failed; type checks may be incomplete.']
    )


def run_eslint(root: str, files: list[str], config: dict) -> list[Finding]:
    """Run ESLint with the gate's flat config."""
    rules = config['rules']
    options = {
        'complexity': rules['complexity']['warn'],
        'params': rules['parameters']['warn'],
        'depth': rules['nesting']['warn'],
        'denylist': [n for n in rules['vague-names']['names'] if len(n) > 1],
    }
    env = dict(os.environ, QG_ESLINT_OPTIONS=json.dumps(options))
    rel = [os.path.relpath(f, root) for f in files]
    cmd = [
        str(BIN / 'eslint'),
        '--config',
        str(NODE_DIR / 'eslint.config.mjs'),
        '--format',
        'json',
        '--no-warn-ignored',
        *rel,
    ]
    result = subprocess.run(cmd, cwd=root, capture_output=True, text=True, env=env)
    try:
        data = json.loads(result.stdout or '[]')
    except json.JSONDecodeError:
        return [
            Finding(
                rule='type-errors',
                tool='eslint',
                code='crash',
                scope='pr',
                severity_hint='warn',
                message=f'ESLint could not run: {result.stderr.strip()[:300]}',
            )
        ]
    ticket = re.compile(rules['todo-without-ticket']['ticket_pattern'])
    findings = []
    for entry in data:
        path = repo_path(root, entry['filePath'])
        for msg in entry['messages']:
            rule_id = msg.get('ruleId')
            if rule_id == 'no-warning-comments' and ticket.search(msg['message']):
                continue
            rule, hint = eslint_rule(rule_id)
            value = None
            if rule in ('complexity', 'parameters', 'nesting'):
                numbers = re.findall(r'\d+', msg['message'])
                value = float(numbers[0]) if numbers else None
                if rule_id == 'sonarjs/cognitive-complexity' and len(numbers) > 1:
                    value = float(numbers[0])
            findings.append(
                Finding(
                    rule=rule,
                    tool='eslint',
                    code=rule_id or 'parse-error',
                    file=path,
                    line=msg.get('line'),
                    end_line=msg.get('endLine'),
                    scope='line',
                    value=value,
                    severity_hint=hint,
                    message=msg['message'],
                )
            )
    return findings


TSC_RE = re.compile(
    r'^(?P<file>.+?)\((?P<line>\d+),(?P<col>\d+)\): error (?P<code>TS\d+): (?P<msg>.*)$'
)


def run_tsc(root: str) -> list[Finding]:
    """Type-check the project with tsc in strict mode."""
    if not Path(root, 'tsconfig.json').exists():
        return []
    project_tsc = Path(root, 'node_modules', '.bin', 'tsc').resolve()
    tsc = str(project_tsc) if project_tsc.exists() else str(BIN / 'tsc')
    result = run(
        [tsc, '--noEmit', '--pretty', 'false', '--strict', '-p', 'tsconfig.json'], cwd=root
    )
    findings = []
    for row in result.stdout.splitlines():
        match = TSC_RE.match(row)
        if match:
            findings.append(
                Finding(
                    rule='type-errors',
                    tool='tsc',
                    code=match['code'],
                    file=repo_path(root, match['file']),
                    line=int(match['line']),
                    scope='line',
                    message=match['msg'],
                )
            )
    return findings


def prettier_config(root: str, config: dict) -> str | None:
    """Return a generated Prettier config path if the project has none."""
    names = [
        '.prettierrc',
        '.prettierrc.json',
        '.prettierrc.yml',
        '.prettierrc.yaml',
        '.prettierrc.js',
        '.prettierrc.cjs',
        '.prettierrc.mjs',
        'prettier.config.js',
        'prettier.config.mjs',
        'prettier.config.cjs',
    ]
    if any(Path(root, n).exists() for n in names):
        return None
    pkg = Path(root, 'package.json')
    if pkg.exists() and 'prettier' in json.loads(pkg.read_text() or '{}'):
        return None
    style = config['style']
    path = Path(tempfile.mkdtemp()) / 'prettierrc.json'
    path.write_text(
        json.dumps(
            {
                'printWidth': style['line_length'],
                'tabWidth': style['indent'],
                'singleQuote': style['ts_quotes'] == 'single',
                'jsxSingleQuote': False,
                'trailingComma': 'all',
            }
        )
    )
    return str(path)


def run_prettier(root: str, files: list[str], config: dict) -> list[Finding]:
    """Report line ranges Prettier would change."""
    generated = prettier_config(root, config)
    findings = []
    for path in files:
        original = Path(path).read_text()
        cmd = [str(BIN / 'prettier'), '--stdin-filepath', os.path.relpath(path, root)]
        if generated:
            cmd += ['--config', generated]
        result = subprocess.run(cmd, input=original, capture_output=True, text=True, cwd=root)
        if result.returncode != 0:
            continue
        for start, end in format_diff_ranges(original, result.stdout):
            findings.append(
                Finding(
                    rule='formatting',
                    tool='prettier',
                    code='prettier',
                    file=path,
                    line=start,
                    end_line=end,
                    scope='range',
                    message=f'Lines {start}-{end} are not formatted. Run `npx prettier --write {path}`.',
                )
            )
    return findings


def run_knip(root: str) -> tuple[list[Finding], list[str]]:
    """Find unused files, exports and dependencies with knip."""
    if not Path(root, 'package.json').exists():
        return [], []
    result = run(
        [
            str(BIN / 'knip'),
            '--reporter',
            'json',
            '--no-exit-code',
            '--no-progress',
            '--include',
            'files,exports,types',
        ],
        cwd=root,
    )
    try:
        data = json.loads(result.stdout or '{}')
    except json.JSONDecodeError:
        return [], [f'knip could not run: {(result.stderr or result.stdout).strip()[:200]}']
    config = load_config()
    findings = []
    unused_files = set(data.get('files', []))  # knip 5 shape
    for issue in data.get('issues', []):
        for item in issue.get('files', []) or []:  # knip 6 shape
            unused_files.add(item.get('name') if isinstance(item, dict) else str(item))
        path = repo_path(root, issue['file'])
        for key, label in (('exports', 'export'), ('types', 'exported type')):
            for item in issue.get(key, []) or []:
                name = item.get('name') if isinstance(item, dict) else str(item)
                line = item.get('line') if isinstance(item, dict) else None
                findings.append(
                    Finding(
                        rule='dead-code',
                        tool='knip',
                        code=f'unused-{key}',
                        file=path,
                        line=line or 1,
                        scope='line' if line else 'file',
                        message=f'Unused {label} `{name}`.',
                    )
                )
    for name in sorted(unused_files):
        path = repo_path(root, name)
        if is_test(path, config) or is_ignored(path, config):
            continue
        findings.append(
            Finding(
                rule='dead-code',
                tool='knip',
                code='unused-file',
                file=path,
                line=1,
                scope='file',
                message='File is not imported anywhere.',
            )
        )
    return findings, []


def depcruise_config(config: dict) -> str:
    """Generate dependency-cruiser rules: no cycles, plus layer boundaries when defined."""
    forbidden = [{'name': 'no-circular', 'severity': 'error', 'from': {}, 'to': {'circular': True}}]
    layers = config['architecture'].get('ts_layers') or []
    for i, lower in enumerate(layers):
        for higher in layers[:i]:
            forbidden.append(
                {
                    'name': 'layer-boundary',
                    'severity': 'error',
                    'from': {'path': f'^{re.escape(lower)}'},
                    'to': {'path': f'^{re.escape(higher)}'},
                }
            )
    path = Path(tempfile.mkdtemp()) / '.dependency-cruiser.cjs'
    path.write_text(
        'module.exports = '
        + json.dumps(
            {
                'forbidden': forbidden,
                'options': {'doNotFollow': {'path': 'node_modules'}, 'tsPreCompilationDeps': True},
            },
            indent=1,
        )
        + ';\n'
    )
    return str(path)


def run_depcruise(root: str, config: dict) -> tuple[list[Finding], list[str]]:
    """Find import cycles and layer violations with dependency-cruiser."""
    sources = [d for d in ('src', 'app', 'lib', 'pages', 'components') if Path(root, d).is_dir()]
    if not sources:
        return [], []
    cmd = [
        str(BIN / 'depcruise'),
        *sources,
        '--config',
        depcruise_config(config),
        '--output-type',
        'json',
    ]
    result = run(cmd, cwd=root)
    try:
        data = json.loads(result.stdout or '{}')
    except json.JSONDecodeError:
        return [], [f'dependency-cruiser could not run: {result.stderr.strip()[:200]}']
    findings = []
    for violation in data.get('summary', {}).get('violations', []):
        name = violation['rule']['name']
        rule = 'circular-dependencies' if name == 'no-circular' else 'import-boundaries'
        if rule == 'import-boundaries' and not config['rules']['import-boundaries'].get(
            'enabled', True
        ):
            continue
        cycle = violation.get('cycle') or []
        names = [c['name'] if isinstance(c, dict) else c for c in cycle]
        message = (
            'Import cycle: ' + ' -> '.join(f'`{n}`' for n in [violation['from'], *names])
            if rule == 'circular-dependencies'
            else f'`{violation["from"]}` imports `{violation["to"]}`, which is a higher layer.'
        )
        findings.append(
            Finding(
                rule=rule,
                tool='dependency-cruiser',
                code=name,
                file=repo_path(root, violation['from']),
                line=1,
                scope='file',
                message=message,
            )
        )
    return findings, []


def main() -> None:
    """Run every TypeScript/React check on the changed files."""
    config = load_config()
    root = config['paths']['ts_root']
    files = [
        f
        for f in filter_ext(changed_files(), TS_EXT, config)
        if root in ('.', '') or f.startswith(root.rstrip('/') + '/')
    ]
    findings: list[Finding] = []
    notes: list[str] = []
    if not files:
        write_findings(findings, 'typescript')
        return
    notes += install_project(root)
    findings += run_eslint(root, files, config)
    findings += run_tsc(root)
    findings += run_prettier(root, files, config)
    found, extra = run_knip(root)
    findings += found
    notes += extra
    found, extra = run_depcruise(root, config)
    findings += found
    notes += extra
    write_findings(findings, 'typescript')
    write_notes(notes, 'typescript')


if __name__ == '__main__':
    main()
