"""PR-level checks: file length (legacy growth), PR size, source without tests, binary/generated files, new deps."""

from __future__ import annotations

import json
import re
from pathlib import Path

import tomllib

from quality_gate.common import (
    CPP_EXT,
    PY_EXT,
    TS_EXT,
    Finding,
    base_ref,
    changed_files,
    is_ignored,
    load_config,
    run,
    write_findings,
)

CODE_EXT = PY_EXT + TS_EXT + CPP_EXT


def git_show(ref: str, path: str) -> str | None:
    """Return a file's content at a git ref, or None if it did not exist."""
    result = run(['git', 'show', f'{ref}:{path}'])
    return result.stdout if result.returncode == 0 else None


def numstat(base: str) -> dict[str, tuple[int, int] | None]:
    """Return {path: (added, deleted)} for the PR; None for binary files."""
    out = run(['git', 'diff', '--numstat', f'{base}...HEAD']).stdout
    result = {}
    for row in out.splitlines():
        added, deleted, path = row.split('\t', 2)
        if ' => ' in path:  # rename
            path = re.sub(r'\{.*? => (.*?)\}', r'\1', path).split(' => ')[-1]
        result[path] = None if added == '-' else (int(added), int(deleted))
    return result


def check_pr_size(stats: dict, rule: dict) -> list[Finding]:
    """Total changed lines in the PR, excluding lock files."""
    total = sum(
        a + d
        for p, s in stats.items()
        if s
        for a, d in [s]
        if not p.endswith(('package-lock.json', 'yarn.lock', 'pnpm-lock.yaml', 'poetry.lock'))
    )
    return (
        [
            Finding(
                rule='pr-size',
                tool='check_pr',
                code='pr-size',
                scope='pr',
                value=float(total),
                message=f'This PR changes {total} lines.',
            )
        ]
        if total > rule['warn']
        else []
    )


def check_file_length(files: list[str], rule: dict, base: str, config: dict) -> list[Finding]:
    """New files against the limit; existing files over the limit must not grow."""
    findings = []
    merge = run(['git', 'merge-base', base, 'HEAD']).stdout.strip() or base
    for path in files:
        if not path.endswith(CODE_EXT) or is_ignored(path, config) or not Path(path).is_file():
            continue
        new = len(Path(path).read_text(errors='ignore').splitlines())
        old_text = git_show(merge, path)
        old = None if old_text is None else len(old_text.splitlines())
        if old is not None and old > rule['block']:
            if new > old:
                findings.append(
                    Finding(
                        rule='file-length',
                        tool='check_pr',
                        code='legacy-growth',
                        file=path,
                        line=1,
                        scope='file',
                        severity_hint='block',
                        value=float(new),
                        message=f'Legacy file grew from {old} to {new} lines; it was already over '
                        f'{rule["block"]}. Split it instead of adding to it.',
                    )
                )
            continue
        if new > rule['warn']:
            findings.append(
                Finding(
                    rule='file-length',
                    tool='check_pr',
                    code='file-length',
                    file=path,
                    line=1,
                    scope='file',
                    value=float(new),
                    message=f'File has {new} lines.',
                )
            )
    return findings


def is_test(path: str, config: dict) -> bool:
    """Return True if a path looks like a test file."""
    return any(p in path for p in config['paths']['test_patterns'])


def check_source_without_tests(files: list[str], config: dict) -> list[Finding]:
    """Source code changed but no test file changed."""
    src = [
        p
        for p in files
        if p.endswith(CODE_EXT)
        and not is_test(p, config)
        and not is_ignored(p, config)
        and not p.startswith(('.github/', 'tools/', 'scripts/'))
    ]
    tests = [p for p in files if is_test(p, config)]
    if src and not tests:
        return [
            Finding(
                rule='source-without-tests',
                tool='check_pr',
                code='no-tests',
                scope='pr',
                message=f'{len(src)} source file(s) changed but no test file changed '
                f'(for example `{src[0]}`).',
            )
        ]
    return []


def check_binary_files(stats: dict, rule: dict) -> list[Finding]:
    """Generated output, compiled files, or files over the size limit."""
    findings = []
    for path, stat in stats.items():
        if not Path(path).is_file():
            continue
        reasons = []
        if any(f'/{d}' in f'/{path}' for d in rule['generated_dirs']):
            reasons.append('it is in a build/output folder')
        if path.endswith(tuple(rule['generated_suffixes'])):
            reasons.append('it is a generated or compiled file')
        size = Path(path).stat().st_size
        if size > rule['max_bytes']:
            reasons.append(
                f'it is {size / 1048576:.1f} MB (limit {rule["max_bytes"] / 1048576:.0f} MB)'
            )
        if stat is None and not reasons:
            reasons.append('it is a binary file')
        if reasons:
            findings.append(
                Finding(
                    rule='binary-files',
                    tool='check_pr',
                    code='binary',
                    file=path,
                    line=1,
                    scope='file',
                    message=f'`{path}` should not be committed: ' + ', '.join(reasons) + '.',
                )
            )
    return findings


# ----------------------------------------------------------------- dependencies


def deps_requirements(text: str) -> set[str]:
    """Package names in requirements.txt syntax."""
    names = set()
    for row in text.splitlines():
        row = row.split('#', 1)[0].strip()
        if row and not row.startswith('-'):
            names.add(re.split(r'[<>=!~\[; @]', row, maxsplit=1)[0].lower())
    return names


def deps_pyproject(text: str) -> set[str]:
    """Dependencies in pyproject.toml ([project] and Poetry)."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return set()
    names = set()
    project = data.get('project', {})
    for dep in project.get('dependencies', []):
        names |= deps_requirements(dep)
    for group in project.get('optional-dependencies', {}).values():
        for dep in group:
            names |= deps_requirements(dep)
    poetry = data.get('tool', {}).get('poetry', {})
    names |= {n.lower() for n in poetry.get('dependencies', {}) if n.lower() != 'python'}
    return names


def deps_package_json(text: str) -> set[str]:
    """dependencies, devDependencies, peer and optional dependencies in package.json."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return set()
    names = set()
    for key in ('dependencies', 'devDependencies', 'peerDependencies', 'optionalDependencies'):
        names |= set(data.get(key, {}))
    return names


def deps_vcpkg(text: str) -> set[str]:
    """Dependencies in vcpkg.json."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return set()
    return {d if isinstance(d, str) else d.get('name', '') for d in data.get('dependencies', [])}


def deps_conan(text: str) -> set[str]:
    """[requires] in conanfile.txt."""
    names, section = set(), None
    for row in text.splitlines():
        row = row.strip()
        if row.startswith('['):
            section = row
        elif row and section == '[requires]':
            names.add(row.split('/')[0])
    return names


def deps_cmake(text: str) -> set[str]:
    """FetchContent_Declare and find_package names in CMakeLists.txt."""
    return set(re.findall(r'(?:FetchContent_Declare|find_package)\s*\(\s*([A-Za-z0-9_\-]+)', text))


MANIFESTS = [
    (re.compile(r'(^|/)requirements[^/]*\.txt$'), deps_requirements),
    (re.compile(r'(^|/)pyproject\.toml$'), deps_pyproject),
    (re.compile(r'(^|/)package\.json$'), deps_package_json),
    (re.compile(r'(^|/)vcpkg\.json$'), deps_vcpkg),
    (re.compile(r'(^|/)conanfile\.txt$'), deps_conan),
    (re.compile(r'(^|/)CMakeLists\.txt$'), deps_cmake),
]


def check_new_dependencies(files: list[str], base: str, config: dict) -> list[Finding]:
    """Packages that are in a manifest now but were not on the base branch."""
    merge = run(['git', 'merge-base', base, 'HEAD']).stdout.strip() or base
    findings = []
    for path in files:
        if is_ignored(path, config) or not Path(path).is_file():
            continue
        for pattern, parser in MANIFESTS:
            if not pattern.search(path):
                continue
            old_text = git_show(merge, path)
            added = parser(Path(path).read_text()) - (parser(old_text) if old_text else set())
            added.discard('')
            if added:
                findings.append(
                    Finding(
                        rule='new-dependency',
                        tool='check_pr',
                        code='manifest',
                        file=path,
                        line=1,
                        scope='file',
                        extra={'packages': sorted(added)},
                        message=f'New dependency in `{path}`: '
                        + ', '.join(f'`{a}`' for a in sorted(added))
                        + '.',
                    )
                )
    return findings


def main() -> None:
    """Run every PR-level check."""
    config = load_config()
    base = base_ref()
    rules = config['rules']
    files = changed_files(base)
    stats = numstat(base)
    findings = [
        *check_pr_size(stats, rules['pr-size']),
        *check_file_length(files, rules['file-length'], base, config),
        *check_source_without_tests(files, config),
        *check_binary_files(stats, rules['binary-files']),
        *check_new_dependencies(files, base, config),
    ]
    write_findings(findings, 'pr-checks')


if __name__ == '__main__':
    main()
