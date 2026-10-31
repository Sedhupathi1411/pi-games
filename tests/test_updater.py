import subprocess
from pathlib import Path

import pytest

from pigames import updater


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def commit(repo: Path, message: str) -> None:
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-m", message)


@pytest.fixture
def remote_and_clone(tmp_path: Path) -> tuple[Path, Path]:
    remote, clone = tmp_path / "remote", tmp_path / "clone"
    git(tmp_path, "init", "-q", "-b", "main", str(remote))
    commit(remote, "initial")
    git(tmp_path, "clone", "-q", str(remote), str(clone))
    return remote, clone


def test_detects_and_applies_new_commits(remote_and_clone: tuple[Path, Path]) -> None:
    remote, clone = remote_and_clone
    assert updater.commits_behind(clone) == 0

    commit(remote, "new game")
    commit(remote, "fix")
    assert updater.commits_behind(clone) == 2

    updater.apply(clone)
    assert updater.commits_behind(clone) == 0


def test_refuses_to_merge_diverged_history(remote_and_clone: tuple[Path, Path]) -> None:
    remote, clone = remote_and_clone
    commit(remote, "upstream")
    commit(clone, "local edit on the pi")
    with pytest.raises(updater.UpdateError):
        updater.apply(clone)


def test_reports_missing_repo(tmp_path: Path) -> None:
    with pytest.raises(updater.UpdateError):
        updater.commits_behind(tmp_path)
