"""Phase 1 baseline: single-shot fix attempt, no retry loop.

read bug report + failing test -> propose fix via qwen2.5-coder:7b -> apply via
search/replace -> run full suite -> report pass/fail.

Usage: python3 scripts/run_baseline.py <bug-id>
"""

import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmark.bugs import BUGS
from src import model_client, workspace, test_runner
from src.edit_parser import parse_edit_blocks
from src.prompts import build_fix_prompt

WORKSPACE_ROOT = Path("/Users/user/Projects/scab-workspace/bugs")


def setup_workspace(bug) -> Path:
    repo_path = WORKSPACE_ROOT / bug.id
    if repo_path.exists():
        shutil.rmtree(repo_path)
    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)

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

    print("[setup] creating venv + installing deps")
    subprocess.run(["python3", "-m", "venv", str(repo_path / ".venv")], check=True)
    python_bin = str(repo_path / ".venv" / "bin" / "python")
    pip = str(repo_path / ".venv" / "bin" / "pip")

    subprocess.run([pip, "install", "-q", "-e", "."], cwd=repo_path, check=True)
    subprocess.run([pip, "install", "-q", "pytest", "pytest-socket"], cwd=repo_path, check=True)
    for cmd in bug.install_cmds:
        subprocess.run([pip, "install", "-q", *cmd], cwd=repo_path, check=True)

    return repo_path


def main(bug_id: str):
    bug = BUGS[bug_id]
    print(f"\n{'='*70}\nBUG: {bug.id}\n{'='*70}")

    repo_path = setup_workspace(bug)
    python_bin = str(repo_path / ".venv" / "bin" / "python")

    print("\n--- BASELINE (before fix): running full suite ---")
    before = test_runner.run_tests(repo_path, python_bin, extra_args=bug.full_suite_args)
    print(f"passed={len(before.passed)} failed={len(before.failed)} "
          f"errored={len(before.errored)} duration={before.duration_s:.2f}s")

    if bug.target_test_nodeid not in before.failed and bug.target_test_nodeid not in before.errored:
        print(f"!! SANITY CHECK FAILED: target test {bug.target_test_nodeid} is not "
              f"failing in the baseline run. Aborting.")
        print(before.raw_output[-3000:])
        return

    print(f"Confirmed target test is failing: {bug.target_test_nodeid}")

    print("\n--- capturing detailed traceback for target test ---")
    detail = test_runner.run_tests(
        repo_path, python_bin,
        extra_args=["--tb=long", bug.target_test_nodeid],
    )
    traceback_text = detail.raw_output

    print("\n--- PROMPT sent to qwen2.5-coder:7b ---")
    file_content = workspace.read_file(repo_path, bug.file_path)
    prompt = build_fix_prompt(bug.bug_report, bug.target_test_nodeid, traceback_text, bug.file_path, file_content)
    print(prompt)

    print("\n--- MODEL RESPONSE ---")
    response = model_client.generate(prompt)
    model_text = response.get("response", "")
    print(model_text)

    edit_blocks = parse_edit_blocks(model_text)
    if not edit_blocks:
        print("\n!! RESULT: FAIL (malformed_edit) - no edit blocks parsed from model output")
        return

    print(f"\n--- APPLYING {len(edit_blocks)} edit block(s) ---")
    for i, block in enumerate(edit_blocks):
        result = workspace.apply_edit(repo_path, block.file, block.old, block.new)
        print(f"block {i}: file={block.file} success={result.success} error={result.error}")
        if not result.success:
            print(f"\n!! RESULT: FAIL (malformed_edit: {result.error})")
            return

    print("\n--- DIFF ---")
    print(workspace.get_diff(repo_path))

    print("\n--- AFTER FIX: running full suite ---")
    after = test_runner.run_tests(repo_path, python_bin, extra_args=bug.full_suite_args)
    print(f"passed={len(after.passed)} failed={len(after.failed)} "
          f"errored={len(after.errored)} duration={after.duration_s:.2f}s")

    target_passing = bug.target_test_nodeid in after.passed
    regressed = test_runner.regressions(before, after)

    print(f"\nTarget test passing now: {target_passing}")
    print(f"Regressions vs baseline: {regressed if regressed else 'none'}")

    if target_passing and not regressed:
        print("\n>>> RESULT: SUCCESS")
    elif target_passing and regressed:
        print("\n>>> RESULT: FAIL (fix works but introduced regressions)")
    else:
        print("\n>>> RESULT: FAIL (target test still not passing)")


if __name__ == "__main__":
    main(sys.argv[1])
