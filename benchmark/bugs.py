"""Phase 1 baseline bugs. See docs/PHASE1_BASELINE_BUGS.md for how each was found and
empirically confirmed. Bug-report text below is derived from each fix commit's own
message/description, not a literal copy of a GitHub issue.
"""

from dataclasses import dataclass, field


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
        source_clone_path="/Users/user/Projects/scab-workspace/candidates/funcy",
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
        source_clone_path="/Users/user/Projects/scab-workspace/candidates/python-slugify",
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
        source_clone_path="/Users/user/Projects/scab-workspace/candidates/tinydb",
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
}
