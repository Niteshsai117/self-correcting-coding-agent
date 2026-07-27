"""Shared bug-workspace setup: clone, checkout bug-state commit, apply the target
test from the fix commit, create a venv, install deps. Used by both the Phase 1
baseline script and the Phase 2 self-correcting agent so setup logic isn't duplicated.
"""

import os
import shutil
import subprocess
from pathlib import Path

# Resolved relative to the current user's home dir, not hardcoded, so this file
# doesn't embed a specific machine's username. Override with SCAB_WORKSPACE_ROOT.
WORKSPACE_ROOT = Path(
    os.environ.get("SCAB_WORKSPACE_ROOT", str(Path.home() / "Projects" / "scab-workspace" / "bugs"))
)


def setup_workspace(bug, workspace_root: Path = WORKSPACE_ROOT) -> Path:
    repo_path = workspace_root / bug.id
    if repo_path.exists():
        shutil.rmtree(repo_path)
    workspace_root.mkdir(parents=True, exist_ok=True)

    print(f"[setup] cloning {bug.source_clone_path} -> {repo_path}")
    subprocess.run(["git", "clone", "--quiet", bug.source_clone_path, str(repo_path)], check=True)
    subprocess.run(["git", "-C", str(repo_path), "checkout", "--quiet", bug.bug_commit], check=True)

    print(f"[setup] applying target test from {bug.fix_commit} ({bug.test_file_path})")
    show = subprocess.run(
        ["git", "-C", str(repo_path), "show", bug.fix_commit, "--", bug.test_file_path],
        capture_output=True, text=True, check=True,
    )
    apply_proc = subprocess.run(
        ["git", "-C", str(repo_path), "apply", "-"],
        input=show.stdout, capture_output=True, text=True,
    )
    if apply_proc.returncode != 0:
        raise RuntimeError(f"failed to apply target test patch: {apply_proc.stderr}")

    # Commit the test-patch so it survives `git checkout -- .` between agent retry
    # iterations. revert_to_baseline() must only undo the agent's own source edits -
    # never the test file that defines the bug scenario - or every iteration after the
    # first revert would silently run against the wrong (unpatched) test suite.
    subprocess.run(["git", "-C", str(repo_path), "add", bug.test_file_path], check=True)
    subprocess.run(
        ["git", "-C", str(repo_path),
         "-c", "user.email=agent@local", "-c", "user.name=phase2-setup",
         "commit", "-q", "-m", f"test: add target failing test from {bug.fix_commit}"],
        check=True,
    )

    print("[setup] creating venv + installing deps")
    subprocess.run(["python3", "-m", "venv", str(repo_path / ".venv")], check=True)
    pip = str(repo_path / ".venv" / "bin" / "pip")

    subprocess.run([pip, "install", "-q", "-e", "."], cwd=repo_path, check=True)
    subprocess.run([pip, "install", "-q", "pytest", "pytest-socket"], cwd=repo_path, check=True)
    for cmd in bug.install_cmds:
        subprocess.run([pip, "install", "-q", *cmd], cwd=repo_path, check=True)

    return repo_path
