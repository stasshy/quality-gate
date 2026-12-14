"""Cross-language job: lizard, jscpd, Semgrep custom rules, gitleaks and the PR-level checks."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
from pathlib import Path

from quality_gate import check_pr
from quality_gate.common import (
    CPP_EXT,
    DEFAULTS_DIR,
    GATE_DIR,
    PY_EXT,
    TS_EXT,
    Finding,
    base_ref,
    changed_files,
    filter_ext,
    load_config,
    merge_base,
    run,
    tool_available,
    write_findings,
    write_notes,
)

CODE_EXT = PY_EXT + TS_EXT + CPP_EXT
LIZARD_COLUMNS = 11
CHECK_ID_PARTS = 2
LIZARD_LANG = {
    '.py': 'python',
    '.ts': 'typescript',
    '.tsx': 'tsx',
    '.js': 'javascript',
    '.jsx': 'jsx',
    '.c': 'cpp',
    '.cc': 'cpp',
    '.cpp': 'cpp',
    '.cxx': 'cpp',
    '.h': 'cpp',
    '.hh': 'cpp',
    '.hpp': 'cpp',
    '.hxx': 'cpp',
}


def run_lizard(files: list[str], config: dict) -> list[Finding]:
    """Function length for every language (a function is reported if any of its lines changed)."""
    warn = config['rules']['function-length']['warn']
    result = run(['lizard', '--csv', '-L', str(warn), *files])
    findings = []
    for row in csv.reader(io.StringIO(result.stdout)):
        if len(row) < LIZARD_COLUMNS or not row[4].isdigit():
            continue
        length, path, func, start, end = int(row[4]), row[6], row[7], int(row[9]), int(row[10])
        if length <= warn:
            continue
        findings.append(
            Finding(
                rule='function-length',
                tool='lizard',
                code='length',
                file=os.path.relpath(path),
                line=start,
                end_line=end,
                scope='range',
                value=float(length),
                message=f'`{func}()` is {length} lines long.',
            )
        )
    return findings


def run_jscpd(files: list[str], config: dict) -> list[Finding]:
    """Duplicated blocks; reported when either copy overlaps a changed file."""
    rule = config['rules']['duplication']
    out = Path(tempfile.mkdtemp())
    formats = 'python,typescript,tsx,javascript,jsx,cpp,c-header'
    ignore = ','.join(f'**/{p}**' for p in config['paths']['ignore'])
    cmd = [
        str(GATE_DIR / 'node' / 'node_modules' / '.bin' / 'jscpd'),
        '.',
        '--min-lines',
        str(rule['min_lines']),
        '--format',
        formats,
        '--reporters',
        'json',
        '--output',
        str(out),
        '--silent',
    ]
    if ignore:
        cmd += ['--ignore', ignore + ',**/qg-build/**,**/qg-findings/**']
    result = run(cmd)
    report = out / 'jscpd-report.json'
    if not report.exists():
        if result.returncode not in (0, 1):
            print(f'[cross] jscpd failed: {result.stderr.strip()[:300]}')
        return []
    changed = set(files)
    findings = []
    for dup in json.loads(report.read_text()).get('duplicates', []):
        first, second = dup['firstFile'], dup['secondFile']
        a, b = os.path.relpath(first['name']), os.path.relpath(second['name'])
        for this, other in ((a, b), (b, a)):
            if this not in changed:
                continue
            here = first if this == a else second
            there = second if this == a else first
            findings.append(
                Finding(
                    rule='duplication',
                    tool='jscpd',
                    code='duplicate',
                    file=this,
                    line=here['start'],
                    end_line=here['end'],
                    scope='range',
                    value=float(dup['lines']),
                    message=f'{dup["lines"]} lines duplicated with `{other}` lines {there["start"]}-{there["end"]}.',
                )
            )
            break
    return findings


def semgrep_rules(config: dict) -> str:
    """Write the Semgrep rules with the vague-name list from quality-gate.yml."""
    names = '|'.join(re.escape(n) for n in config['rules']['vague-names']['names'])
    text = (
        (DEFAULTS_DIR / 'semgrep' / 'rules.yml')
        .read_text()
        .replace('__VAGUE_NAMES__', f"'^({names})$'")
    )
    path = Path(tempfile.mkdtemp()) / 'rules.yml'
    path.write_text(text)
    return str(path)


def run_semgrep(files: list[str], config: dict) -> tuple[list[Finding], list[str]]:
    """Run the custom Semgrep rules on changed files."""
    targets = [f for f in files if f.endswith(PY_EXT + CPP_EXT)]
    if not targets:
        return [], []
    if not tool_available('semgrep'):
        return [], ['semgrep is not installed; vague-name and C++ leftover rules skipped']
    result = run(
        [
            'semgrep',
            'scan',
            '--config',
            semgrep_rules(config),
            '--json',
            '--quiet',
            '--metrics=off',
            '--disable-version-check',
            *targets,
        ]
    )
    try:
        data = json.loads(result.stdout or '{}')
    except json.JSONDecodeError:
        return [], [f'semgrep failed: {result.stderr.strip()[:200]}']
    notes = [
        f'semgrep: {e.get("message", "")[:200]}'
        for e in data.get('errors', [])
        if e.get('level') == 'error'
    ]
    findings = []
    for item in data.get('results', []):
        check = item['check_id'].rsplit('.', 2)
        rule = check[-2] if len(check) >= CHECK_ID_PARTS else item['check_id']
        findings.append(
            Finding(
                rule=rule,
                tool='semgrep',
                code=item['check_id'].split('.')[-1],
                file=item['path'],
                line=item['start']['line'],
                scope='line',
                message=item['extra']['message'],
            )
        )
    return findings, notes


def run_gitleaks() -> tuple[list[Finding], list[str]]:
    """Scan the commits of the PR for secrets."""
    if not tool_available('gitleaks'):
        return [], ['gitleaks is not installed; secret scan skipped']
    report = Path(tempfile.mkdtemp()) / 'gitleaks.json'
    base = merge_base(base_ref())
    run(
        [
            'gitleaks',
            'git',
            '--no-banner',
            '--redact',
            '--exit-code',
            '0',
            f'--log-opts={base}..HEAD',
            '--report-format',
            'json',
            '--report-path',
            str(report),
            '.',
        ]
    )
    if not report.exists():
        return [], []
    findings = []
    for leak in json.loads(report.read_text() or '[]'):
        findings.append(
            Finding(
                rule='secrets',
                tool='gitleaks',
                code=leak.get('RuleID', 'secret'),
                file=leak.get('File'),
                line=leak.get('StartLine') or 1,
                scope='file',
                message=f'Possible secret ({leak.get("Description", "secret")}) committed in '
                f'{leak.get("Commit", "")[:7]}. Rotate it and remove it from history.',
            )
        )
    return findings, []


def main() -> None:
    """Run every cross-language check plus the PR-level checks."""
    config = load_config()
    files = filter_ext(changed_files(), CODE_EXT, config)
    findings: list[Finding] = []
    notes: list[str] = []
    if files:
        findings += run_lizard(files, config)
        findings += run_jscpd(files, config)
        found, extra = run_semgrep(files, config)
        findings += found
        notes += extra
    found, extra = run_gitleaks()
    findings += found
    notes += extra
    write_findings(findings, 'cross')
    write_notes(notes, 'cross')
    check_pr.main()


if __name__ == '__main__':
    main()
