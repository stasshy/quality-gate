"""Shared helpers: configuration, git diff, findings format."""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

GATE_DIR = Path(__file__).resolve().parents[2]  # the checked-out quality-gate repo
DEFAULTS_DIR = GATE_DIR / 'defaults'

PY_EXT = ('.py',)
TS_EXT = ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs')
CPP_EXT = ('.c', '.cc', '.cpp', '.cxx', '.h', '.hh', '.hpp', '.hxx')
CPP_SOURCE_EXT = ('.c', '.cc', '.cpp', '.cxx')
CPP_HEADER_EXT = ('.h', '.hh', '.hpp', '.hxx')


# ---------------------------------------------------------------- findings


@dataclass
class Finding:
    """One problem reported by a tool, before classification.

    scope:
        line     - kept only if `line` was changed in the PR
        range    - kept if any line in [line, end_line] was changed (functions, format hunks)
        file     - kept if the file was changed in the PR
        pr       - always kept (PR-level checks)
    severity_hint: 'warn' or 'block' for rules whose severity is 'auto'.
    level: security/dependency level (low, medium, moderate, high, critical).
    value: measured metric for threshold rules (complexity, length, parameters, ...).
    """

    rule: str
    message: str
    tool: str
    code: str = ''
    file: str | None = None
    line: int | None = None
    end_line: int | None = None
    scope: str = 'line'
    value: float | None = None
    severity_hint: str | None = None
    level: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def write_findings(findings: list[Finding], name: str, out_dir: str | Path = 'qg-findings') -> Path:
    """Write findings as JSON for the classify step."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f'{name}.json'
    path.write_text(json.dumps([asdict(f) for f in findings], indent=1))
    print(f'[{name}] {len(findings)} raw finding(s) written to {path}')
    return path


def write_notes(notes: list[str], name: str, out_dir: str | Path = 'qg-findings') -> None:
    """Write notes (skipped tools, setup problems) shown in the job summary."""
    if not notes:
        return
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f'{name}.notes.txt').write_text('\n'.join(notes) + '\n')
    for note in notes:
        print(f'[{name}] note: {note}')


def read_notes(directory: str | Path) -> list[str]:
    """Read every notes file in a directory."""
    notes = []
    for path in sorted(Path(directory).glob('*.notes.txt')):
        notes += [line for line in path.read_text().splitlines() if line]
    return notes


def format_diff_ranges(original: str, formatted: str) -> list[tuple[int, int]]:
    """Return (start, end) line ranges in `original` that the formatter would change."""
    import difflib

    ranges = []
    matcher = difflib.SequenceMatcher(
        None, original.splitlines(), formatted.splitlines(), autojunk=False
    )
    for tag, i1, i2, _j1, _j2 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        start = i1 + 1
        end = max(i2, i1 + 1)
        ranges.append((start, end))
    return ranges


def read_findings(directory: str | Path) -> list[Finding]:
    """Read every findings JSON file in a directory."""
    findings = []
    for path in sorted(Path(directory).glob('*.json')):
        for item in json.loads(path.read_text()):
            findings.append(Finding(**item))
    return findings


# ---------------------------------------------------------------- configuration


def deep_merge(base: dict, override: dict) -> dict:
    """Return base updated recursively with override (lists are replaced, not merged)."""
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def load_config(project_file: str | Path = 'quality-gate.yml') -> dict:
    """Load the default catalog merged with the project's quality-gate.yml, if it exists."""
    config = yaml.safe_load((DEFAULTS_DIR / 'quality-gate.yml').read_text())
    path = Path(project_file)
    if path.exists():
        config = deep_merge(config, yaml.safe_load(path.read_text()) or {})
    return config


def load_meta() -> dict:
    """Load the teaching text (what/why/fix) for every rule."""
    return yaml.safe_load((DEFAULTS_DIR / 'rules-meta.yml').read_text())


# ---------------------------------------------------------------- git


def run(
    cmd: list[str], cwd: str | Path | None = None, check: bool = False
) -> subprocess.CompletedProcess:
    """Run a command and capture its output as text."""
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=check)


def base_ref() -> str:
    """Return the git ref of the PR base branch."""
    explicit = os.environ.get('QG_BASE')
    if explicit:
        return explicit
    branch = os.environ.get('GITHUB_BASE_REF') or 'main'
    return f'origin/{branch}'


def merge_base(base: str) -> str:
    """Return the merge base between the PR head and the base branch."""
    result = run(['git', 'merge-base', base, 'HEAD'])
    return result.stdout.strip() or base


def changed_files(base: str | None = None, include_deleted: bool = False) -> list[str]:
    """Return files changed in the PR, relative to the repo root."""
    base = base or base_ref()
    filt = 'ACMRD' if include_deleted else 'ACMR'
    out = run(['git', 'diff', '--name-only', f'--diff-filter={filt}', f'{base}...HEAD']).stdout
    return [line for line in out.splitlines() if line]


def added_files(base: str | None = None) -> set[str]:
    """Return files newly added in the PR."""
    base = base or base_ref()
    out = run(['git', 'diff', '--name-only', '--diff-filter=A', f'{base}...HEAD']).stdout
    return {line for line in out.splitlines() if line}


HUNK_RE = re.compile(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@')


def changed_lines(base: str | None = None) -> dict[str, set[int]]:
    """Return {file: set of changed line numbers in the new version} from `git diff --unified=0`."""
    base = base or base_ref()
    out = run(
        ['git', 'diff', '--unified=0', '--no-color', '--no-ext-diff', f'{base}...HEAD']
    ).stdout
    result: dict[str, set[int]] = {}
    current = None
    for row in out.splitlines():
        if row.startswith('+++ '):
            path = row[4:]
            current = None if path == '/dev/null' else path[2:] if path.startswith('b/') else path
            if current:
                result.setdefault(current, set())
        elif row.startswith('@@') and current:
            match = HUNK_RE.match(row)
            if match:
                start = int(match.group(1))
                count = int(match.group(2)) if match.group(2) is not None else 1
                result[current].update(range(start, start + count))
    return result


def is_ignored(path: str, config: dict) -> bool:
    """Return True if a path is in an ignored folder (node_modules, build, ...)."""
    return any(part in f'/{path}' for part in (f'/{p}' for p in config['paths']['ignore']))


def filter_ext(files: list[str], extensions: tuple[str, ...], config: dict) -> list[str]:
    """Keep existing files with the given extensions that are not ignored."""
    return [
        f
        for f in files
        if f.endswith(extensions) and not is_ignored(f, config) and Path(f).is_file()
    ]


FIRST_NUMBERS_RE = re.compile(r'\((\d+) > (\d+)\)')


def numbers_in(message: str) -> float | None:
    """Return the measured value from messages like 'too complex (16 > 10)'."""
    match = FIRST_NUMBERS_RE.search(message)
    return float(match.group(1)) if match else None


def tool_available(name: str) -> bool:
    """Return True if an executable is on PATH."""
    return run(['bash', '-lc', f'command -v {name}']).returncode == 0
