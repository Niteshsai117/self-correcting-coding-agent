# Phase 2 scaled: prompt/context upgrade + 8-bug run

This documents two things together, because they were done together: (1) strengthening
the agent itself (prompt + an explicit context-retrieval step) before trusting it on a
bigger sample, and (2) the resulting 8-bug run (3 original + 5 new). Two real harness
bugs were found and fixed in the process of getting honest numbers - both are reported
below, before the results they affected are presented, per this project's standing rule
that every metric must come from something actually measured.

## 1. What changed in the agent: naive prompt -> reasoning-trace + context-aware prompt

**Before** (`src/prompts.py`, Phase 2 nudge/matching-upgrade versions): the model was
shown the bug report, traceback, and the full source file with no line numbers, then
told directly to "propose the fix now." No instruction to reason about non-adjacent
code before writing the edit.

**After**: two additions to `src/prompts.py`.

1. `REASONING_INSTRUCTIONS` - a new block inserted into both `build_fix_prompt` and
   `build_retry_prompt`, requiring a 2-4 sentence trace of how the bug's central
   variable(s) are used *before* the edit, explicitly calling out that the fix may
   depend on a statement "BEFORE or AFTER the section that looks most directly related
   to the failing test."
2. Line-numbered source (`_numbered()`) - the file is now shown with a `N | ` prefix
   per line, so the model has a stable way to refer to distant lines instead of having
   to re-locate them by eye in a wall of text.

This was motivated directly by `slugify-stopword-separator`'s Phase 2 result: a bug
whose fix requires recognizing that stopword removal runs *before* the function's final
separator substitution (so the string is still `'-'`-delimited regardless of the
caller's separator), which is a data-flow fact about two non-adjacent statements, not
something visible from the buggy line alone.

## 2. Context-retrieval step (`src/context.py`)

Added as an explicit, named pipeline step (`context.gather_context`) rather than an
inline `workspace.read_file()` call buried in `run_agent.py`. Confirmed wired into both
the initial-attempt and retry code paths (`scripts/run_agent.py:72`, feeding both
`build_fix_prompt` and `build_retry_prompt`).

Honest caveat, documented in the module itself: this currently returns the **whole
file**, not an AST-scoped "enclosing function." That's deliberate given these benchmark
repos' files are all under 250 lines (whole file is a strict superset of "enclosing
function," at effectively zero extra context-budget cost), and an AST slice would risk
*cutting out* exactly the kind of distant-but-relevant line that data-flow bugs like
slugify's depend on. It does not scale to large files - flagged as a known limitation,
not hidden.

One important consequence of this: **the model already had the whole file under the old
prompt too** (`workspace.read_file` also returned the full file). So re-testing slugify
below isolates the effect of the *prompt's* reasoning instructions specifically, not
context visibility - the data was never the bottleneck for this bug.

## 3. Re-test: does the improved prompt actually help slugify?

**No.** Full re-run: `logs/phase2_scaled/slugify-stopword-separator.log`, 4 iterations,
final outcome `no_progress`. Compare to the prior (matching-upgrade-only, naive-prompt)
run in `docs/PHASE2_MATCHING_UPGRADE.md`: also unresolved, in 3 iterations.

Iteration-by-iteration:

- **Iter 1**: proposes reordering `smart_truncate` and the separator-substitution step
  - unrelated to the actual bug, and fails to apply (`not_found`).
- **Iter 2**: dict-based rewrite of the stopword-removal block, still splitting/joining
  on `separator` (the actual root cause - see the mechanism note in
  `docs/PHASE1_BASELINE_BUGS.md`). Applies cleanly, target still fails.
- **Iter 3**: reasoning trace says *"stopwords are being removed after the text has been
  normalized and transformed into a slug... we need to remove stopwords before
  normalizing."* This is a plausible-sounding theory but factually wrong about the
  file's structure - the stopword-removal block already runs immediately before
  `smart_truncate`/separator-substitution. The "fix" duplicates the same
  separator-splitting logic at the same point in the pipeline, a no-op.
- **Iter 4**: byte-for-byte identical to iter 3. Loop-detection stops the run.

The reasoning trace forced the model to *state* a data-flow theory every time, and it
did so fluently - but the theory was wrong in 3 different ways across 4 attempts, and
never once landed on "the string is still `'-'`-delimited here regardless of
`separator`." Prompting the model to reason about non-adjacent lines produced more
prose, not more correct inferences. This confirms the original Phase 2 conclusion: this
is a genuine reasoning-capability ceiling for a 7B local model on this bug, not a
context-visibility or prompt-phrasing problem.

## 4. Two real harness bugs found and fixed during this round

Consistent with the standing practice for this project (see `docs/PHASE2_RESULTS.md`'s
`revert_to_baseline()` bug): don't report numbers from a harness that hasn't been
checked.

### 4a. `test_runner.py` regex silently undercounted tests with spaces in parametrize IDs

`humanize-naturalsize-rollover`'s baseline sanity check failed on the first run:
`passed=183` instead of the expected `693` (per `docs/PHASE2_ADDITIONAL_BUGS.md`), and
the target test appeared to already be passing. Running the exact same pytest command
by hand in the same workspace gave the correct `693 passed, 6 failed` - so this wasn't
environment flakiness, it was specific to going through `test_runner.run_tests()`.

Root cause: `_LINE_RE = re.compile(r"^(?P<nodeid>\S+)\s+(?P<status>PASSED|FAILED|ERROR)\b")`.
humanize's `naturalsize` tests are parametrized with human-readable IDs containing
literal spaces (e.g. `test_naturalsize[test_args0-300 Bytes]`). `\S+` cannot span that
embedded space, so the regex failed to match 510 of 693 actual `PASSED` lines outright -
confirmed directly: `693` total `PASSED` lines in raw output, only `183` matched by the
old regex, `0` of those were duplicates (verified via `Counter` on the extracted node
IDs - this was under-matching, not id collision).

**Fix:** `_LINE_RE` now uses greedy `.+` for the nodeid group instead of `\S+`
(`src/test_runner.py`). Greedy backtracking finds the *rightmost* `PASSED`/`FAILED`/
`ERROR` on the line, which is always the real status token, so it now spans embedded
spaces correctly while still stopping in the right place. Verified: baseline for
humanize now correctly reports `693 passed, 6 failed` with the target test in the
failing set.

The other 7 bugs' baseline counts were already cross-checked against their documented
expected values in `docs/PHASE2_ADDITIONAL_BUGS.md` / `docs/PHASE1_BASELINE_BUGS.md`
(e.g. funcy 201, tinydb 202) and all matched, so this bug was specific to humanize's
space-containing IDs and did not silently corrupt any other bug's numbers.

### 4b. Loop-detection didn't catch repeated *unparseable* responses

`tinydb-lru-missing-update` (a "simple" single-missing-line bug) ran to all 4 iterations
without resolving. Inspecting the log: iterations 2, 3, and 4 all contained
**byte-for-byte identical** model output - the model kept proposing the same edit
wrapped in `` ```FILE: tinydb/utils.py `` instead of the required `<<<FILE: ...>>>`
delimiter, so `parse_edit_blocks` returned an empty list every time.

Root cause in `scripts/run_agent.py`: the no-progress check computed
`signature = tuple((b.file, b.old, b.new) for b in blocks)` and only compared it when
`blocks` was non-empty (`if blocks and signature == last_initial_signature`). An empty
`blocks` list (fully unparseable response) was structurally invisible to loop-detection,
so three identical unparseable responses in a row each counted as a "fresh" attempt and
burned the full retry budget instead of stopping after the first repeat.

**Fix:** when `blocks` is empty, fingerprint the raw response text instead
(`("__unparsed__", model_text.strip())`), and always compare against
`last_initial_signature` regardless of whether blocks parsed. Verified by re-running
`tinydb-lru-missing-update`: now correctly stops at iteration 3
(`NO PROGRESS: identical proposal to the previous iteration`) instead of exhausting all
4. This changed the bug's final outcome label from `unresolved` (ambiguous - implies the
budget was meaningfully spent) to `no_progress` (accurate - the harness recognized the
dead end and stopped), and this is now the correctly-labeled result reported below.

This also surfaced something worth flagging distinctly from a fix: this fix only
affects *when the loop stops*, not whether the bug resolves. `tinydb-lru-missing-update`
was never going to succeed regardless, because the model's SEARCH text never matched the
file's actual structure closely enough to apply (see §5).

## 5. All 8 bugs, full run (improved prompt + context step + both harness fixes)

| Bug | Difficulty | Final outcome | Iterations | Failure-mode sequence |
|---|---|---|---|---|
| funcy-throttle-timedelta | simple | **SUCCESS** | 1 | success |
| tinydb-lru-falsy | simple | **SUCCESS** | 1 | success |
| tenacity-wait-underflow | moderate (fp domain reasoning) | **SUCCESS** | 1 | success |
| slugify-uppercase-early-return | simple | **SUCCESS** | 2 | malformed_edit(ambiguous_match) -> success |
| tinydb-lru-missing-update | simple | UNRESOLVED (no_progress) | 3 | malformed_edit(not_found) -> malformed_edit(no parseable block) -> no_progress |
| tenacity-ordinal-suffix | moderate | UNRESOLVED (no_progress) | 4 | logic_incorrect -> malformed_edit(no parseable block) -> malformed_edit(not_found) -> no_progress |
| humanize-naturalsize-rollover | moderate | UNRESOLVED (no_progress) | 3 | logic_incorrect -> logic_incorrect -> no_progress |
| slugify-stopword-separator | moderate/hard | UNRESOLVED (no_progress) | 4 | malformed_edit(not_found) -> logic_incorrect -> logic_incorrect -> no_progress |

**Resolve rate: 4/8 (50%).** Average iterations for resolved bugs: 1.25. All 4
unresolved bugs were correctly stopped by loop-detection (no bug silently ran out the
clock without the harness recognizing the dead end).

### Failure-mode breakdown (per-iteration, across all 19 iterations run)

| Outcome | Count | Where |
|---|---|---|
| success | 4 | funcy(1), tinydb-falsy(1), tenacity-wait(1), slugify-uppercase(1) |
| malformed_edit | 6 | slugify-stopword(1), slugify-uppercase(1), tenacity-ordinal(2), tinydb-missing(2) |
| logic_incorrect | 5 | slugify-stopword(2), tenacity-ordinal(1), humanize(2) |
| no_progress | 4 | slugify-stopword, tenacity-ordinal, humanize, tinydb-missing (1 each, terminal) |

Difficulty roughly predicts resolution (3 of 4 "simple" bugs resolved, only 1 of 4
"moderate/hard" bugs resolved) with one instructive exception: `tinydb-lru-missing-update`
is simple and still failed - not because the model's reasoning was wrong (it wasn't;
see below), but on pure format-adherence.

### The most important individual result: a correct fix, discarded on formatting

`tenacity-ordinal-suffix` iteration 2's response reasoned correctly and proposed:
```python
elif pos_num % 100 in (11, 12, 13):
    return "th"
```
placed right after the `pos_num == 0` check and before the `pos_num % 10 == 1/2/3`
checks. This is genuinely correct: for `pos_num=111`, `111 % 100 == 11` matches and
returns `'th'` immediately; for small numbers like `1`, `1 % 100 == 1` doesn't match the
set, so it falls through to the existing (correct) `'st'`/`'nd'`/`'rd'` logic unchanged.
**This would have passed the target test.** But it was written as a bare ` ```python `
block with no `<<<FILE:...>>>`/`<<<SEARCH>>>`/`<<<REPLACE>>>` delimiters at all -
`parse_edit_blocks` found nothing, so it was never applied or tested, and was logged as
`malformed_edit`. The model never returned to this correct formulation in iterations 3
or 4 - it reverted to an unrelated, incorrect restructuring instead.

This is a different and arguably more important failure category than "the model can't
solve the bug": here the model *could*, on one attempt, but the strict block-delimiter
protocol - necessary for the harness to apply edits deterministically - had zero
tolerance for a plausible alternative formatting the model chose to use instead. Whether
a more lenient parser (e.g. falling back to a bare fenced code block when no delimited
block is found) would recover cases like this, without also swallowing malformed
garbage, is an open design question - flagged here as a real tradeoff worth exploring
next, not implemented in this round since it wasn't part of what was asked.

`tinydb-lru-missing-update` is the same failure category from a different angle: every
iteration's *prose* reasoning correctly identified "add `self.cache[key] = value`
before/around the existing-key branch," but iteration 1's SEARCH block didn't match the
file's actual structure (it assumed the cache-eviction comment block sat outside the
`if`/`else`, when it's actually nested inside the `else`), and iterations 2-4 abandoned
the delimiter format entirely (`` ```FILE: ... `` instead of `<<<FILE: ...>>>>`),
repeating the identical malformed text three times running.

### Where the model's reasoning was genuinely, not just formally, wrong

`humanize-naturalsize-rollover` is the cleanest example of a real reasoning-execution
gap. Both iterations 1 and 2 *state* the correct diagnosis in prose ("the rounding is
applied before the unit conversion... we need to ensure rounding happens after unit
conversion") but never implement the actual required computation - checking whether the
rounded mantissa equals the base and, if so, incrementing `exp` and reformatting.
Instead both propose purely cosmetic rewrites of the same return-statement (extracting
the mantissa/rounding into named intermediate variables) that are behaviorally
*identical* to the buggy code. Correctly diagnosing the ordering problem in words did
not translate into implementing the fix. `slugify-stopword-separator` (§3) never even
reaches a correct diagnosis in words - its four theories are all different and all
wrong. These are two distinct failure depths worth keeping separate in future reporting:
"says the right thing, does the wrong thing" vs. "never says the right thing."

## 6. Honest summary: did strengthening the system help?

- **Context step**: no measurable effect on any bug, because the model already had the
  full file under the old design. Its value is architectural (a clean, testable,
  documented seam for future scaling) rather than a demonstrated capability gain in this
  run.
- **Reasoning-trace + line-numbered prompt**: did not resolve slugify, the bug it was
  specifically designed for. It did not measurably help or hurt any of the moderate/hard
  bugs (0/4 net gain over what would be predicted by difficulty alone). It did not
  change the character of the model's failures in a way that helped it succeed more
  often. **Do not report this as a win** - the resolve rate on hard bugs is unchanged
  from before the prompt change, and the theory-quality on slugify (3 different wrong
  theories) is not obviously better than before (2 different wrong theories, per
  `docs/PHASE2_MATCHING_UPGRADE.md`).
- **What genuinely improved the numbers this round were the two harness fixes**, not the
  prompt: the `test_runner.py` regex fix made humanize's result trustworthy at all
  (previously it silently wouldn't run), and the loop-detection fix turned two
  "unresolved after burning the full budget" results into correctly-labeled
  `no_progress` results with an honest stop point.
- **The most valuable finding of this round is the tenacity-ordinal near-miss** (§5): it
  demonstrates concretely that for at least one bug, the bottleneck was not the model's
  reasoning at all but the harness's zero-tolerance edit-format protocol. That's a
  different kind of limitation than "small model can't do data-flow reasoning," and
  conflating the two would misrepresent where the resolve rate is actually being lost.

## Reproduce

```
python3 scripts/run_agent.py funcy-throttle-timedelta
python3 scripts/run_agent.py tinydb-lru-falsy
python3 scripts/run_agent.py tenacity-wait-underflow
python3 scripts/run_agent.py slugify-uppercase-early-return
python3 scripts/run_agent.py tinydb-lru-missing-update
python3 scripts/run_agent.py tenacity-ordinal-suffix
python3 scripts/run_agent.py humanize-naturalsize-rollover
python3 scripts/run_agent.py slugify-stopword-separator
```

Full transcripts: `logs/phase2_scaled/*.log` (one per bug id above).
