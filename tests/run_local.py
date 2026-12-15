"""Run the gate's own bash steps locally against a git checkout (developer test, not used in CI runs).

    python tests/run_local.py /path/to/project-checkout [job ...]

The checkout must have the PR branch checked out and origin/<base> available. Each `run:` step of the
chosen jobs in .github/workflows/gate.yml is executed as-is, except that reviewdog prints its findings
locally (-reporter=local, filtered to the PR diff) instead of posting to GitHub, and installs/network
calls are stubbed. `uses:` steps are skipped. Exit code 0 means every step ran (findings are expected).

Environment: QG_EVENT=push simulates a push to main (debt report, no PR comments);
QG_BASELINE=path/to/debt.tsv is used as main's saved report; QG_INPUTS='{"max-nesting": 6}' sets inputs.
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
WORKFLOW = yaml.safe_load((GATE / '.github/workflows/gate.yml').read_text())
BASE = os.environ.get('QG_BASE', 'origin/main')
EVENT = os.environ.get('QG_EVENT', 'pull_request')
IS_PR = EVENT == 'pull_request'

INPUTS = {name: spec.get('default') for name, spec in WORKFLOW[True]['workflow_call']['inputs'].items()}
INPUTS.update(json.loads(os.environ.get('QG_INPUTS', '{}')))
CONTEXT = {
    'github.base_ref': BASE.split('/', 1)[1],
    'github.token': 'local',
    'github.repository': 'local/repo',
    'github.event.pull_request.number': '1',
    'toJSON(github.event.pull_request.labels.*.name)': json.dumps(json.loads(os.environ.get('QG_LABELS', '[]'))),
    "github.event_name == 'pull_request'": str(IS_PR).lower(),
    'steps.summary.outputs.blocked': '0',
    "github.base_ref || github.event.repository.default_branch": BASE.split('/', 1)[1],
    'github.event.pull_request.head.sha': 'abc123',
    'github.workflow_ref': 'local/repo/.github/workflows/quality-gate.yml@refs/pull/1/merge',
    'toJSON(needs)': os.environ.get('QG_NEEDS', json.dumps({j: {'result': 'success', 'outputs': {'blocked': 'false'}}
                                                          for j in ['python', 'typescript', 'cpp', 'hygiene', 'deps', 'codeql']})),
    "inputs.size-limits-block && 'error' || 'warn'": 'error' if INPUTS['size-limits-block'] else 'warn',
    "inputs.enforce && github.event_name == 'pull_request'": str(bool(INPUTS['enforce']) and IS_PR).lower(),
}

STUBS = {
    # Installs and network calls are not needed locally (tools are already installed).
    'pip': 'echo "[stub] pip $*"',
    'sudo': 'echo "[stub] sudo $*"',
    'curl': 'echo "[stub] curl $*"',
    'gh': ('case "$*" in *permission*) echo maintain;; *events*) echo maintainer;; "run list"*) echo 1;;\n'
           ' "run download"*) [ -n "$QG_BASELINE" ] || exit 1; a="$*"; d=${a##*--dir }; d=${d%% *}; mkdir -p "$d";'
           ' cp "$QG_BASELINE" "$d/debt.tsv";; esac'),
    'npm': 'case "$*" in *.qg/node*|ci*) echo "[stub] npm $*";; *) exec /opt/node22/bin/npm "$@";; esac',
}


def expr(text: str) -> str:
    """Resolve the ${{ ... }} expressions used in gate.yml from inputs and CONTEXT."""
    def one(match):
        key = match.group(1).strip()
        if key in CONTEXT:
            return str(CONTEXT[key])
        if key.startswith('inputs.'):
            value = INPUTS[key[len('inputs.'):]]
            return str(value).lower() if isinstance(value, bool) else str(value)
        if key.startswith('env.'):
            return str(WORKFLOW['env'][key[4:]])
        raise KeyError(f'unknown expression: {key}')
    return re.sub(r'\$\{\{(.+?)\}\}', one, str(text))


def main() -> int:
    repo = pathlib.Path(sys.argv[1]).resolve()
    jobs = sys.argv[2:] or ['python', 'typescript', 'cpp', 'hygiene', 'deps', 'decision']
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='qg-local-'))
    (tmp / 'bin').mkdir()
    for name, body in STUBS.items():
        path = tmp / 'bin' / name
        path.write_text(f'#!/bin/bash\n{body}\n')
        path.chmod(0o755)
    for old in ('qg-debt', 'qg-baseline', 'qg-report'):
        shutil.rmtree(repo / old, ignore_errors=True)
    qg = repo / '.qg'
    if not qg.exists():
        qg.symlink_to(GATE)
    subprocess.run(['git', '-C', str(repo), 'config', 'core.excludesFile', str(tmp / 'ignore')], check=True)
    (tmp / 'ignore').write_text('.qg\nqg-*\n.clang-tidy\n')

    env = dict(os.environ)
    env.update({k: expr(v) for k, v in WORKFLOW['env'].items()})
    env['PATH'] = f'{tmp / "bin"}:{os.environ.get("QG_REVIEWDOG_DIR", "/tmp/rd")}:{env["PATH"]}'
    env['QG_REPORTER'] = 'local'
    env['QG_DIFF_CMD'] = f'git diff {BASE}...HEAD'
    if os.environ.get('QG_BASELINE'):
        env['QG_BASELINE'] = str(pathlib.Path(os.environ['QG_BASELINE']).resolve())
    failed = []
    for job in jobs:
        CONTEXT["contains(steps.*.outcome, 'failure')"] = 'false'
        for step in WORKFLOW['jobs'][job]['steps']:
            if 'run' not in step:
                continue
            cond = str(step.get('if', ''))
            if ("github.event_name == 'pull_request'" in cond and not IS_PR) or \
               ("github.event_name != 'pull_request'" in cond and IS_PR):
                continue
            name = step.get('name', step['run'].splitlines()[0])
            script = expr(step['run']).replace(
                '-reporter=github-pr-review', f'-reporter=local -diff="git diff {BASE}...HEAD"')
            step_env = dict(env, GITHUB_OUTPUT=str(tmp / 'out'), GITHUB_STEP_SUMMARY=str(tmp / 'summary'))
            step_env.update({k: expr(v) for k, v in (WORKFLOW['jobs'][job].get('env') or {}).items()})
            step_env.update({k: expr(v) for k, v in (step.get('env') or {}).items()})
            print(f'\n===== {job} / {name}', flush=True)
            result = subprocess.run(['bash', '-eo', 'pipefail', '-c', script], cwd=repo, env=step_env)
            expected_fail = step.get('continue-on-error') is True
            print(f'----- exit {result.returncode}' + (' (blocking step: findings)' if result.returncode and expected_fail else ''))
            if result.returncode and expected_fail:
                CONTEXT["contains(steps.*.outcome, 'failure')"] = 'true'
            if result.returncode and not expected_fail:
                failed.append(f'{job} / {name}')
    print('\nSteps that crashed:', failed or 'none')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
