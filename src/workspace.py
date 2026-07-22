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


def _line_indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _min_indent(lines: list[str]) -> int:
    indents = [_line_indent(l) for l in lines if l.strip() != ""]
    return min(indents) if indents else 0


def _find_matches(file_lines: list[str], old_lines: list[str]) -> list[int]:
    """Whitespace-insensitive line-content match: strip each line before comparing,
    so indentation differences alone never cause a match failure."""
    stripped_old = [l.strip() for l in old_lines]
    n = len(old_lines)
    return [
        i for i in range(len(file_lines) - n + 1)
        if [l.strip() for l in file_lines[i:i + n]] == stripped_old
    ]


def _reindent(new_lines: list[str], old_base_indent: int, file_base_indent: int) -> list[str]:
    """Re-indent REPLACE lines to the indentation level actually found in the file,
    preserving each line's indentation *relative to* the SEARCH block's own base."""
    result = []
    for line in new_lines:
        if line.strip() == "":
            result.append("")
            continue
        relative = max(_line_indent(line) - old_base_indent, 0)
        result.append(" " * (file_base_indent + relative) + line.lstrip(" "))
    return result


def apply_edit(repo_path, path: str, old: str, new: str) -> EditResult:
    """Matches SEARCH against the file with whitespace normalized (leading/trailing
    stripped per line), then auto-reindents REPLACE to the file's actual indentation
    before applying. A match failure here means the code content itself doesn't match
    even ignoring formatting - a real content/reasoning mismatch, not a whitespace one.
    """
    repo_path = _assert_safe(repo_path)
    target = repo_path / path
    content = target.read_text()

    file_lines = content.split("\n")
    old_lines = old.split("\n")
    new_lines = new.split("\n")

    matches = _find_matches(file_lines, old_lines)
    if len(matches) == 0:
        return EditResult(False, "not_found")
    if len(matches) > 1:
        return EditResult(False, f"ambiguous_match({len(matches)})")

    start = matches[0]
    file_base_indent = _min_indent(file_lines[start:start + len(old_lines)])
    old_base_indent = _min_indent(old_lines)
    reindented_new = _reindent(new_lines, old_base_indent, file_base_indent)

    updated_lines = file_lines[:start] + reindented_new + file_lines[start + len(old_lines):]
    target.write_text("\n".join(updated_lines))
    return EditResult(True, None)


def get_diff(repo_path) -> str:
    repo_path = _assert_safe(repo_path)
    return subprocess.run(
        ["git", "-C", str(repo_path), "diff"], capture_output=True, text=True
    ).stdout


def revert_to_baseline(repo_path) -> None:
    repo_path = _assert_safe(repo_path)
    subprocess.run(["git", "-C", str(repo_path), "checkout", "--", "."], check=True)
