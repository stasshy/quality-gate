"""Detect which languages a PR touches; writes outputs for the workflow's job conditions."""

from __future__ import annotations

import os
import re

from quality_gate.common import CPP_EXT, PY_EXT, TS_EXT, changed_files, is_ignored, load_config

MANIFEST_RE = re.compile(
    r'(^|/)(requirements[^/]*\.txt|pyproject\.toml|package(-lock)?\.json|vcpkg\.json|'
    r'conanfile\.txt|CMakeLists\.txt)$'
)


def main() -> None:
    """Print and export python/typescript/cpp/deps flags."""
    config = load_config()
    files = [f for f in changed_files(include_deleted=False) if not is_ignored(f, config)]
    flags = {
        'python': any(f.endswith(PY_EXT) for f in files),
        'typescript': any(f.endswith(TS_EXT) for f in files),
        'cpp': any(f.endswith(CPP_EXT) for f in files),
        'deps': any(MANIFEST_RE.search(f) for f in files),
        'files': len(files),
    }
    for key, value in flags.items():
        print(f'{key}={str(value).lower()}')
    output = os.environ.get('GITHUB_OUTPUT')
    if output:
        with open(output, 'a') as fh:
            for key, value in flags.items():
                fh.write(f'{key}={str(value).lower()}\n')


if __name__ == '__main__':
    main()
