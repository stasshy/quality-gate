"""Merge findings, keep changed lines only, classify Warn/Block, report on the PR, and pass or fail."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from quality_gate.check_pr import is_test
from quality_gate.common import (
    Finding,
    changed_files,
    changed_lines,
    load_config,
    load_meta,
    read_findings,
    read_notes,
)

MARKER = '<!-- quality-gate -->'
SUMMARY_MARKER = '<!-- quality-gate-summary -->'
OUTDATED = '<sub>Outdated.</sub>'
MAX_INLINE = int(os.environ.get('QG_MAX_INLINE', '40'))
DEFAULT_DOCS = 'https://github.com/stasshy/quality-gate/blob/v1/docs/code-quality.md'
ICON = {'block': '🔴', 'warn': '🟡'}
TOP_ISSUES = 3


@dataclass
class Result:
    """A classified finding."""

    finding: Finding
    severity: str  # block | warn
    limit: float | None = None
    note: str = ''
    comment_line: int | None = None


# ----------------------------------------------------------------- filtering


def keep_changed(
    findings: list[Finding], lines: dict[str, set[int]], files: set[str]
) -> list[tuple[Finding, int | None]]:
    """Keep findings on changed lines; return each with the diff line to comment on (or None)."""
    kept = []
    for f in findings:
        if f.scope == 'pr' or not f.file:
            kept.append((f, None))
            continue
        path = os.path.normpath(f.file)
        changed = lines.get(path, set())
        if f.scope == 'file':
            if path in files:
                kept.append((f, f.line if f.line in changed else None))
        elif f.scope == 'range':
            end = f.end_line or f.line
            hit = sorted(n for n in changed if f.line <= n <= end)
            if hit:
                kept.append((f, hit[0]))
        elif f.line in changed:
            kept.append((f, f.line))
    return kept


# ----------------------------------------------------------------- severity


def classify_one(f: Finding, rules: dict) -> tuple[str | None, float | None]:
    """Return (severity or None to drop, limit) for one finding."""
    cfg = rules.get(f.rule)
    if cfg is None or cfg.get('enabled', True) is False:
        return None, None
    if 'levels' in cfg:
        return _by_level(f, cfg['levels']), None
    if 'warn_below' in cfg:
        return (
            ('warn', cfg['warn_below'])
            if f.value is not None and f.value < cfg['warn_below']
            else (None, None)
        )
    if 'warn' in cfg and 'block' in cfg:
        return _by_threshold(f, cfg)
    severity = cfg.get('severity', 'warn')
    if severity == 'auto':
        return f.severity_hint or 'warn', None
    return severity, None


def _by_level(f: Finding, levels: dict) -> str | None:
    """Security and dependency findings: the level decides."""
    level = (f.level or 'unknown').lower()
    if level in levels.get('block', []):
        return 'block'
    return 'warn' if level in levels.get('warn', []) else None


def _by_threshold(f: Finding, cfg: dict) -> tuple[str | None, float | None]:
    """Metric findings: compare the measured value with the warn and block thresholds."""
    if f.severity_hint:
        return f.severity_hint, cfg['block'] if f.severity_hint == 'block' else cfg['warn']
    if f.value is None:
        return 'warn', cfg['warn']
    if f.value > cfg['block']:
        return 'block', cfg['block']
    if f.value > cfg['warn']:
        return 'warn', cfg['warn']
    return None, None


# ----------------------------------------------------------------- GitHub API


def api(method: str, path: str, body: dict | None = None) -> dict | list | None:
    """Call the GitHub REST API with the workflow token. Returns None on failure."""
    token = os.environ.get('GITHUB_TOKEN')
    base = os.environ.get('GITHUB_API_URL', 'https://api.github.com')
    if not token:
        return None
    request = urllib.request.Request(
        f'{base}{path}',
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            'Authorization': f'Bearer {token}',
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
            'Content-Type': 'application/json',
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        print(f'::warning title=quality-gate::GitHub API {method} {path} failed: {error}')
        return None


def event() -> dict:
    """Return the GitHub event payload."""
    path = os.environ.get('GITHUB_EVENT_PATH')
    return json.loads(Path(path).read_text()) if path and Path(path).exists() else {}


def pr_number() -> int | None:
    """Return the pull request number from the event."""
    payload = event()
    number = payload.get('pull_request', {}).get('number') or os.environ.get('QG_PR_NUMBER')
    return int(number) if number else None


def authorized_labels(config: dict) -> tuple[set[str], list[str]]:
    """Return labels on the PR that were added by someone allowed to override, plus notes."""
    if os.environ.get('QG_LABELS') is not None:  # local testing
        return {lbl for lbl in os.environ['QG_LABELS'].split(',') if lbl}, []
    payload = event()
    labels = {lbl['name'] for lbl in payload.get('pull_request', {}).get('labels', [])}
    overrides = {config['labels']['large_pr'], config['labels']['deps_approved']} & labels
    if not overrides:
        return labels - {config['labels']['large_pr'], config['labels']['deps_approved']}, []
    repo, number = os.environ.get('GITHUB_REPOSITORY'), pr_number()
    allowed_roles = set(config['labels']['allowed_permissions'])
    events = api('GET', f'/repos/{repo}/issues/{number}/events?per_page=100') or []
    granted, notes = set(labels - overrides), []
    for label in overrides:
        actor = None
        for item in events:
            if item.get('event') == 'labeled' and item.get('label', {}).get('name') == label:
                actor = item.get('actor', {}).get('login')
        perm = api('GET', f'/repos/{repo}/collaborators/{actor}/permission') if actor else None
        role = (perm or {}).get('role_name') or (perm or {}).get('permission')
        if role in allowed_roles:
            granted.add(label)
            notes.append(f'Override label `{label}` added by @{actor} ({role}) is applied.')
        else:
            notes.append(
                f'Override label `{label}` was ignored: it must be added by someone with '
                f'{"/".join(sorted(allowed_roles))} permission (added by {actor or "unknown"}).'
            )
    return granted, notes


# ----------------------------------------------------------------- formatting


def comment_body(r: Result, meta: dict, docs: str) -> str:
    """Inline comment in the plan's format: severity, rule, message, why, fix, read more."""
    f = r.finding
    info = meta.get(f.rule, {})
    limit = (
        f' (limit {int(r.limit) if float(r.limit).is_integer() else r.limit})'
        if r.limit is not None
        else ''
    )
    head = f'{ICON[r.severity]} **{r.severity.capitalize()}** · `{f.rule}` · {f.message}{limit}'
    fix = (info.get('fix_by_code') or {}).get(f.code, info.get('fix', ''))
    lines = [MARKER, head, '', f'**Why:** {info.get("why", "")}', f'**Fix:** {fix}']
    if r.note:
        lines.append(f'**Note:** {r.note}')
    lines.append(
        f'**Read more:** [{f.rule}]({docs}#{f.rule}) · found by {f.tool}'
        f'{f" `{f.code}`" if f.code and f.code != f.rule else ""}'
    )
    lines.append('<sub>Disagree? React with 👎 so the rule can be tuned.</sub>')
    return '\n'.join(lines)


def summary_markdown(
    results: list[Result], notes: list[str], enforce: bool, docs: str, meta: dict
) -> str:
    """Job summary / PR comment: per-rule table and the top three issues."""
    blocks = [r for r in results if r.severity == 'block']
    warns = [r for r in results if r.severity == 'warn']
    status = (
        '❌ **Blocked**'
        if blocks and enforce
        else '⚠️ **Would block** (shadow mode: `enforce: false`)'
        if blocks
        else '✅ **Passed**'
    )
    out = [
        SUMMARY_MARKER,
        '## Quality gate',
        '',
        f'{status} · {len(blocks)} block · {len(warns)} warn',
        '',
    ]
    if results:
        counts: dict[str, Counter] = {}
        for r in results:
            counts.setdefault(r.finding.rule, Counter())[r.severity] += 1
        out += ['| Rule | 🔴 Block | 🟡 Warn |', '| --- | ---: | ---: |']
        for rule, c in sorted(
            counts.items(), key=lambda kv: (-kv[1]['block'], -kv[1]['warn'], kv[0])
        ):
            title = meta.get(rule, {}).get('title', rule)
            out.append(f'| [{title}]({docs}#{rule}) | {c["block"] or ""} | {c["warn"] or ""} |')
        out += ['', '### Fix these first', '']
        for i, r in enumerate(top_three(results), 1):
            f = r.finding
            where = (
                f'`{f.file}:{f.line}`' if f.file and f.line else f'`{f.file}`' if f.file else 'PR'
            )
            out.append(
                f'{i}. {ICON[r.severity]} `{f.rule}` at {where}: {f.message} '
                f'**Fix:** {meta.get(f.rule, {}).get("fix", "")}'
            )
    if notes:
        out += [
            '',
            '<details><summary>Notes</summary>',
            '',
            *[f'- {n}' for n in notes],
            '',
            '</details>',
        ]
    out += ['', f'Every rule is explained in the [code quality guide]({docs}).']
    return '\n'.join(out)


def top_three(results: list[Result]) -> list[Result]:
    """Blocks first, then the rules with the most findings."""
    counts = Counter(r.finding.rule for r in results)
    ranked = sorted(results, key=lambda r: (r.severity != 'block', -counts[r.finding.rule]))
    seen, top = set(), []
    for r in ranked:
        if r.finding.rule not in seen:
            seen.add(r.finding.rule)
            top.append(r)
        if len(top) == TOP_ISSUES:
            break
    return top


# ----------------------------------------------------------------- posting


def post_review(results: list[Result], meta: dict, docs: str) -> bool:
    """Replace previous gate comments with a new review. Returns True on success."""
    repo, number = os.environ.get('GITHUB_REPOSITORY'), pr_number()
    if not (repo and number and os.environ.get('GITHUB_TOKEN')):
        return False
    old = api('GET', f'/repos/{repo}/pulls/{number}/comments?per_page=100') or []
    for comment in old:
        if MARKER in comment.get('body', ''):
            api('DELETE', f'/repos/{repo}/pulls/comments/{comment["id"]}')
    # Submitted reviews cannot be deleted, so older gate reviews are marked as replaced.
    for review in api('GET', f'/repos/{repo}/pulls/{number}/reviews?per_page=100') or []:
        body = review.get('body') or ''
        if MARKER in body and OUTDATED not in body:
            api(
                'PUT',
                f'/repos/{repo}/pulls/{number}/reviews/{review["id"]}',
                {'body': f'{MARKER}{OUTDATED} Replaced by a newer quality gate run.'},
            )
    inline = [r for r in results if r.comment_line][:MAX_INLINE]
    if not inline:
        return True
    head = event().get('pull_request', {}).get('head', {}).get('sha')
    body = {
        'commit_id': head,
        'event': 'COMMENT',
        'body': f'{MARKER}Quality gate: {len(inline)} inline finding(s). See the summary comment for the full list.',
        'comments': [
            {
                'path': r.finding.file,
                'line': r.comment_line,
                'side': 'RIGHT',
                'body': comment_body(r, meta, docs),
            }
            for r in inline
        ],
    }
    return api('POST', f'/repos/{repo}/pulls/{number}/reviews', body) is not None


def upsert_summary_comment(markdown: str) -> None:
    """Create or update the single summary comment on the PR conversation."""
    repo, number = os.environ.get('GITHUB_REPOSITORY'), pr_number()
    if not (repo and number and os.environ.get('GITHUB_TOKEN')):
        return
    comments = api('GET', f'/repos/{repo}/issues/{number}/comments?per_page=100') or []
    existing = next((c for c in comments if SUMMARY_MARKER in c.get('body', '')), None)
    if existing:
        api('PATCH', f'/repos/{repo}/issues/comments/{existing["id"]}', {'body': markdown})
    else:
        api('POST', f'/repos/{repo}/issues/{number}/comments', {'body': markdown})


def annotations(results: list[Result]) -> None:
    """Fallback when comments cannot be posted (fork PRs): workflow annotations."""
    for r in results[:50]:
        f = r.finding
        level = 'error' if r.severity == 'block' else 'warning'
        loc = f' file={f.file},line={f.line}' if f.file and f.line else ''
        print(f'::{level}{loc} title={f.rule}::{f.message}')


# ----------------------------------------------------------------- main


def classify(
    findings: list[Finding], config: dict, labels: set[str]
) -> tuple[list[Result], list[str]]:
    """Filter and classify findings; apply override labels."""
    lines = changed_lines()
    files = set(changed_files())
    rules = config['rules']
    results, notes, seen = [], [], set()
    for f, line in keep_changed(findings, lines, files):
        key = (f.rule, f.file, f.line, f.message)
        if key in seen:
            continue
        seen.add(key)
        if rules.get(f.rule, {}).get('skip_tests') and f.file and is_test(f.file, config):
            continue
        severity, limit = classify_one(f, rules)
        if severity is None:
            continue
        note = ''
        override = rules.get(f.rule, {}).get('override_label')
        if severity == 'block' and override and override in labels:
            severity, note = 'warn', f'Downgraded to Warn by the `{override}` label.'
        results.append(Result(f, severity, limit, note, line))
    results = group_formatting(results)
    results.sort(key=lambda r: (r.severity != 'block', r.finding.file or '', r.finding.line or 0))
    return results, notes


FIX_COMMAND = {
    'ruff format': 'ruff format {f}',
    'ruff': 'ruff check --fix {f}',
    'clang-format': 'clang-format -i {f}',
    'prettier': 'npx prettier --write {f}',
}


def group_formatting(results: list[Result]) -> list[Result]:
    """One formatting finding per file and tool: the formatter fixes them all with one command."""
    groups: dict[tuple[str, str], list[Result]] = {}
    others = []
    for r in results:
        if r.finding.rule == 'formatting' and r.finding.file:
            groups.setdefault((r.finding.file, r.finding.tool), []).append(r)
        else:
            others.append(r)
    for (path, tool), items in groups.items():
        items.sort(key=lambda r: r.finding.line or 0)
        spans = ', '.join(
            f'{r.finding.line}'
            if (r.finding.end_line or r.finding.line) == r.finding.line
            else f'{r.finding.line}-{r.finding.end_line}'
            for r in items
        )
        command = FIX_COMMAND.get(tool, '{f}').format(f=path)
        first = items[0]
        merged = Finding(
            rule='formatting',
            tool=tool,
            code=first.finding.code,
            file=path,
            line=first.finding.line,
            end_line=items[-1].finding.end_line,
            scope='range',
            message=f'Not formatted (lines {spans}). Run `{command}`.',
        )
        others.append(Result(merged, first.severity, None, first.note, first.comment_line))
    return others


def job_failures() -> list[str]:
    """Notes for tool jobs that crashed, so missing checks are never silent."""
    needs = json.loads(os.environ.get('QG_JOB_RESULTS') or '{}')
    return [
        f'⚠️ The `{job}` job failed, so its checks are missing from this result. Open the job log.'
        for job, info in needs.items()
        if info.get('result') == 'failure'
    ]


def main() -> int:
    """Entry point: python -m quality_gate.classify <findings-folder>."""
    folder = sys.argv[1] if len(sys.argv) > 1 else 'qg-findings'
    config = load_config()
    meta = load_meta()
    docs = os.environ.get('QG_DOCS_URL', DEFAULT_DOCS)
    enforce = bool(config.get('enforce', False))
    labels, label_notes = authorized_labels(config)
    results, notes = classify(read_findings(folder), config, labels)
    notes = label_notes + notes + read_notes(folder) + job_failures()
    markdown = summary_markdown(results, notes, enforce, docs, meta)

    summary_file = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary_file:
        with open(summary_file, 'a') as fh:
            fh.write(markdown + '\n')
    else:
        print(markdown)
    for r in results:
        print('\n' + comment_body(r, meta, docs).replace(MARKER + '\n', ''))
    Path('qg-results.json').write_text(
        json.dumps(
            [{**asdict(r.finding), 'severity': r.severity, 'limit': r.limit} for r in results],
            indent=1,
        )
    )

    if os.environ.get('QG_POST_COMMENTS', 'true') == 'true' and pr_number():
        if not post_review(results, meta, docs):
            annotations(results)
        upsert_summary_comment(markdown)
    elif os.environ.get('GITHUB_ACTIONS'):
        annotations(results)

    blocked = any(r.severity == 'block' for r in results)
    if blocked and enforce:
        print(
            f'::error title=Quality gate::{sum(r.severity == "block" for r in results)} Block finding(s).'
        )
        return 1
    if blocked:
        print(
            '::warning title=Quality gate::Block findings present, but enforce is false (shadow mode).'
        )
    return 0


if __name__ == '__main__':
    sys.exit(main())
