# Design upgrade: structural whitespace-normalized matching (replaces the reformat nudge)

## What changed and why

The original Phase 2 design (see `docs/PHASE0_ARCHITECTURE.md` and the first pass of
`docs/PHASE2_RESULTS.md`) handled SEARCH/REPLACE indentation mismatches with a "free
reformat nudge": show the model its failed block plus the real file content, ask it to
correct only the formatting, and hope it gets the whitespace right on a second try.

The first real run exposed why that's a weak design: on **both** funcy and slugify, the
nudge reproduced the model's identical indentation mistake almost verbatim (once even
re-wrapped in a markdown code fence, otherwise untouched). The nudge mechanism assumed
the model could accurately compare its own whitespace against a wall of file text and
self-correct - but getting exact leading-whitespace right by eyeballing a diff is
precisely the kind of fiddly, non-semantic task small local models are structurally bad
at. Retrying and hoping is not a fix; it's optimism.

**The upgrade moves whitespace handling out of the model's hands entirely and into
the harness**, which can do it deterministically:

1. `apply_edit()` (`src/workspace.py`) now matches SEARCH against the file with
   **per-line whitespace normalized** - each line, on both sides, is compared via
   `.strip()`, so a SEARCH block with the wrong indentation still matches as long as
   the actual code content is right.
2. Once a match is found, the REPLACE block is **auto-reindented**: its own base
   indentation (the minimum indent across its non-blank lines, matching the SEARCH
   block's base) is computed, then every line is re-emitted at
   `file's_actual_indent_at_match + (line's_own_indent - block's_base_indent)` -
   preserving the relative nesting the model wrote, but anchored to where the code
   actually lives in the file.
3. A match failure **after** whitespace normalization now means the code content
   itself doesn't exist in the file as described - a genuine reasoning/content problem,
   not a formatting one. That case is no longer a free nudge; it's fed back to the model
   as a normal retry and **counts against the N=4 budget** like `logic_incorrect` or
   `regression` do.

This eliminates the `malformed_edit` failure category for anything that's purely a
whitespace mismatch - which was the only thing it was ever catching in practice across
all runs so far. What's left of "malformed" now genuinely means "the SEARCH text
doesn't correspond to real code in the file," which is a much more honest signal.

## Re-run results after the upgrade

| Bug | Before (nudge-based) | After (structural matching) |
|---|---|---|
| funcy-throttle-timedelta | SUCCESS in 2 iterations (nudge failed; 2nd full retry succeeded) | **SUCCESS in 1 iteration** |
| slugify-stopword-separator | UNRESOLVED (no_progress) in 3 iterations, all 3 malformed_edit | UNRESOLVED (no_progress) in 3 iterations, but now **2x logic_incorrect + no_progress** - every attempt applied cleanly this time |
| tinydb-lru-falsy | SUCCESS in 1 iteration | SUCCESS in 1 iteration (unaffected, re-confirmed) |

**Resolve rate: still 2/3, but funcy now resolves in a single iteration with zero
retries needed - the nudge mechanism is no longer required at all for the whitespace
class of failure it existed to solve.**

### funcy: proof the fix works as intended

Iteration 1's SEARCH block (identical to every previous run - deterministic given
temp=0/seed=42 and the same initial prompt):
```
<<<SEARCH>>>
if isinstance(period, timedelta):
    period = timedelta.total_seconds()
<<<REPLACE>>>
if isinstance(period, timedelta):
    period = period.total_seconds()
```
This block uses 4-space indentation for the nested line; the file has 8-space. Under
the old exact-match logic this failed outright. Under the new matcher: whitespace-
normalized comparison finds the match at the correct location, computes
`file_base_indent=4` vs. `old_base_indent=0`, and re-emits REPLACE with the nested line
correctly reindented to 8 spaces. Applied diff:
```diff
 def throttle(period):
     """Allows only one run in a period, the rest is skipped"""
     if isinstance(period, timedelta):
-        period = timedelta.total_seconds()
+        period = period.total_seconds()
```
Byte-for-byte identical to the real historical fix commit. Full suite after: target
test passing, zero regressions. **No retry, no nudge, no wasted iteration.**

### slugify: confirms this was never going to be a formatting fix

As anticipated going in, this change alone does not resolve slugify. What it *does* do
is remove the noise: previously all 3 iterations failed to even apply, so the loop never
got real evidence about the model's reasoning. Now both attempts apply cleanly and get
tested for real:
- Iteration 1: `if stopwords and separator == '-':` - gates stopword removal off
  entirely for any non-default separator (the exact case being tested). Applied
  cleanly, target still fails, zero regressions (it's a no-op for the failing case, not
  a break).
- Iteration 2, given feedback about the still-failing target test: adds an
  `elif stopwords:` branch with a manual loop instead of a list comprehension - but
  still splits/joins on `separator` rather than `'-'`, the actual root cause (see the
  corrected mechanism note in `docs/PHASE1_BASELINE_BUGS.md`: at this point in the
  pipeline the string is still `'-'`-delimited regardless of what separator the caller
  requested). Still fails.
- Iteration 3: proposes the byte-for-byte identical fix as iteration 2. Loop-detection
  correctly stops rather than burning the 4th attempt on a known-repeated dead end.

The model never discovers "hardcode `'-'` here, because that's what the string actually
contains at this point in the pipeline regardless of the caller's separator" - a
data-flow inference across non-adjacent lines in the function. That remains a genuine
reasoning-capability limit of a 7B local model on this bug, exactly as expected before
this change was made. The matching upgrade did its job: it stopped formatting noise from
obscuring that this is a reasoning limitation, not a matching one.

## Reproduce

```
python3 scripts/run_agent.py funcy-throttle-timedelta
python3 scripts/run_agent.py slugify-stopword-separator
python3 scripts/run_agent.py tinydb-lru-falsy
```

Updated transcripts are in `logs/phase2/` (overwriting the pre-upgrade nudge-based
transcripts, since those are superseded - the pre-upgrade analysis and quotes are
preserved in `docs/PHASE2_RESULTS.md` for the historical record of why the nudge
approach was replaced).
