"""Phase 1 baseline bugs. See docs/PHASE1_BASELINE_BUGS.md for how each was found and
empirically confirmed. Bug-report text below is derived from each fix commit's own
message/description, not a literal copy of a GitHub issue.
"""

from dataclasses import dataclass, field
from pathlib import Path

# Resolved at import time relative to the current user's home dir, not hardcoded, so
# this file doesn't embed a specific machine's username. Override with the
# SCAB_CANDIDATES_ROOT env var if your candidate clones live somewhere else.
import os

CANDIDATES_ROOT = Path(
    os.environ.get("SCAB_CANDIDATES_ROOT", str(Path.home() / "Projects" / "scab-workspace" / "candidates"))
)


@dataclass
class Bug:
    id: str
    source_clone_path: str   # local path to the already-cloned candidate repo, used as clone source
    bug_commit: str          # pre-fix commit: the buggy state to check out
    fix_commit: str          # commit whose test-file diff introduces the target failing test
    test_file_path: str      # test file to patch onto the buggy checkout (from fix_commit)
    target_test_nodeid: str  # expected pytest nodeid of the target failing test
    file_path: str           # file relative to repo root that contains the bug
    bug_report: str
    install_cmds: list[list[str]] = field(default_factory=list)  # extra pip installs beyond editable install
    full_suite_args: list[str] = field(default_factory=list)  # extra args/paths for full-suite pytest runs


BUGS = {
    "funcy-throttle-timedelta": Bug(
        id="funcy-throttle-timedelta",
        source_clone_path=str(CANDIDATES_ROOT / "funcy"),
        bug_commit="e509059",  # 6c11198^
        fix_commit="6c11198",
        test_file_path="tests/test_flow.py",
        target_test_nodeid="tests/test_flow.py::test_throttle[timedelta]",
        file_path="funcy/flow.py",
        bug_report=(
            "The @throttle() decorator crashes when given a datetime.timedelta as the "
            "period argument, instead of using it to compute the throttle period in "
            "seconds. Calling code that passes a timedelta (as opposed to a plain "
            "number of seconds) fails immediately when the decorated function is "
            "defined, before it's ever called."
        ),
        # test_requirements.txt at this historical commit pins whatever==0.6, which
        # predates Python 3.11+ support (its CodeType() call is missing required args
        # on 3.11+) and breaks collection of 5 unrelated test files. Overriding to 0.7
        # (confirmed Python 3.14-compatible) after install - unrelated to the target
        # bug, purely an environment-compatibility fix for running an old commit on a
        # modern Python.
        install_cmds=[["-r", "test_requirements.txt"], ["whatever==0.7"]],
    ),
    "slugify-stopword-separator": Bug(
        id="slugify-stopword-separator",
        source_clone_path=str(CANDIDATES_ROOT / "python-slugify"),
        bug_commit="4091b44",  # a1543fe^
        fix_commit="a1543fe",
        test_file_path="test.py",
        target_test_nodeid="test.py::TestSlugification::test_stopwords_with_different_separator",
        file_path="slugify/slugify.py",
        bug_report=(
            "slugify()'s stopwords removal silently does nothing when a custom "
            "separator is passed. For example, slugify(text, stopwords=['the'], "
            "separator=' ') should remove occurrences of 'the' as a standalone word, "
            "but instead returns the text with stopwords still present, as if the "
            "stopwords argument were ignored."
        ),
        install_cmds=[["unidecode"]],
        # pytest's default discovery globs are test_*.py / *_test.py; this repo's
        # historical single test file is named plain "test.py" and won't be
        # auto-discovered, so it must be targeted explicitly.
        full_suite_args=["test.py"],
    ),
    "tinydb-lru-falsy": Bug(
        id="tinydb-lru-falsy",
        source_clone_path=str(CANDIDATES_ROOT / "tinydb"),
        bug_commit="10644a0",  # dcf0a01^
        fix_commit="dcf0a01",
        test_file_path="tests/test_utils.py",
        target_test_nodeid="tests/test_utils.py::test_lru_cache_falsy_values_bug",
        file_path="tinydb/utils.py",
        bug_report=(
            "LRUCache.set() incorrectly treats falsy cached values (0, '', False) as "
            "if the key doesn't exist yet, because it checks `if self.cache.get(key):` "
            "instead of checking key membership. This means updating an existing key "
            "whose current value is falsy skips moving that key to the end of the LRU "
            "order, corrupting eviction order: a key that was actually just accessed "
            "can get evicted as if it were the least-recently-used entry."
        ),
        install_cmds=[["pytest-cov"]],
    ),
    "tenacity-wait-underflow": Bug(
        id="tenacity-wait-underflow",
        source_clone_path=str(CANDIDATES_ROOT / "tenacity"),
        bug_commit="40fad18",  # c650fb4^
        fix_commit="c650fb4",
        test_file_path="tests/test_tenacity.py",
        target_test_nodeid=(
            "tests/test_tenacity.py::TestWaitConditions::"
            "test_exponential_caps_when_max_multiplier_ratio_underflows"
        ),
        file_path="tenacity/wait.py",
        bug_report=(
            "wait_exponential's cap check computes `self.max / self.multiplier` before "
            "taking its log to decide whether the wait time has exceeded `max`. With "
            "extreme values (e.g. a very large multiplier and a very small max), this "
            "division underflows to 0.0 in floating point, and the log of 0 raises "
            "ValueError instead of the wait time being correctly capped at `max`."
        ),
        install_cmds=[["tornado>=6.0", "typeguard"]],
    ),
    "tenacity-ordinal-suffix": Bug(
        id="tenacity-ordinal-suffix",
        source_clone_path=str(CANDIDATES_ROOT / "tenacity"),
        bug_commit="d4e868d",  # 0bdf1d9^
        fix_commit="0bdf1d9",
        test_file_path="tests/test_utils.py",
        target_test_nodeid="tests/test_utils.py::test_find_ordinal",
        file_path="tenacity/_utils.py",
        bug_report=(
            "find_ordinal(pos_num), used to format retry-attempt numbers like '1st', "
            "'2nd', '3rd', '4th', incorrectly assigns 'st'/'nd'/'rd' suffixes to "
            "numbers greater than 20 that end in 11, 12, or 13 (e.g. 111 becomes "
            "'111st' instead of '111th'). English ordinal rules always use 'th' for "
            "any number whose last two digits are 11, 12, or 13, regardless of the "
            "final digit."
        ),
        install_cmds=[["tornado>=6.0", "typeguard"]],
    ),
    "humanize-naturalsize-rollover": Bug(
        id="humanize-naturalsize-rollover",
        source_clone_path=str(CANDIDATES_ROOT / "humanize"),
        bug_commit="7574e0c",  # 823ad60^
        fix_commit="823ad60",
        test_file_path="tests/test_filesize.py",
        target_test_nodeid="tests/test_filesize.py::test_naturalsize[test_args70-1.0 MB]",
        file_path="src/humanize/filesize.py",
        bug_report=(
            "naturalsize() picks which unit suffix to use (kB, MB, GB, ...) based on "
            "the unrounded byte count, then formats the mantissa separately with "
            "rounding applied afterward. When the rounded mantissa reaches the base "
            "(e.g. 999999 bytes is 999.999 kB, which rounds to 1000.0), the result is "
            "rendered as '1000.0 kB' instead of correctly carrying over to the next "
            "unit as '1.0 MB'."
        ),
        install_cmds=[["freezegun", "pytest-benchmark", "pytest-codspeed", "pytest-cov"]],
        full_suite_args=["-p", "no:codspeed", "--benchmark-skip"],
    ),
    "slugify-uppercase-early-return": Bug(
        id="slugify-uppercase-early-return",
        source_clone_path=str(CANDIDATES_ROOT / "python-slugify"),
        bug_commit="0116509",  # a243ccd^
        fix_commit="a243ccd",
        test_file_path="test.py",
        target_test_nodeid="test.py::TestSlugify::test_pre_translation",
        file_path="slugify/special.py",
        bug_report=(
            "add_uppercase_char(char_list), used to build the PRE_TRANSLATIONS table, "
            "returns from inside its for-loop after processing only the first "
            "character in the list, instead of after the loop completes. This means "
            "only the first character's uppercase variant ever gets added, silently "
            "dropping uppercase handling for every other character the function is "
            "supposed to process."
        ),
        install_cmds=[["unidecode"]],
        full_suite_args=["test.py"],
    ),
    "tinydb-lru-missing-update": Bug(
        id="tinydb-lru-missing-update",
        source_clone_path=str(CANDIDATES_ROOT / "tinydb"),
        bug_commit="87e7ed3",  # 781fb6c^
        fix_commit="781fb6c",
        test_file_path="tests/test_utils.py",
        target_test_nodeid="tests/test_utils.py::test_lru_cache_set_update",
        file_path="tinydb/utils.py",
        bug_report=(
            "LRUCache.set(key, value) does not update the stored value when the key "
            "already exists: the branch taken for existing keys only moves the key to "
            "the end of the LRU order, but never assigns the new value, so setting an "
            "existing key to a new value silently keeps the old value instead."
        ),
        install_cmds=[["pytest-cov"]],
    ),
}
