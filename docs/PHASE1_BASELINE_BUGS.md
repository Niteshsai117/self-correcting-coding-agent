# Phase 1 — baseline bugs (empirically confirmed)

Method for each: find a bug-fix commit in real git history via `git log | grep -iE
"fix|bug"`, inspect the diff for isolation (single source file, small change, has an
accompanying test), then **empirically confirm** the bug reproduces rather than trust
the commit message — checkout the fix commit's parent in a disposable `git worktree`,
confirm the full suite passes cleanly on the unmodified buggy code (sanity: the bug
isn't something already caught elsewhere), then apply *only* the fix commit's test-file
changes on top of the still-buggy source and confirm the new test fails with the
predicted error. This is the same "target failing test" the Phase 1 agent will be given.

All three reproduced on the first attempt, on the actual pinned parent commit, with no
synthetic/hand-authored bug injection.

## 1. funcy — `throttle()` crashes on `timedelta` argument

- **Fix commit:** [`6c11198`](https://github.com/Suor/funcy/commit/6c111987f25eb8371e33b71f8b76e2975c30617d) — "Fix `@throttle()` for timedelta arg"
- **Bug-state commit (pre-fix):** `6c11198^` (`e509059`)
- **File:** `funcy/flow.py`, function `throttle()`
- **Bug:** `period = timedelta.total_seconds()` calls the unbound method on the
  `timedelta` *class* instead of the `period` *instance*.
- **Target failing test:** `tests/test_flow.py::test_throttle[timedelta]` (parametrized;
  the `[int]` case passes both before and after — the bug only manifests for the
  `timedelta` branch)
- **Confirmed failure mode:**
  ```
  TypeError: unbound method timedelta.total_seconds() needs an argument
  ```
- **Correct fix:** `period = period.total_seconds()`
- Baseline suite at bug-state commit: 200 passed, 2 skipped (clean before the target
  test is introduced).

## 2. python-slugify — stopword removal ignores custom `separator`

- **Fix commit:** [`a1543fe`](https://github.com/un33k/python-slugify/commit/a1543fe0ae019606bec660d6cf2e70a435ff29e4) — "fixed stopword replacement bug (different separators)"
- **Bug-state commit (pre-fix):** `a1543fe^` (`4091b44`)
- **File:** `slugify/slugify.py`, stopword-removal block inside `slugify()`
- **Bug (correction - direction was stated backwards in an earlier draft of this doc):**
  `slugify()`'s pipeline replaces all unwanted characters with `'-'` early on, and only
  substitutes the caller's requested `separator` in for `'-'` at the very end of the
  function. The stopword-removal block runs *before* that final substitution, so at
  that point the string is still internally `'-'`-delimited regardless of what
  `separator` the caller asked for. The buggy code splits/rejoins using `separator`
  (`text.split(separator)` / `separator.join(words)`) at this stage - which is a no-op
  splitter when `separator` isn't `'-'`, since the string doesn't contain the caller's
  separator character yet. The fix hardcodes `'-'` for this split/join (matching the
  string's actual state at that point in the pipeline); the caller's real separator
  still gets substituted in correctly by the existing final-step replacement. Net
  effect either way: stopwords silently aren't removed whenever a non-default separator
  is requested - the observable symptom described below is accurate, only the earlier
  mechanism description had the fix/bug direction reversed.
- **Target failing test:** `test.py::TestSlugification::test_stopwords_with_different_separator`
- **Confirmed failure mode:**
  ```
  AssertionError: 'the quick brown fox jumps over the lazy dog' !=
                  'quick brown fox jumps over lazy dog'
  ```
  (stopwords were never removed at all, because splitting on `'-'` against
  space-separated text is a no-op)
- **Correct fix:** use `separator` instead of the literal `'-'` in both the `split` and
  `join` calls.
- **Setup note:** this bug-state commit is from 2015; the historical `test.py` needs
  the `unidecode` package installed (a real, then-implicit dependency) to even collect
  — otherwise identical to a modern run. Baseline suite at bug-state commit: 22 passed.

## 3. tinydb — `LRUCache.set()` breaks on falsy values

- **Fix commit:** [`dcf0a01`](https://github.com/msiemens/tinydb/commit/dcf0a0137b62d5a2d7bfea842d60cc529ebfba2e) — "fix: correctly handle falsy values in LRUCache"
- **Bug-state commit (pre-fix):** `dcf0a01^` (`10644a0`)
- **File:** `tinydb/utils.py`, `LRUCache.set()`
- **Bug:** `if self.cache.get(key):` treats a falsy cached value (e.g. `0`, `""`,
  `False`) as if the key were absent, so updating an existing key whose value is falsy
  skips the "move to end" LRU-ordering step and corrupts eviction order.
- **Target failing test:** `tests/test_utils.py::test_lru_cache_falsy_values_bug`
- **Confirmed failure mode:** assertion on LRU order fails immediately —
  `cache.lru` stays `['a', 'b', 'c']` instead of moving `'a'` to the end after
  `cache.set('a', 3)`, because `0` is falsy and the update branch is skipped.
- **Correct fix:** `if key in self.cache:` (membership check instead of truthiness).
- Baseline suite at bug-state commit: 204 passed.

## Why these three

All three: single source file touched, a handful of changed lines, a genuine logic
error (not a version/environment/typo issue), and a fix-commit test that pins the bug
down precisely — exactly the "isolated, single-file bug" scope Phase 0 defined as in
scope. Good first targets to prove the read → propose → apply → test → decide pipeline
works end-to-end before adding the retry loop in Phase 2.
