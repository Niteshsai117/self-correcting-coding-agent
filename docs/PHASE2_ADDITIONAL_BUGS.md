# Phase 2 — 5 additional bugs (scaling from 3 to 8)

Same method as `docs/PHASE1_BASELINE_BUGS.md`: find a real fix commit, checkout its
parent (buggy state) in a disposable `git worktree`, confirm the full suite passes
cleanly on the unmodified buggy code, then apply *only* the fix commit's test-file
changes and confirm the new test fails with the predicted error. All 5 reproduced on
the first attempt against the actual pinned parent commit.

One methodology note: reproducing an old commit in a worktree requires a **dedicated
venv built from that worktree's own path**, not reuse of the candidate repo's existing
venv - an editable install (`pip install -e .`) resolves imports to wherever it was
installed *from*, and the candidate repo's own working directory stays at `HEAD`
regardless of worktrees created elsewhere. Using the wrong venv silently imports the
already-fixed HEAD code instead of the checked-out buggy commit - a mistake worth
flagging since it's exactly the sort of thing that could produce a false-positive bug
confirmation without correctly diagnosing why.

## 1. tenacity — `wait_exponential` cap check underflows on extreme values

- **Fix commit:** `c650fb4` (was current `HEAD` of the candidate clone at find-time)
- **Bug-state commit:** `c650fb4^` (`40fad18`)
- **File:** `tenacity/wait.py`
- **Bug:** the cap check computes `self.max / self.multiplier` before taking its log.
  With `multiplier=1e300, max=1e-100`, this division underflows to `0.0` in float64
  (the true ratio, `1e-400`, is far below the smallest representable positive float),
  and `math.log(0.0, base)` raises `ValueError` instead of the wait time being capped.
- **Fix:** compute `log(max, base) - log(multiplier, base)` instead of dividing first.
- **Target test:** `test_exponential_caps_when_max_multiplier_ratio_underflows`
- **Confirmed failure:** `ValueError: expected a positive input, got 0.0`
- Baseline suite at bug-state commit: 170 passed, 1 skipped.
- Difficulty: moderate - requires floating-point domain reasoning (the fix isn't a
  typo, it's recognizing *why* the division underflows and restructuring the formula
  algebraically to avoid the intermediate value ever being computed).

## 2. tenacity — `find_ordinal` mishandles 11/12/13 for numbers over 100

- **Fix commit:** `0bdf1d9` (55 commits behind `HEAD` at find-time)
- **Bug-state commit:** `0bdf1d9^` (`d4e868d`)
- **File:** `tenacity/_utils.py`
- **Bug:** `find_ordinal` recurses on `pos_num % 10` for any number outside 0-20,
  losing the 11/12/13 "teen" exception for numbers like 111, 112, 113 (which recurse
  to 1, 2, 3 and get "st"/"nd"/"rd" instead of "th").
- **Fix:** check `11 <= (pos_num % 100) <= 13` before the recursive fallback.
- **Target test:** `test_find_ordinal`
- **Confirmed failure:** `AssertionError: assert 'st' == 'th'` for `find_ordinal(111)`
- Baseline suite at bug-state commit: 125 passed, 1 skipped.
- Difficulty: moderate - the bug only manifests for inputs the recursive structure
  doesn't obviously suggest testing (needs reasoning about what the recursion does for
  numbers > 100, not just the base cases visible near the bug).

## 3. humanize — `naturalsize()` doesn't carry over when rounding reaches the base

- **Fix commit:** `823ad60` (8 commits behind `HEAD` at find-time)
- **Bug-state commit:** `823ad60^` (`7574e0c`)
- **File:** `src/humanize/filesize.py`
- **Bug:** the unit suffix (`exp`) is chosen from the *unrounded* byte count, but the
  displayed mantissa is rounded separately afterward. When rounding pushes the
  mantissa up to the base (e.g. `999999` bytes = `999.999 kB`, which `"%.1f"` rounds to
  `1000.0`), the result renders as `"1000.0 kB"` instead of carrying over to `"1.0 MB"`.
- **Fix:** after formatting, check if the rounded mantissa reached the base and if so,
  increment `exp` by one and re-render.
- **Target test:** `test_naturalsize[test_args70-1.0 MB]` (`naturalsize(999999)`)
- **Confirmed failure:** `AssertionError: assert '1000.0 kB' == '1.0 MB'`
- Baseline suite at bug-state commit: 693 passed, 84 skipped (correctness-only, per the
  `--benchmark-skip -p no:codspeed` convention established for this repo in Phase 1).
- Difficulty: moderate - requires connecting two separate statements (unit selection,
  then rounding) rather than reading either one in isolation. The commit immediately
  before this one in history fixes the *same class* of bug for a different function
  (`metric()`), confirming this is a recurring, genuine defect pattern in this codebase,
  not a one-off.

## 4. python-slugify — `add_uppercase_char` returns after the first loop iteration

- **Fix commit:** `a243ccd` (19 commits behind `HEAD` at find-time)
- **Bug-state commit:** `a243ccd^` (`0116509`)
- **File:** `slugify/special.py`
- **Bug:** `return char_list` sits inside the `for` loop body (one indent level too
  deep), so the function returns after processing only the first character in the
  input list - a classic early-return-inside-loop bug.
- **Fix:** remove the early `return` inside the loop; the existing `return char_list`
  after the loop already does the right thing once the loop is allowed to finish.
- **Target test:** `test_pre_translation`
- **Confirmed failure:** list mismatch - `PRE_TRANSLATIONS` is missing every entry
  after the first uppercase-char pass (e.g. `('Ϋ́', 'Y')`, `('Ϋ', 'Y')`, etc. absent).
- Baseline suite at bug-state commit: 81 passed.
- Difficulty: simple - single-line removal, no cross-statement reasoning required,
  though noticing "the return is at the wrong indentation level" still requires
  reading the loop structure, not just the line itself.

## 5. tinydb — `LRUCache.set()` never updates the value for an existing key

- **Fix commit:** `781fb6c` (18 commits behind `HEAD` at find-time)
- **Bug-state commit:** `781fb6c^` (`87e7ed3`)
- **File:** `tinydb/utils.py`
- **Bug:** in the "key already exists" branch of `set()`, the code moves the key to
  the end of the LRU order but never assigns the new value - `self.cache[key] = value`
  only happens in the `else` (new-key) branch.
- **Fix:** add the value assignment to the existing-key branch too.
- **Target test:** `test_lru_cache_set_update`
- **Confirmed failure:** `assert 1 == 2` (the second `cache["a"] = 2` silently didn't
  take effect)
- Baseline suite at bug-state commit: 202 passed, 1 skipped.
- Difficulty: simple - single missing line, no cross-statement reasoning required.
- Note: this is a different bug than `tinydb-lru-falsy` (Phase 1's bug 3), but in the
  same function's history - chosen over an older (2018, 335 commits behind `HEAD`)
  tinydb candidate specifically to avoid the kind of environment/dependency archaeology
  that disqualified `dateutil` during repo validation. Flagged here rather than hidden,
  since it's a real tradeoff (diversity vs. reliability), not an oversight.

## Difficulty mix across all 8 bugs (3 original + 5 new)

| Difficulty | Bugs |
|---|---|
| Simple (single line/statement, no cross-statement reasoning) | funcy-throttle, tinydb-lru-falsy, tinydb-lru-missing-update, slugify-uppercase-early-return |
| Moderate/hard (requires connecting non-adjacent statements or domain reasoning) | slugify-stopword-separator, tenacity-wait-underflow, tenacity-ordinal-suffix, humanize-naturalsize-rollover |

4 simple, 4 moderate-to-hard - a genuine mix, not an artificially easy set.
