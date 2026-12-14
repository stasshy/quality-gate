"""The rule catalog, teaching text, tool mappings, docs and Semgrep rules must agree (no drift)."""

import re

import yaml
from quality_gate import rule_map, teaching
from quality_gate.common import DEFAULTS_DIR, GATE_DIR, load_config, load_meta

CONFIG = load_config('missing.yml')
META = load_meta()


def test_every_rule_has_teaching_text():
    assert set(CONFIG['rules']) == set(META)
    for rule, info in META.items():
        for field in ('title', 'what', 'why', 'fix', 'tools'):
            assert info.get(field), f'{rule} is missing {field}'


def test_catalog_has_all_plan_checks():
    assert len(CONFIG['rules']) >= 33


def test_every_mapped_rule_exists():
    mapped = {r for r, _ in rule_map.RUFF_EXACT.values()} | {r for _, r in rule_map.RUFF_PREFIX}
    mapped |= {r for r, _ in rule_map.TIDY_EXACT.values()} | {r for _, r, _ in rule_map.TIDY_PREFIX}
    mapped |= {r for r, _ in rule_map.ESLINT_EXACT.values()}
    assert mapped <= set(CONFIG['rules']), mapped - set(CONFIG['rules'])


def test_docs_sections_cover_every_rule_and_are_current():
    text = (GATE_DIR / 'docs' / 'code-quality.md').read_text()
    sections = set(re.findall(r'^### ([a-z0-9-]+)$', text, re.MULTILINE))
    assert sections == set(CONFIG['rules'])
    assert text == teaching.code_quality_md(CONFIG, META), 'run python -m quality_gate.build_docs'
    grouped = [r for _, rules in teaching.SECTIONS for r in rules]
    assert sorted(grouped) == sorted(CONFIG['rules'])


def test_semgrep_rule_ids_map_to_catalog_rules():
    rules = yaml.safe_load(
        (DEFAULTS_DIR / 'semgrep' / 'rules.yml').read_text().replace('__VAGUE_NAMES__', "'x'")
    )
    for rule in rules['rules']:
        assert rule['id'].split('.')[0] in CONFIG['rules'], rule['id']


def test_messages_are_not_cut_by_yaml_comments():
    rules = yaml.safe_load(
        (DEFAULTS_DIR / 'semgrep' / 'rules.yml').read_text().replace('__VAGUE_NAMES__', "'x'")
    )
    for rule in rules['rules']:
        assert rule['message'].rstrip().endswith('.'), rule['id']
    for rule, info in META.items():
        for text in (
            info['what'],
            info['why'],
            info['fix'],
            *(info.get('fix_by_code') or {}).values(),
        ):
            assert text.rstrip().endswith(('.', ')')), (rule, text)


def test_generated_teaching_files_use_the_thresholds():
    agents = teaching.agents_md(CONFIG, 'https://docs')
    assert f'under {CONFIG["rules"]["function-length"]["warn"]} lines' in agents
    precommit = yaml.safe_load(teaching.precommit_yaml(CONFIG))
    assert {h['id'] for r in precommit['repos'] for h in r['hooks']} >= {
        'ruff',
        'ruff-format',
        'clang-format',
        'prettier',
        'gitleaks',
    }


def test_pr_agent_container_does_not_inherit_pythonpath():
    workflow = yaml.safe_load((GATE_DIR / '.github' / 'workflows' / 'gate.yml').read_text())
    assert 'PYTHONPATH' not in (workflow.get('env') or {})
    ai = workflow['jobs']['ai-review']
    assert 'PYTHONPATH' not in (ai.get('env') or {})
    for step in ai['steps']:
        assert 'PYTHONPATH' not in (step.get('env') or {})
