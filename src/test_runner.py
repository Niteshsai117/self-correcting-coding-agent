"""Runs a repo's test suite via its own venv and returns structured per-test results.

Sockets are disabled during every run (--disable-socket --allow-unix-socket) as a
standing guarantee that nothing quietly depends on real network access, consistent
with how the candidate repos were validated in Phase 1.
"""

import re
import subprocess
import time
from dataclasses import dataclass, field

# nodeid uses `.+` (not `\S+`): pytest parametrize IDs can contain literal spaces
# (e.g. humanize's naturalsize[test_args0-300 Bytes]) - `\S+` stops at the first
# such space and silently fails to match the rest of the line. Greedy `.+` backtracks
# to the rightmost PASSED/FAILED/ERROR on the line, which is always the actual status.
_LINE_RE = re.compile(r"^(?P<nodeid>.+)\s+(?P<status>PASSED|FAILED|ERROR)\b")


@dataclass
class TestResult:
    passed: set[str] = field(default_factory=set)
    failed: set[str] = field(default_factory=set)
    errored: set[str] = field(default_factory=set)
    duration_s: float = 0.0
    raw_output: str = ""
    returncode: int = 0


def run_tests(repo_path, python_bin: str, extra_args: list[str] | None = None, timeout=120) -> TestResult:
    extra_args = extra_args or []
    cmd = [
        python_bin, "-m", "pytest",
        "-v", "--tb=short", "--color=no",
        "--disable-socket", "--allow-unix-socket",
        *extra_args,
    ]
    start = time.monotonic()
    proc = subprocess.run(cmd, cwd=repo_path, capture_output=True, text=True, timeout=timeout)
    duration = time.monotonic() - start

    output = proc.stdout + proc.stderr
    result = TestResult(duration_s=duration, raw_output=output, returncode=proc.returncode)
    for line in output.splitlines():
        m = _LINE_RE.match(line.strip())
        if not m:
            continue
        nodeid, status = m.group("nodeid"), m.group("status")
        if status == "PASSED":
            result.passed.add(nodeid)
        elif status == "FAILED":
            result.failed.add(nodeid)
        else:
            result.errored.add(nodeid)
    return result


def regressions(before: TestResult, after: TestResult) -> set[str]:
    """Tests that passed in `before` and are no longer passing in `after`."""
    return {t for t in before.passed if t not in after.passed}
