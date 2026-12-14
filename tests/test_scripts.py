"""Custom scripts: changed lines, PR checks, dependency parsers, import cycles, SARIF conversion."""

import json

from quality_gate import check_cycles, check_pr, convert_sarif
from quality_gate.common import (
    changed_lines,
    deep_merge,
    format_diff_ranges,
    load_config,
    numbers_in,
)


def test_changed_lines_from_diff(repo):
    repo.write('a.py', 'one\ntwo\nthree\n')
    repo.commit()
    repo.branch()
    repo.write('a.py', 'one\nTWO\nthree\nfour\n')
    repo.write('b.py', 'new\nfile\n')
    repo.commit()
    assert changed_lines() == {'a.py': {2, 4}, 'b.py': {1, 2}}


def test_project_config_overrides_defaults(repo):
    repo.write('quality-gate.yml', 'rules:\n  function-length: {warn: 60}\n')
    config = load_config()
    assert config['rules']['function-length'] == {'warn': 60, 'block': 100}
    assert deep_merge({'a': {'b': 1, 'c': 2}}, {'a': {'c': 3}}) == {'a': {'b': 1, 'c': 3}}


def test_legacy_file_must_not_grow(repo):
    config = load_config()
    rule = {'warn': 5, 'block': 10}
    repo.write('big.py', 'x = 1\n' * 12)
    repo.write('ok.py', 'x = 1\n' * 3)
    repo.commit()
    repo.branch()
    repo.write('big.py', 'x = 1\n' * 13)  # legacy file over the limit grows -> block
    repo.write('ok.py', 'x = 1\n' * 4)
    repo.write('new.py', 'x = 1\n' * 11)  # new file over the limit
    repo.commit()
    found = {
        f.file: f
        for f in check_pr.check_file_length(['big.py', 'ok.py', 'new.py'], rule, 'main', config)
    }
    assert (
        found['big.py'].severity_hint == 'block' and 'grew from 12 to 13' in found['big.py'].message
    )
    assert 'ok.py' not in found
    assert found['new.py'].value == 11


def test_shrinking_legacy_file_is_fine(repo):
    config = load_config()
    repo.write('big.py', 'x = 1\n' * 12)
    repo.commit()
    repo.branch()
    repo.write('big.py', 'x = 1\n' * 11)
    repo.commit()
    assert check_pr.check_file_length(['big.py'], {'warn': 5, 'block': 10}, 'main', config) == []


def test_source_without_tests(repo):
    config = load_config()
    assert (
        check_pr.check_source_without_tests(['src/a.py'], config)[0].rule == 'source-without-tests'
    )
    assert check_pr.check_source_without_tests(['src/a.py', 'tests/test_a.py'], config) == []
    assert check_pr.check_source_without_tests(['web/a.ts', 'web/a.test.ts'], config) == []


def test_new_dependencies_in_every_manifest(repo):
    config = load_config()
    repo.write('requirements.txt', 'flask==3.0\n')
    repo.write('web/package.json', json.dumps({'dependencies': {'react': '19'}}))
    repo.write('vcpkg.json', json.dumps({'dependencies': ['fmt']}))
    repo.commit()
    repo.branch()
    repo.write('requirements.txt', 'flask==3.1\nrequests>=2\n')
    repo.write('web/package.json', json.dumps({'dependencies': {'react': '19', 'left-pad': '1'}}))
    repo.write('vcpkg.json', json.dumps({'dependencies': ['fmt', {'name': 'boost'}]}))
    repo.commit()
    found = {
        f.file: f.extra['packages']
        for f in check_pr.check_new_dependencies(
            ['requirements.txt', 'web/package.json', 'vcpkg.json'], 'main', config
        )
    }
    assert found == {
        'requirements.txt': ['requests'],
        'web/package.json': ['left-pad'],
        'vcpkg.json': ['boost'],
    }


def test_dependency_parsers():
    assert check_pr.deps_requirements(
        'a==1\n# c\nb[x]>=2 ; python_version>"3"\n-r other.txt\n'
    ) == {'a', 'b'}
    assert check_pr.deps_pyproject('[project]\ndependencies = ["x>=1", "Y"]\n') == {'x', 'y'}
    assert check_pr.deps_conan('[requires]\nfmt/10.0\n[generators]\nCMakeDeps\n') == {'fmt'}
    assert check_pr.deps_cmake('FetchContent_Declare(googletest URL x)\nfind_package(Boost)') == {
        'googletest',
        'Boost',
    }


def test_binary_and_generated_files(repo):
    repo.write('a.py', 'x\n')
    repo.commit()
    repo.branch()
    repo.write('dist/app.min.js', 'x')
    repo.commit()
    rule = load_config()['rules']['binary-files']
    found = check_pr.check_binary_files(check_pr.numstat('main'), rule)
    assert [f.file for f in found] == ['dist/app.min.js']


def test_import_cycles(repo):
    repo.write('src/pkg/__init__.py', '')
    repo.write('src/pkg/a.py', 'from pkg import b\n')
    repo.write('src/pkg/b.py', 'from . import a\n')
    repo.write('src/pkg/c.py', 'import pkg.a\n')
    config = load_config()
    found = check_cycles.find_cycles(config, ['src/pkg/a.py'])
    assert len(found) == 1 and '`pkg.a` -> `pkg.b`' in found[0].message
    assert check_cycles.find_cycles(config, ['src/pkg/c.py']) == []


def test_sarif_conversion(tmp_path):
    sarif = {
        'runs': [
            {
                'tool': {
                    'driver': {
                        'rules': [
                            {
                                'id': 'py/sql-injection',
                                'shortDescription': {'text': 'SQL injection'},
                                'properties': {'security-severity': '8.8'},
                            },
                            {'id': 'py/unused', 'properties': {}},
                        ]
                    }
                },
                'results': [
                    {
                        'ruleId': 'py/sql-injection',
                        'message': {'text': 'query built from user input'},
                        'locations': [
                            {
                                'physicalLocation': {
                                    'artifactLocation': {'uri': 'app.py'},
                                    'region': {'startLine': 7},
                                }
                            }
                        ],
                    },
                    {
                        'ruleId': 'py/unused',
                        'message': {'text': 'x'},
                        'locations': [
                            {
                                'physicalLocation': {
                                    'artifactLocation': {'uri': 'app.py'},
                                    'region': {'startLine': 1},
                                }
                            }
                        ],
                    },
                ],
            }
        ]
    }
    (tmp_path / 'python.sarif').write_text(json.dumps(sarif))
    found = convert_sarif.convert(str(tmp_path))
    assert [(f.rule, f.level, f.file, f.line) for f in found] == [('sast', 'high', 'app.py', 7)]


def test_helpers():
    assert numbers_in('`f` is too complex (16 > 10)') == 16
    assert format_diff_ranges('a\nb\nc\n', 'a\nB\nc\n') == [(2, 2)]
