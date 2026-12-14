"""Dependencies job: dependency-review results, pip-audit and npm audit."""

from __future__ import annotations

import json
import os
from pathlib import Path

from quality_gate.common import (
    Finding,
    changed_files,
    load_config,
    run,
    tool_available,
    write_findings,
    write_notes,
)


def from_dependency_review() -> list[Finding]:
    """Convert dependency-review-action outputs (passed in as environment variables)."""
    findings = []
    for raw in json.loads(os.environ.get('QG_DR_VULNS') or '[]'):
        for vuln in raw.get('vulnerabilities', []):
            findings.append(
                Finding(
                    rule='vulnerable-dependency',
                    tool='dependency-review',
                    code=vuln.get('advisory_ghsa_id', 'advisory'),
                    file=raw.get('manifest'),
                    line=1,
                    scope='file',
                    level=(vuln.get('severity') or 'unknown').lower(),
                    message=f'`{raw.get("name")}@{raw.get("version")}`: {vuln.get("advisory_summary", "")} '
                    f'({vuln.get("advisory_url", "")}).',
                )
            )
    for raw in json.loads(os.environ.get('QG_DR_LICENSES') or '[]'):
        findings.append(
            Finding(
                rule='license',
                tool='dependency-review',
                code=raw.get('license') or 'license',
                file=raw.get('manifest'),
                line=1,
                scope='file',
                message=f'`{raw.get("name")}@{raw.get("version")}` has license `{raw.get("license")}`, which is not allowed.',
            )
        )
    return findings


def run_pip_audit(files: list[str]) -> tuple[list[Finding], list[str]]:
    """Known vulnerabilities in changed Python requirement files."""
    manifests = [f for f in files if Path(f).name.startswith('requirements') and f.endswith('.txt')]
    if not manifests:
        return [], []
    if not tool_available('pip-audit'):
        return [], ['pip-audit is not installed; Python vulnerability scan skipped']
    findings, notes = [], []
    for manifest in manifests:
        result = run(
            ['pip-audit', '-r', manifest, '-f', 'json', '--progress-spinner', 'off', '--no-deps']
        )
        try:
            data = json.loads(result.stdout or '{}')
        except json.JSONDecodeError:
            notes.append(f'pip-audit could not read {manifest}: {result.stderr.strip()[:200]}')
            continue
        for dep in data.get('dependencies', []):
            for vuln in dep.get('vulns', []):
                fix = ', '.join(vuln.get('fix_versions', [])) or 'no fixed version yet'
                findings.append(
                    Finding(
                        rule='vulnerable-dependency',
                        tool='pip-audit',
                        code=vuln.get('id', 'vuln'),
                        file=manifest,
                        line=1,
                        scope='file',
                        level='unknown',
                        message=f'`{dep["name"]}=={dep.get("version")}` has advisory {vuln.get("id")} (fix: {fix}).',
                    )
                )
    return findings, notes


def run_npm_audit(files: list[str], config: dict) -> tuple[list[Finding], list[str]]:
    """Known vulnerabilities in the npm dependency tree of every package whose manifest changed."""
    names = ('package.json', 'package-lock.json')
    roots = sorted({str(Path(f).parent) for f in files if Path(f).name in names})
    findings, notes = [], []
    for root in roots:
        lock = Path(root, 'package-lock.json')
        if not lock.exists():
            continue
        result = run(['npm', 'audit', '--json', '--package-lock-only'], cwd=root)
        try:
            data = json.loads(result.stdout or '{}')
        except json.JSONDecodeError:
            notes.append(f'npm audit failed in {root}: {result.stderr.strip()[:200]}')
            continue
        for name, vuln in (data.get('vulnerabilities') or {}).items():
            if not vuln.get('isDirect'):
                continue
            severity = (vuln.get('severity') or 'unknown').lower()
            findings.append(
                Finding(
                    rule='vulnerable-dependency',
                    tool='npm audit',
                    code='npm-audit',
                    file=os.path.relpath(lock),
                    line=1,
                    scope='file',
                    level=severity,
                    message=f'`{name}` ({vuln.get("range", "")}) has a {severity} vulnerability.',
                )
            )
    return findings, notes


def main() -> None:
    """Collect dependency findings."""
    config = load_config()
    files = changed_files()
    findings = from_dependency_review()
    notes: list[str] = []
    found, extra = run_pip_audit(files)
    findings += found
    notes += extra
    found, extra = run_npm_audit(files, config)
    findings += found
    notes += extra
    write_findings(findings, 'deps')
    write_notes(notes, 'deps')


if __name__ == '__main__':
    main()
