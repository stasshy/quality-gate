"""Shared fixtures: a throw-away git repo with a base branch and a PR branch."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))


def git(*args: str, cwd: Path) -> str:
    """Run git in a folder."""
    return subprocess.run(
        ['git', *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A git repo on branch `main`; tests commit a base, then switch to `feature`."""
    git('init', '-q', '-b', 'main', cwd=tmp_path)
    git('config', 'user.email', 't@t.t', cwd=tmp_path)
    git('config', 'user.name', 't', cwd=tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('QG_BASE', 'main')
    for var in ('GITHUB_TOKEN', 'GITHUB_EVENT_PATH', 'GITHUB_STEP_SUMMARY', 'QG_LABELS'):
        monkeypatch.delenv(var, raising=False)

    class Repo:
        path = tmp_path

        def write(self, rel: str, text: str) -> None:
            p = tmp_path / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)

        def commit(self, msg: str = 'c') -> None:
            git('add', '-A', cwd=tmp_path)
            git('commit', '-q', '-m', msg, cwd=tmp_path)

        def branch(self, name: str = 'feature') -> None:
            git('checkout', '-q', '-b', name, cwd=tmp_path)

    os.environ.pop('GITHUB_BASE_REF', None)
    return Repo()
