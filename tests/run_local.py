"""Run the gate action's bash steps locally against a git checkout (developer test, not used in CI runs).

    python tests/run_local.py /path/to/project-checkout [ACTION_FILE]

The checkout must have the PR branch checked out and origin/<base> available. Every `run:` step of
action.yml is executed as-is, in order, with GITHUB_ENV carried from step to step like on GitHub.
reviewdog prints its findings locally (-reporter=local, filtered to the PR diff) instead of posting,
installs and network calls are stubbed, and `uses:` steps are skipped. Exit code 0 = every step ran.

Environment: QG_EVENT=push simulates a push to main (debt report, no PR comments);
QG_BASELINE=path/to/debt.tsv is used as main's saved report; QG_INPUTS='{"max-nesting": "6"}' sets
inputs; QG_LABELS='["deps-approved"]' sets the PR's labels.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

GATE = pathlib.Path(__file__).resolve().parents[1]
BASE = os.environ.get('QG_BASE', 'origin/main')
EVENT = os.environ.get('QG_EVENT', 'pull_request')
IS_PR = EVENT == 'pull_request'

STUBS = {
    # Installs and network calls are not needed locally (the tools are already installed).
    'pip': 'echo "[stub] pip $*"',
    'sudo': 'echo "[stub] sudo $*"',
    'curl': 'echo "[stub] curl $*"',
    'npm': 'case "$*" in *--prefix*|ci*|install*) echo "[stub] npm $*";; *) exec /opt/node22/bin/npm "$@";; esac',
    'gh': ('case "$*" in *permission*) echo maintain;; *events*) echo maintainer;; "run list"*) echo 1;;\n'
           ' "run download"*) [ -n "$QG_BASELINE" ] || exit 1; a="$*"; d=${a##*--dir }; d=${d%% *}; mkdir -p "$d";'
           ' cp "$QG_BASELINE" "$d/debt.tsv";; esac'),
}


def main() -> int:
    repo = pathlib.Path(sys.argv[1]).resolve()
    action_file = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else GATE / 'action.yml'
    action = yaml.safe_load(action_file.read_text())
    inputs = {name: str(spec.get('default', '')) for name, spec in action.get('inputs', {}).items()}
    inputs.update({k: str(v).lower() if isinstance(v, bool) else str(v)
                   for k, v in json.loads(os.environ.get('QG_INPUTS', '{}')).items()})
    context = {
        'github.event_name': EVENT,
        'github.base_ref || github.event.repository.default_branch': BASE.split('/', 1)[1],
        'github.base_ref': BASE.split('/', 1)[1],
        'github.token': 'local',
        'github.repository': 'local/repo',
        'github.workflow_ref': 'local/repo/.github/workflows/quality-gate.yml@refs/pull/1/merge',
        'github.event.pull_request.number': '1',
        'github.event.pull_request.head.sha': 'abc123',
        'toJSON(github.event.pull_request.labels.*.name)': os.environ.get('QG_LABELS', '[]'),
        'steps.depreview.outputs.vulnerable-changes': '[]',
        'steps.depreview.outputs.invalid-license-changes': '{}',
        'steps.summary.outputs.blocked': '0',
    }

    def expr(text):
        def one(match):
            key = match.group(1).strip()
            if key in context:
                return context[key]
            if key.startswith('inputs.'):
                return inputs[key[len('inputs.'):]]
            raise KeyError(f'unknown expression: {key}')
        return re.sub(r'\$\{\{(.+?)\}\}', one, str(text))

    tmp = pathlib.Path(tempfile.mkdtemp(prefix='qg-local-'))
    (tmp / 'bin').mkdir()
    for name, body in STUBS.items():
        path = tmp / 'bin' / name
        path.write_text(f'#!/bin/bash\n{body}\n')
        path.chmod(0o755)
    github_env = tmp / 'github_env'
    env = dict(os.environ)
    env.update({
        'PATH': f'{tmp / "bin"}:{os.environ.get("QG_REVIEWDOG_DIR", "/tmp/rd")}:{env["PATH"]}',
        'RUNNER_TEMP': str(tmp / 'runner'),
        'GITHUB_ACTION_PATH': str(action_file.resolve().parent),
        'GITHUB_ENV': str(github_env),
        'GITHUB_STEP_SUMMARY': str(tmp / 'summary'),
        'QG_REPORTER': 'local',
        'QG_DIFF_CMD': f'git diff {BASE}...HEAD',
    })
    if os.environ.get('QG_BASELINE'):
        env['QG_BASELINE'] = str(pathlib.Path(os.environ['QG_BASELINE']).resolve())
    (tmp / 'runner').mkdir()

    failed = []
    for step in action['runs']['steps']:
        if 'run' not in step:
            continue
        name = step.get('name', step['run'].splitlines()[0])
        step_env = dict(env, GITHUB_OUTPUT=str(tmp / 'output'))
        step_env.update({k: expr(v) for k, v in (step.get('env') or {}).items()})
        github_env.write_text('')
        print(f'\n===== {name}', flush=True)
        result = subprocess.run(['bash', '--noprofile', '--norc', '-eo', 'pipefail', '-c', expr(step['run'])],
                                cwd=repo, env=step_env)
        print(f'----- exit {result.returncode}')
        if result.returncode:
            failed.append(name)
        for line in github_env.read_text().splitlines():   # GITHUB_ENV: KEY=VALUE lines
            if '=' in line:
                key, value = line.split('=', 1)
                env[key] = value
    shutil.rmtree(repo / 'qg-report', ignore_errors=True)
    print(f'\nQG_TMP={env.get("QG_TMP")}')
    print('Steps that crashed:', failed or 'none')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
