import os
import subprocess
from pathlib import Path

import pytest


class RepoPath(type(Path())):
    """A Path that also carries git helpers (Path itself takes no attributes)."""


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A small git repo laid out like the station."""
    monkeypatch.setenv("HOME", str(tmp_path))
    for k, v in {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "t@example.org",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "t@example.org",
        "GIT_CONFIG_NOSYSTEM": "1",
    }.items():
        monkeypatch.setenv(k, v)
    root = RepoPath(tmp_path / "repo")
    root.mkdir()

    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], check=True, text=True, capture_output=True).stdout.strip()

    git("init", "-q", "-b", "main")
    files = {
        "flake.nix": "{ }\n",
        "flake.lock": '{"nodes": {"root": {"inputs": {}}}, "root": "root", "version": 7}\n',
        "keel/boot.nix": "{ }\n",
        "deck/niri.nix": "{ }\n",
        "paint/watches.json": "{}\n",
        "README.md": "hi\n",
        "RULES.md": "rules\n",
    }
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    git("add", "-A")
    git("commit", "-q", "-m", "start")

    def commit(changes: dict, message: str = "change") -> str:
        for name, text in changes.items():
            p = root / name
            if text is None:
                p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
        git("add", "-A")
        git("commit", "-q", "-m", message)
        return git("rev-parse", "HEAD")

    root.git = git
    root.commit = commit
    return root
