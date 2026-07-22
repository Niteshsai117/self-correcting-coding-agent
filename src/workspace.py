"""Git-backed workspace operations against a target bug repo.

Per the Phase 0 architecture doc's repository-topology rule: every function here takes
an explicit repo_path and refuses to operate on PROJECT_ROOT (this project's own repo),
never relying on inherited process cwd.
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class UnsafeRepoPathError(RuntimeError):
    pass


def _assert_safe(repo_path: Path) -> Path:
    repo_path = Path(repo_path).resolve()
    if repo_path == PROJECT_ROOT or PROJECT_ROOT in repo_path.parents:
        raise UnsafeRepoPathError(
            f"Refusing to run a destructive git op against project repo path: {repo_path}"
        )
    return repo_path


@dataclass
class EditResult:
    success: bool
    error: str | None = None


def read_file(repo_path, path: str) -> str:
    return (Path(repo_path) / path).read_text()


def apply_edit(repo_path, path: str, old: str, new: str) -> EditResult:
    repo_path = _assert_safe(repo_path)
    target = repo_path / path
    content = target.read_text()
    count = content.count(old)
    if count == 0:
        return EditResult(False, "not_found")
    if count > 1:
        return EditResult(False, f"ambiguous_match({count})")
    target.write_text(content.replace(old, new, 1))
    return EditResult(True, None)


def get_diff(repo_path) -> str:
    repo_path = _assert_safe(repo_path)
    return subprocess.run(
        ["git", "-C", str(repo_path), "diff"], capture_output=True, text=True
    ).stdout


def revert_to_baseline(repo_path) -> None:
    repo_path = _assert_safe(repo_path)
    subprocess.run(["git", "-C", str(repo_path), "checkout", "--", "."], check=True)
