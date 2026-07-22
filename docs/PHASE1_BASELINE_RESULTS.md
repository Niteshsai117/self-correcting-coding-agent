# Phase 1 — baseline agent results (single-shot, no retry loop)

Pipeline: `scripts/run_baseline.py <bug-id>`. Model: `qwen2.5-coder:7b`, temperature=0,
seed=42, num_ctx=8192 (per Phase 0). Full raw model output and test results for all
three runs are reproducible by rerunning the command below — nothing here is
summarized-then-discarded, the actual transcripts were reviewed directly.

## Results

| Bug | Baseline (before) | Model's fix logically correct? | Edit applied? | After-fix suite | Verdict |
|---|---|---|---|---|---|
| funcy-throttle-timedelta | 200 passed, 1 failed | Yes (`timedelta` → `period`) | **No** — `not_found` | n/a | **FAIL (malformed_edit)** |
| slugify-stopword-separator | 22 passed, 1 failed | **No** — proposed `if stopwords and separator == '-':`, which would make stopword removal skip entirely for non-default separators (backwards) | **No** — `not_found` | n/a | **FAIL (malformed_edit)** |
| tinydb-lru-falsy | 203 passed, 1 failed | Yes (`if self.cache.get(key):` → `if key in self.cache:`) | **Yes** | 204 passed, 0 failed | **SUCCESS** |

**Single-shot resolve rate: 1/3.**

## What actually went wrong on the two failures

Both malformed-edit failures have the identical root cause: the model's `SEARCH` block
used the wrong indentation level for a multi-line snippet nested inside an `if` block.

- **funcy**: source has `period = timedelta.total_seconds()` at 8-space indent (nested
  inside `if isinstance(period, timedelta):` at 4-space). The model's `SEARCH` block
  used 4-space indent for that line — one level shallower than the real source.
- **slugify**: same pattern — the 4-line block inside `if stopwords:` is at 8-space
  indent in the source; the model's `SEARCH` reproduced it at 4-space.

**tinydb succeeded where the other two failed for a plausible structural reason, not
luck**: its `SEARCH` block was a single line (`if self.cache.get(key):`), so there was
no multi-line indentation-consistency requirement to get wrong. Both failures involved
multi-line `SEARCH` blocks spanning an outer statement plus its nested body.

This is exactly the failure mode Phase 0's architecture doc anticipated when it defined
`malformed_edit` as a distinct taxonomy category from `logic_incorrect` — the funcy fix
was reasoned correctly and still failed to apply. It's also the direct, concrete
motivation for Phase 2's planned "one free reformat nudge": a nudge showing the model
its exact mismatch against the real file content would very plausibly have fixed both
of these on a second attempt, without touching the model's actual bug-fixing reasoning.

Separately, the slugify case shows the baseline agent isn't just failing on formatting —
its proposed fix was substantively wrong (would have made the bug worse in the
non-default-separator case), a `logic_incorrect`-category problem that a reformat nudge
would not fix. Worth keeping both failures distinguishable in Phase 2's reporting rather
than treating "fails to apply" as a single bucket.

## Confirms design decisions from Phase 0

- The search/replace format choice (over unified diffs) already had a stated risk —
  local models miscounting whitespace/context — and this run reproduces exactly that
  risk empirically, on two of three bugs, rather than the diff-hunk-math failure mode
  it was chosen to avoid. It doesn't eliminate formatting sensitivity, it just moves it
  from line-number math to indentation matching.
- The `malformed_edit` vs `logic_incorrect` taxonomy split (added when refining Phase 0)
  is already earning its keep after three data points: it correctly separates "would
  have worked if applied" (funcy) from "wrong fix" (slugify) from "worked" (tinydb),
  instead of collapsing all of this into one failure bucket.
- tinydb's regression check (203 baseline-passing tests, all 203 still pass post-fix,
  plus the target test now passing = 204) is the first concrete, measured confirmation
  that the before/after full-suite comparison works as designed.

## Reproduce

```
ollama pull qwen2.5-coder:7b   # if not already present
python3 scripts/run_baseline.py funcy-throttle-timedelta
python3 scripts/run_baseline.py slugify-stopword-separator
python3 scripts/run_baseline.py tinydb-lru-falsy
```
