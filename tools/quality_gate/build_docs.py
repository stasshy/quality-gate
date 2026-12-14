"""Regenerate docs/code-quality.md in the gate repo from the default rules (run before tagging a release)."""

from __future__ import annotations

import sys

from quality_gate import teaching
from quality_gate.common import GATE_DIR, load_config, load_meta


def main() -> int:
    """Write docs/code-quality.md; with --check, fail if it is out of date."""
    config = load_config(GATE_DIR / 'defaults' / 'quality-gate.yml')
    text = teaching.code_quality_md(config, load_meta())
    path = GATE_DIR / 'docs' / 'code-quality.md'
    if '--check' in sys.argv:
        if not path.exists() or path.read_text() != text:
            print('docs/code-quality.md is out of date: run python -m quality_gate.build_docs')
            return 1
        return 0
    path.write_text(text)
    print(f'wrote {path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
