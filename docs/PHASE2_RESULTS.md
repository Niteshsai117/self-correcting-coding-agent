# Phase 2 — self-correcting agent results

**Superseded numbers below - see `docs/PHASE2_MATCHING_UPGRADE.md` for current
results.** This doc captures the original nudge-based design (retry-and-hope for
whitespace mismatches) and is kept as-is for the historical record of why that approach
was replaced with structural whitespace-normalized matching. `logs/phase2/*.log` has
been overwritten with the upgraded transcripts, so the log excerpts quoted below no
longer match the files on disk verbatim - the quotes here are preserved from the
original run.

Pipeline: `scripts/run_agent.py <bug-id>`. Same model/settings as Phase 1
(`qwen2.5-coder:7b`, temperature=0, seed=42, num_ctx=8192). Retry cap N=4. Full raw
transcripts for all three bugs are saved under `logs/phase2/` and are the source of
every excerpt below - nothing here is a paraphrase of something that wasn't captured.

## Headline results

| Bug | Iterations used | Final outcome | Notes |
|---|---|---|---|
| funcy-throttle-timedelta | 2 / 4 | **SUCCESS** | iter 1: malformed_edit (nudge failed too); iter 2: retry succeeded |
| slugify-stopword-separator | 3 / 4 | **UNRESOLVED (no_progress)** | iter 1, 2: malformed_edit; iter 3 repeated iter 2's proposal verbatim -> loop-detection stop |
| tinydb-lru-falsy | 1 / 4 | **SUCCESS** | same as Phase 1, first attempt |

**Resolve rate: 2/3**, up from Phase 1's 1/3. Average iterations for resolved bugs: 1.5.

## A real bug I found and fixed in the harness itself, before trusting any of this

The first funcy run under the new loop produced a result that didn't add up: iteration
2 applied a diff that was byte-for-byte identical to the real historical fix, but the
harness reported the target test still failing and a *regression* on
`test_throttle[int]` - a test the fix couldn't plausibly have broken.

Root cause: `revert_to_baseline()` runs `git checkout -- .`, which reverts *all*
uncommitted changes in tracked files - including the target-test patch applied via
`git apply` during setup, which had never been committed. After the first
`revert_to_baseline()` call (triggered by iteration 1's exhausted nudge), the
parametrized `test_throttle` test was silently wiped back to its pre-patch, unparametrized
form. Every iteration after that was unknowingly running against the wrong test file -
the target test literally didn't exist under its expected node ID anymore, so it could
never show as "passing," and the plain (unparametrized) `test_throttle` didn't match the
baseline's `test_throttle[int]` node ID either, so it looked like a phantom regression.

I verified this by manually reproducing the exact same fix directly in the affected
workspace (accounting for editable-install path resolution, which invalidated my first
reproduction attempt - see `git worktree` note in the session) and confirming both
`test_throttle[int]` and `test_throttle[timedelta]` pass cleanly when the test file
patch is intact.

**Fix:** `src/bug_setup.py` now commits the target-test patch immediately after applying
it, so it becomes part of the repo's `HEAD` (the true "baseline" `revert_to_baseline()`
should return to), rather than an uncommitted working-tree change that a blanket
`git checkout -- .` would erase. All three bugs below were run (and funcy re-run) after
this fix.

This is exactly the kind of thing "every metric must come from something actually
measured" is meant to catch - the first-pass numbers were wrong because of a harness
bug, not a model or design failure, and I'm not reporting a fixed-after-the-fact clean
run as if it were the first attempt.

## funcy-throttle-timedelta — iteration-by-iteration

**Iteration 1** - model proposes the logically-correct fix immediately:
```
<<<FILE: funcy/flow.py>>>
<<<SEARCH>>>
if isinstance(period, timedelta):
    period = timedelta.total_seconds()
<<<REPLACE>>>
if isinstance(period, timedelta):
    period = period.total_seconds()
<<<END>>>
```
Apply fails: `not_found`. Source has 8-space indentation for `period = ...`
(nested inside the `if`); the model's block used 4-space. **Reformat nudge fires** -
shown the exact failed block plus the current file content, told explicitly "this is
not a request to reconsider your logic, only fix the SEARCH text." The nudge response:
```
if isinstance(period, timedelta):
    period = timedelta.total_seconds()

<<<REPLACE>>>
if isinstance(period, timedelta):
    period = period.total_seconds()
```
Wrapped in a markdown code fence, otherwise **byte-for-byte identical to the original -
same 4-space indentation error, uncorrected.** Nudge fails. Iteration 1 outcome:
`malformed_edit`, nudge attempted, nudge did not succeed.

**Iteration 2** - retried with feedback: "Even after a reformatting attempt, your
search/replace block(s) still did not match the file exactly... Try a smaller, simpler
edit... check indentation character-by-character." The model's response this time
replaced the *entire* `throttle()` function body (not just the two-line snippet) with
the single-line fix embedded, and this larger block's indentation matched the source
exactly. Applied cleanly. Full suite after: 201 passed, 0 failed, 0 errored (baseline
was 200 passed, 1 failed). Target test passing: **True**. Regressions: **none**.

**Result: SUCCESS in 2 iterations.**

### Did the nudge fix funcy "without changing the model's reasoning"?

Partially, and worth being precise about. The model's *fix logic* -
`timedelta.total_seconds()` -> `period.total_seconds()` - was correct from the very
first response and never changed across the nudge or the retry. In that sense, yes:
self-correction here was purely a formatting fix, not a reasoning fix.

But the specific mechanism was **not** the same-iteration nudge succeeding - it
demonstrably failed, reproducing the identical indentation mistake almost verbatim. What
actually worked was the *next full iteration*, where new feedback wording ("try a
smaller, simpler edit... check indentation character-by-character") led the model to
change its edit *scope* (whole-function replacement instead of a 2-line snippet), which
incidentally sidestepped the indentation-matching problem rather than solving it
directly. The one-free-nudge mechanism as designed didn't pay off here on its own; the
broader retry loop did.

## slugify-stopword-separator — iteration-by-iteration

**Iteration 1** - model proposes:
```
<<<SEARCH>>>
if stopwords:
    stopwords_lower = [s.lower() for s in stopwords]
    words = [w for w in text.split(separator) if w not in stopwords_lower]
    text = separator.join(words)
<<<REPLACE>>>
if stopwords and separator == '-':
    stopwords_lower = [s.lower() for s in stopwords]
    words = [w for w in text.split(separator) if w not in stopwords_lower]
    text = separator.join(words)
```
This is not correct even in principle: gating the whole block on `separator == '-'`
means stopword removal is *skipped entirely* whenever a non-default separator is used -
the exact case the target test exercises - so even applied cleanly it wouldn't have
passed. Apply fails on indentation (`not_found`) before that could be observed. Nudge
fires, reproduces the identical block near-verbatim (wrapped in a code fence, as with
funcy). Nudge fails. Outcome: `malformed_edit`.

**Iteration 2** - retried with the same kind of feedback as funcy's iteration 2. New
proposal:
```
<<<REPLACE>>>
if stopwords:
    stopwords_lower = {s.lower(): True for s in stopwords}
    words = [w for w in text.split(separator) if w.lower() not in stopwords_lower]
    text = separator.join(words)
```
Different data structure (dict instead of list) and case-normalizes `w` before lookup,
but still splits/joins using `separator` - which is the actual root cause (see the
corrected mechanism note in `docs/PHASE1_BASELINE_BUGS.md`: at this point in the
pipeline the string is still `'-'`-delimited regardless of the caller's requested
separator, so splitting on anything else is a no-op). This proposal, even if applied,
would not have fixed the bug. Apply fails again on indentation. Nudge fires, again
reproduces the same block near-verbatim. Nudge fails. Outcome: `malformed_edit`.

**Iteration 3** - model's initial proposal is **byte-for-byte identical** to iteration
2's initial proposal (the dict-based non-fix). Loop-detection correctly identifies this
as no forward progress and stops the loop rather than burning a 4th identical attempt.

**Result: UNRESOLVED (no_progress) after 3 iterations.** All three attempts failed to
apply (`malformed_edit`); none ever reached the OBSERVE step, so the loop never actually
got to test whether test-failure feedback could correct the model's reasoning - the
formatting failures masked that question entirely.

### Why this one is a genuinely harder bug for a 7B model

Unlike funcy's fix (a local, one-line logic error) or tinydb's (a single boolean-check
swap), this bug requires tracing how `text` flows through several statements earlier in
`slugify()` - recognizing that the stopword-removal block runs *before* the function's
final separator substitution, so the string is still internally `'-'`-delimited at that
point regardless of what `separator` the caller passed. That's a data-flow inference
across non-adjacent lines, not a local pattern match, and the model's two distinct
attempts both stayed anchored to "use `separator` directly," never arriving at "hardcode
`'-'` here because that's what the string actually contains right now." This is a
legitimate limitation to report, not an artifact of the harness.

## Regression-check confirmation

funcy and tinydb both went from baseline (`N` passed, target test in the failing set) to
post-fix (`N+1` passed, target test passing, zero regressions) - the before/after
full-suite diffing works as designed on both a nudge-assisted resolution and a
first-try resolution.

## Reproduce

```
python3 scripts/run_agent.py funcy-throttle-timedelta
python3 scripts/run_agent.py slugify-stopword-separator
python3 scripts/run_agent.py tinydb-lru-falsy
```

Full transcripts: `logs/phase2/funcy-throttle-timedelta.log`,
`logs/phase2/slugify-stopword-separator.log`, `logs/phase2/tinydb-lru-falsy.log`.
