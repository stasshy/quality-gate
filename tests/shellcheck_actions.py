"""Shellcheck every bash `run:` step of the gate's actions (actionlint only checks workflow files).

    python tests/shellcheck_actions.py [action.yml ...]
"""
import pathlib
import re
import subprocess
import sys
import tempfile

import yaml

GATE = pathlib.Path(__file__).resolve().parents[1]
files = [pathlib.Path(f) for f in sys.argv[1:]] or [GATE / 'action.yml', GATE / 'ai-review' / 'action.yml']
failed = 0
for action in files:
    steps = yaml.safe_load(action.read_text())['runs']['steps']
    for number, step in enumerate(steps, 1):
        if 'run' not in step:
            continue
        # ${{ ... }} is replaced by a plain word, as GitHub does before bash sees the script.
        script = re.sub(r'\$\{\{.+?\}\}', 'GHA_EXPR', step['run'])
        with tempfile.NamedTemporaryFile('w', suffix='.sh', delete=False) as tmp:
            tmp.write('#!/usr/bin/env bash\nset -eo pipefail\n' + script)
        result = subprocess.run(['shellcheck', '-x', '-e', 'SC1091', tmp.name], capture_output=True, text=True)
        name = step.get('name', f'step {number}')
        if result.returncode:
            failed += 1
            print(f'--- {action.relative_to(GATE)}: {name}\n{result.stdout}')
print(f'shellcheck: {failed} step(s) with findings' if failed else 'shellcheck: all steps clean')
sys.exit(1 if failed else 0)
