"""Classification: thresholds, levels, auto severity, changed-line filtering, overrides, formatting groups."""

from quality_gate import classify
from quality_gate.common import Finding, load_config

RULES = load_config('missing.yml')['rules']


def f(rule, **kw):
    """Build a finding with defaults."""
    return Finding(
        rule=rule, message='m', tool='t', file=kw.pop('file', 'a.py'), line=kw.pop('line', 3), **kw
    )


def test_threshold_rules_warn_and_block():
    assert classify.classify_one(f('function-length', value=40), RULES) == (None, None)
    assert classify.classify_one(f('function-length', value=60), RULES) == ('warn', 50)
    assert classify.classify_one(f('function-length', value=142), RULES) == ('block', 100)
    assert classify.classify_one(f('parameters', value=9), RULES)[0] == 'block'
    assert classify.classify_one(f('complexity', value=12), RULES)[0] == 'warn'


def test_auto_severity_uses_the_tool_hint():
    assert (
        classify.classify_one(f('exception-handling', severity_hint='block'), RULES)[0] == 'block'
    )
    assert classify.classify_one(f('exception-handling', severity_hint='warn'), RULES)[0] == 'warn'
    assert classify.classify_one(f('react-hooks', severity_hint='block'), RULES)[0] == 'block'


def test_levels_for_security_findings():
    assert classify.classify_one(f('sast', level='high'), RULES)[0] == 'block'
    assert classify.classify_one(f('sast', level='medium'), RULES)[0] == 'warn'
    assert classify.classify_one(f('sast', level='low'), RULES)[0] is None
    assert classify.classify_one(f('vulnerable-dependency', level='critical'), RULES)[0] == 'block'


def test_coverage_warns_below_threshold():
    assert classify.classify_one(f('coverage', value=50.0), RULES)[0] == 'warn'
    assert classify.classify_one(f('coverage', value=95.0), RULES)[0] is None


def test_disabled_and_unknown_rules_are_dropped():
    rules = {**RULES, 'debug-output': {'severity': 'warn', 'enabled': False}}
    assert classify.classify_one(f('debug-output'), rules)[0] is None
    assert classify.classify_one(f('no-such-rule'), RULES)[0] is None


def test_keep_changed_lines_only():
    lines = {'a.py': {3, 4, 10}}
    files = {'a.py'}
    kept = classify.keep_changed(
        [
            f('naming', line=3),  # changed line
            f('naming', line=5),  # unchanged line -> dropped
            f('function-length', line=8, end_line=12, scope='range'),  # range touches line 10
            f('function-length', line=20, end_line=30, scope='range'),  # untouched -> dropped
            f('file-length', line=1, scope='file'),  # changed file
            f('file-length', file='b.py', scope='file'),  # unchanged file -> dropped
            Finding(rule='pr-size', message='m', tool='t', scope='pr'),
        ],
        lines,
        files,
    )
    assert [(k.rule, k.line, line) for k, line in kept] == [
        ('naming', 3, 3),
        ('function-length', 8, 10),
        ('file-length', 1, None),
        ('pr-size', None, None),
    ]


def test_override_label_downgrades_block(repo):
    repo.write('requirements.txt', 'requests==2.0\n')
    repo.commit()
    config = load_config()
    finding = Finding(rule='new-dependency', message='m', tool='t', scope='pr')
    blocked, _ = classify.classify([finding], config, set())
    allowed, _ = classify.classify([finding], config, {'deps-approved'})
    assert blocked[0].severity == 'block'
    assert allowed[0].severity == 'warn' and 'deps-approved' in allowed[0].note


def test_tests_are_exempt_from_magic_numbers(repo):
    repo.write('x.txt', 'x')
    repo.commit()
    repo.branch()
    repo.write('tests/test_a.py', 'x = 1\nassert 3 == 3\n')
    repo.write('src/a.py', 'y = 1\nz = 37\n')
    repo.commit()
    config = load_config()
    results, _ = classify.classify(
        [
            Finding(rule='magic-numbers', message='m', tool='ruff', file='tests/test_a.py', line=2),
            Finding(rule='magic-numbers', message='m', tool='ruff', file='src/a.py', line=2),
        ],
        config,
        set(),
    )
    assert [r.finding.file for r in results] == ['src/a.py']


def test_formatting_is_grouped_per_file():
    results = [
        classify.Result(
            Finding(
                rule='formatting',
                message='m',
                tool='prettier',
                file='a.tsx',
                line=n,
                end_line=n + 1,
                scope='range',
            ),
            'block',
            None,
            '',
            n,
        )
        for n in (1, 5, 9)
    ]
    grouped = classify.group_formatting(results)
    assert len(grouped) == 1
    assert 'lines 1-2, 5-6, 9-10' in grouped[0].finding.message
    assert 'npx prettier --write a.tsx' in grouped[0].finding.message


def test_comment_format_matches_the_plan():
    r = classify.Result(
        Finding(
            rule='function-length',
            message='`process_order()` is 142 lines long.',
            tool='lizard',
            file='a.py',
            line=3,
        ),
        'block',
        100,
    )
    body = classify.comment_body(r, {'function-length': {'why': 'W', 'fix': 'F'}}, 'https://docs')
    assert (
        '🔴 **Block** · `function-length` · `process_order()` is 142 lines long. (limit 100)'
        in body
    )
    assert '**Why:** W' in body and '**Fix:** F' in body
    assert '[function-length](https://docs#function-length)' in body


def test_fix_text_can_depend_on_the_check():
    meta = {
        'cpp-conventions': {
            'why': 'W',
            'fix': 'general',
            'fix_by_code': {'pragma-once': 'use pragma'},
        }
    }
    r = classify.Result(
        Finding(rule='cpp-conventions', message='m', tool='t', code='pragma-once'), 'block'
    )
    assert '**Fix:** use pragma' in classify.comment_body(r, meta, 'u')
    r.finding.code = 'other'
    assert '**Fix:** general' in classify.comment_body(r, meta, 'u')


def test_shadow_mode_never_fails(repo, monkeypatch, tmp_path):
    repo.write('a.py', 'x = 1\n')
    repo.commit()
    folder = tmp_path / 'findings'
    folder.mkdir()
    (folder / 'x.json').write_text(
        '[{"rule": "secrets", "message": "m", "tool": "gitleaks", "scope": "pr"}]'
    )
    monkeypatch.setattr('sys.argv', ['classify', str(folder)])
    monkeypatch.setenv('QG_LABELS', '')
    monkeypatch.setenv('QG_POST_COMMENTS', 'false')
    repo.write('quality-gate.yml', 'enforce: false\n')
    assert classify.main() == 0
    repo.write('quality-gate.yml', 'enforce: true\n')
    assert classify.main() == 1
