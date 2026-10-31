"""Self-update via git: the console runs straight from a git checkout.

Only fast-forwards are applied, so local edits on the Pi can never be merged
or overwritten silently; the update just fails with a readable error instead.
"""

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TIMEOUT_SECONDS = 30


class UpdateError(Exception):
    pass


def commits_behind(repo: Path = REPO) -> int:
    """Fetch from the remote and count the commits we don't have yet."""
    _git(repo, "fetch", "--quiet")
    return int(_git(repo, "rev-list", "--count", "HEAD..@{upstream}"))


def apply(repo: Path = REPO) -> None:
    _git(repo, "pull", "--ff-only", "--quiet")


def _git(repo: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=True,
        )
    except subprocess.CalledProcessError as error:
        lines = error.stderr.strip().splitlines() or [f"git {args[0]} failed"]
        raise UpdateError(lines[-1]) from error
    except (OSError, subprocess.TimeoutExpired) as error:
        raise UpdateError(f"git {args[0]}: {error}") from error
    return result.stdout.strip()
