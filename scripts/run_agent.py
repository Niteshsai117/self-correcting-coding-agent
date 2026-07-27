"""Phase 2: self-correcting agent with retry loop and full-suite regression checking.

Design note (upgrade from the original nudge-based approach): whitespace/indentation
mismatches in SEARCH blocks are now handled structurally by src/workspace.apply_edit
(whitespace-normalized line matching + auto-reindent of REPLACE to the file's actual
indentation), not by asking the model to retry and hoping it gets the whitespace right.
A model retry is now only triggered when the match still fails after whitespace
normalization - meaning the code content itself is wrong, a real reasoning problem, and
that now counts normally against the N=4 retry budget rather than being a free nudge.
See docs/PHASE0_ARCHITECTURE.md for the original design and docs/PHASE2_RESULTS.md /
docs/PHASE2_MATCHING_UPGRADE.md for results.

Usage: python3 scripts/run_agent.py <bug-id> [--max-iterations N]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmark.bugs import BUGS
from src import context, model_client, workspace, test_runner
from src.bug_setup import setup_workspace
from src.edit_parser import parse_edit_blocks
from src.prompts import build_fix_prompt, build_retry_prompt

DEFAULT_MAX_ITERATIONS = 4


def _extract_failure_lines(raw_output: str, nodeids: set) -> str:
    lines = []
    for line in raw_output.splitlines():
        for nodeid in nodeids:
            if line.startswith(f"FAILED {nodeid}") or line.startswith(f"ERROR {nodeid}"):
                lines.append(line)
    return "\n".join(lines) if lines else "(no matching summary lines found)"


def _apply_blocks(repo_path, blocks):
    """Returns (all_succeeded, failed_list) where failed_list is [(block, EditResult)]."""
    results = [(b, workspace.apply_edit(repo_path, b.file, b.old, b.new)) for b in blocks]
    failed = [(b, r) for b, r in results if not r.success]
    return (len(failed) == 0), failed


def run_agent(bug_id: str, max_iterations: int = DEFAULT_MAX_ITERATIONS):
    bug = BUGS[bug_id]
    print(f"\n{'='*70}\nBUG: {bug.id}  (max_iterations={max_iterations})\n{'='*70}")

    repo_path = setup_workspace(bug)
    python_bin = str(repo_path / ".venv" / "bin" / "python")

    print("\n--- BASELINE (before any agent action): running full suite ---")
    baseline = test_runner.run_tests(repo_path, python_bin, extra_args=bug.full_suite_args)
    print(f"passed={len(baseline.passed)} failed={len(baseline.failed)} "
          f"errored={len(baseline.errored)} duration={baseline.duration_s:.2f}s")

    if bug.target_test_nodeid not in baseline.failed and bug.target_test_nodeid not in baseline.errored:
        print(f"!! SANITY CHECK FAILED: target test not failing in baseline. Aborting.")
        return {"bug_id": bug_id, "final_outcome": "setup_error", "iterations": []}

    print(f"Confirmed target test is failing: {bug.target_test_nodeid}")

    iteration_logs = []
    feedback_note = None
    last_initial_signature = None
    final_outcome = None

    for iteration in range(1, max_iterations + 1):
        print(f"\n{'#'*70}\n# ITERATION {iteration}/{max_iterations}\n{'#'*70}")

        current_file_content = context.gather_context(repo_path, bug.file_path)

        if feedback_note is None:
            detail = test_runner.run_tests(
                repo_path, python_bin, extra_args=["--tb=long", bug.target_test_nodeid]
            )
            prompt = build_fix_prompt(
                bug.bug_report, bug.target_test_nodeid, detail.raw_output, bug.file_path, current_file_content
            )
        else:
            prompt = build_retry_prompt(
                bug.bug_report, bug.target_test_nodeid, bug.file_path, current_file_content, feedback_note
            )

        print(f"\n--- PROMPT (iteration {iteration}) ---")
        print(prompt)

        response = model_client.generate(prompt)
        model_text = response.get("response", "")
        print(f"\n--- MODEL RESPONSE (iteration {iteration}) ---")
        print(model_text)

        blocks = parse_edit_blocks(model_text)
        if blocks:
            signature = tuple((b.file, b.old, b.new) for b in blocks)
        else:
            # No parseable block: fingerprint the raw response instead, so a model
            # repeating the identical malformed text (e.g. same wrong delimiter
            # syntax) is caught too, not just repeats of successfully-parsed blocks.
            signature = ("__unparsed__", model_text.strip())

        if signature == last_initial_signature:
            print("\n!! NO PROGRESS: identical proposal to the previous iteration. Stopping.")
            final_outcome = "no_progress"
            iteration_logs.append({"iteration": iteration, "outcome": "no_progress"})
            break
        last_initial_signature = signature

        if not blocks:
            all_ok, failed = False, []
        else:
            all_ok, failed = _apply_blocks(repo_path, blocks)

        if not blocks or not all_ok:
            workspace.revert_to_baseline(repo_path)
            error_desc = failed[0][1].error if failed else "no parseable edit block"
            print(f"\n!! ITERATION {iteration} RESULT: FAIL (malformed_edit: {error_desc})")
            iteration_logs.append({"iteration": iteration, "outcome": "malformed_edit", "error": error_desc})
            feedback_note = (
                f"Your previous SEARCH block did not match the file's content, even with "
                f"whitespace/indentation normalized (error: {error_desc}). This means the code "
                f"you searched for doesn't actually appear in the file as written - re-examine "
                f"the current file content below carefully and propose a corrected fix."
            )
            continue

        print(f"\n--- DIFF (iteration {iteration}) ---")
        print(workspace.get_diff(repo_path))

        after = test_runner.run_tests(repo_path, python_bin, extra_args=bug.full_suite_args)
        print(f"\n--- AFTER FIX (iteration {iteration}): full suite ---")
        print(f"passed={len(after.passed)} failed={len(after.failed)} "
              f"errored={len(after.errored)} duration={after.duration_s:.2f}s")

        target_passing = bug.target_test_nodeid in after.passed
        regressed = test_runner.regressions(baseline, after)
        print(f"Target test passing: {target_passing}")
        print(f"Regressions vs baseline: {regressed if regressed else 'none'}")

        if target_passing and not regressed:
            final_outcome = "success"
            iteration_logs.append({"iteration": iteration, "outcome": "success"})
            print(f"\n>>> ITERATION {iteration} RESULT: SUCCESS")
            break

        elif target_passing and regressed:
            fail_summary = _extract_failure_lines(after.raw_output, regressed)
            feedback_note = (
                f"Your fix made the target test pass, but it broke previously-passing "
                f"test(s): {sorted(regressed)}.\n\n{fail_summary}\n\n"
                f"You need a fix that resolves the target test WITHOUT breaking these."
            )
            iteration_logs.append({
                "iteration": iteration, "outcome": "regression", "regressed": sorted(regressed),
            })
            print(f"\n!! ITERATION {iteration} RESULT: FAIL (regression: {sorted(regressed)})")
            workspace.revert_to_baseline(repo_path)
            continue

        else:
            target_detail = test_runner.run_tests(
                repo_path, python_bin, extra_args=["--tb=long", bug.target_test_nodeid]
            )
            feedback_note = (
                f"Your fix was applied but the target test still fails. Here is the new "
                f"traceback:\n\n{target_detail.raw_output}"
            )
            iteration_logs.append({"iteration": iteration, "outcome": "logic_incorrect"})
            print(f"\n!! ITERATION {iteration} RESULT: FAIL (logic_incorrect)")
            workspace.revert_to_baseline(repo_path)
            continue
    else:
        final_outcome = "unresolved"

    print(f"\n{'='*70}\nFINAL: {bug.id} -> {final_outcome} in {len(iteration_logs)} iteration(s)\n{'='*70}")
    return {"bug_id": bug_id, "final_outcome": final_outcome, "iterations": iteration_logs}


if __name__ == "__main__":
    bug_id_arg = sys.argv[1]
    max_iter = DEFAULT_MAX_ITERATIONS
    if "--max-iterations" in sys.argv:
        max_iter = int(sys.argv[sys.argv.index("--max-iterations") + 1])
    run_agent(bug_id_arg, max_iter)
