"""Set up the quality gate in a project with one command.

    python -m quality_gate.init [project-folder] [--force] [--check]

Writes the caller workflow, a starter quality-gate.yml and the teaching layer (AGENTS.md, CLAUDE.md,
.github/copilot-instructions.md, .pre-commit-config.yaml, .clang-format), all generated from the rules.
Existing files are kept unless --force is given. --check reports teaching files that are out of date.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from quality_gate import teaching
from quality_gate.common import GATE_DIR, load_config

DOCS_URL = 'https://github.com/stasshy/quality-gate/blob/v1/docs/code-quality.md'

STARTER = """# Project settings for the shared quality gate (stasshy/quality-gate).
# Every rule has a default there (defaults/quality-gate.yml). Only write what this project changes.

enforce: false   # shadow mode first: everything reports, nothing blocks. Switch to true after tuning.

# Paths are detected automatically (Python packages, tests, package.json, CMakeLists.txt).
# Set them only if detection guesses wrong:
# paths:
#   python_source: [src]
#   ts_root: web
#   cpp_root: cpp

# rules:
#   function-length: {warn: 60, block: 120}
"""


def generated_files(project: Path) -> dict[str, str]:
    """Return {relative path: content} for every file init manages."""
    os.chdir(project)
    config = load_config()
    return {
        '.github/workflows/quality-gate.yml': (
            GATE_DIR / 'templates' / 'caller-workflow.yml'
        ).read_text(),
        'AGENTS.md': teaching.agents_md(config, DOCS_URL),
        'CLAUDE.md': teaching.claude_md(),
        '.github/copilot-instructions.md': teaching.copilot_md(config, DOCS_URL),
        '.pre-commit-config.yaml': teaching.precommit_yaml(config),
        '.clang-format': teaching.clang_format(config),
    }


def main() -> int:
    """Write or check the managed files."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('project', nargs='?', default='.')
    parser.add_argument('--force', action='store_true', help='overwrite existing files')
    parser.add_argument(
        '--check', action='store_true', help='only report files that differ from the rules'
    )
    args = parser.parse_args()
    project = Path(args.project).resolve()
    if not (project / 'quality-gate.yml').exists() and not args.check:
        (project / 'quality-gate.yml').write_text(STARTER)
        print('created  quality-gate.yml')
    files = generated_files(project)
    stale = []
    for rel, content in files.items():
        path = project / rel
        if args.check:
            if rel != '.github/workflows/quality-gate.yml' and (
                not path.exists() or path.read_text() != content
            ):
                stale.append(rel)
            continue
        if path.exists() and not args.force:
            print(f'kept     {rel} (exists; use --force to regenerate)')
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        print(f'wrote    {rel}')
    if args.check:
        for rel in stale:
            print(f'out of date: {rel} (run: python -m quality_gate.init --force)')
        return 1 if stale else 0
    print('\nNext: add the GEMINI_KEY secret, commit these files, and open a pull request.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
