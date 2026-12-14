"""Convert CodeQL SARIF results into quality-gate findings (rule: sast)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from quality_gate.common import Finding, write_findings

CRITICAL_SCORE = 9.0
HIGH_SCORE = 7.0
MEDIUM_SCORE = 4.0
LANGUAGE_ARG = 2


def level_from_score(score: float | None) -> str:
    """Map a CVSS-like security-severity score to a level."""
    if score is None:
        return 'medium'
    if score >= CRITICAL_SCORE:
        return 'critical'
    if score >= HIGH_SCORE:
        return 'high'
    if score >= MEDIUM_SCORE:
        return 'medium'
    return 'low'


def convert(sarif_dir: str) -> list[Finding]:
    """Read every .sarif file in a folder."""
    findings = []
    for path in Path(sarif_dir).glob('*.sarif'):
        data = json.loads(path.read_text())
        for sarif_run in data.get('runs', []):
            rules = {}
            for rule in sarif_run.get('tool', {}).get('driver', {}).get('rules', []):
                score = rule.get('properties', {}).get('security-severity')
                rules[rule['id']] = (
                    float(score) if score else None,
                    rule.get('shortDescription', {}).get('text', ''),
                )
            for result in sarif_run.get('results', []):
                score, title = rules.get(result.get('ruleId'), (None, ''))
                if score is None:
                    continue  # quality queries without a security severity are not SAST findings
                location = result['locations'][0]['physicalLocation']
                findings.append(
                    Finding(
                        rule='sast',
                        tool='CodeQL',
                        code=result.get('ruleId', 'codeql'),
                        file=location['artifactLocation']['uri'],
                        line=location.get('region', {}).get('startLine', 1),
                        scope='line',
                        level=level_from_score(score),
                        message=f'{title}: {result["message"]["text"]}',
                    )
                )
    return findings


def main() -> None:
    """Usage: python -m quality_gate.convert_sarif <sarif-folder> <language>."""
    findings = convert(sys.argv[1])
    write_findings(
        findings, f'codeql-{sys.argv[LANGUAGE_ARG] if len(sys.argv) > LANGUAGE_ARG else "all"}'
    )


if __name__ == '__main__':
    main()
