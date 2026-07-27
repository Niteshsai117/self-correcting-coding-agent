# self-correcting-coding-agent

A small, local benchmark for a specific question: can a 7B local coding model, given a
real bug report and a failing test, propose a correct fix - and if its first attempt is
wrong or malformed, can a retry loop with test-failure feedback get it there?

No cloud API, no framework. A local Ollama model (`qwen2.5-coder:7b`), a hand-rolled
search/replace edit format, and 8 real bugs pulled from actual fix commits in popular
Python libraries (funcy, python-slugify, tinydb, tenacity, humanize) - not synthetic or
hand-written bugs.

**Headline result (see `docs/PHASE2_SCALED_RESULTS.md` for the full writeup):
4/8 bugs resolved (50%), average 1.25 iterations for resolved bugs.** The honest
finding is that a reasoning-trace prompt and full-file context did *not* move the
needle on the harder bugs - what actually improved the numbers was fixing two real bugs
in the harness itself (a test-output parsing regex, and a loop-detection blind spot).
One bug (`tenacity-ordinal-suffix`) produced a logically correct fix that was discarded
purely because the model dropped the required edit-block delimiter format - a
protocol-adherence failure distinct from a reasoning failure.

## How it works

1. **Setup** (`src/bug_setup.py`): clone a candidate repo at the bug's pre-fix commit,
   apply the target test from the real fix commit, commit that test patch so it
   survives resets, create a dedicated venv, install deps.
2. **Context** (`src/context.py`): gather the source file the bug lives in.
3. **Prompt** (`src/prompts.py`): bug report + failing-test traceback + line-numbered
   source, with an explicit instruction to trace the bug's data flow (including
   non-adjacent lines) before proposing a fix.
4. **Generate** (`src/model_client.py`): call the local model via Ollama's
   `/api/generate`, temperature 0, fixed seed, for reproducibility.
5. **Apply** (`src/edit_parser.py`, `src/workspace.py`): parse the model's
   search/replace block(s), match against the file with whitespace normalized, apply.
6. **Test & judge** (`src/test_runner.py`): run the full suite, compare against the
   pre-fix baseline. Outcomes: `success`, `logic_incorrect` (applied, target still
   fails), `regression` (target passes but something else broke), `malformed_edit`
   (didn't parse or didn't match the file), `no_progress` (identical proposal to the
   previous iteration - loop-detection stops the run).
7. **Retry**: up to `N=4` iterations total, each retry fed the specific failure reason.

## Repo layout

```
benchmark/bugs.py       registry of all 8 bugs: commits, test IDs, bug reports
src/                     the agent pipeline (see "How it works" above)
scripts/run_agent.py     Phase 2: full retry loop for one bug
scripts/run_baseline.py  Phase 1: single-shot attempt, no retry, for comparison
scripts/smoke_test_throughput.py   measures real tokens/sec for the model on your machine
docs/                    phase-by-phase design notes and results, in chronological order
logs/                    full raw transcripts (prompts + model responses + test output)
                         for every run referenced in docs/
```

Read `docs/` in order for the full story: `PHASE0_ARCHITECTURE.md` (design) ->
`PHASE1_*` (baseline, single-shot) -> `PHASE2_RESULTS.md` /
`PHASE2_MATCHING_UPGRADE.md` (retry loop, then deterministic whitespace matching) ->
`PHASE2_ADDITIONAL_BUGS.md` (scaling from 3 to 8 bugs) -> `PHASE2_SCALED_RESULTS.md`
(final 8-bug run, honest before/after assessment).

## Setup

**Requirements:** Python 3.10+, [Ollama](https://ollama.com) running locally, `git`.

```bash
# 1. Pull the model this benchmark is built around
ollama pull qwen2.5-coder:7b

# 2. Clone this repo
git clone https://github.com/Niteshsai117/self-correcting-coding-agent.git
cd self-correcting-coding-agent

# 3. Clone the candidate repos this benchmark tests against, at whatever paths you like
mkdir -p ~/Projects/scab-workspace/candidates
cd ~/Projects/scab-workspace/candidates
git clone https://github.com/Suor/funcy
git clone https://github.com/un33k/python-slugify python-slugify
git clone https://github.com/msiemens/tinydb
git clone https://github.com/jd/tenacity
git clone https://github.com/python-humanize/humanize
```

By default the agent looks for these clones under `~/Projects/scab-workspace/candidates`
and creates disposable per-run workspaces under `~/Projects/scab-workspace/bugs`. Both
are configurable if you'd rather put them elsewhere:

```bash
export SCAB_CANDIDATES_ROOT=/path/to/your/candidates
export SCAB_WORKSPACE_ROOT=/path/to/your/scratch/bugs
```

No API keys, no `.env` file, nothing to configure beyond the above - the model runs
entirely locally via Ollama.

## Running it

```bash
# Run one bug through the full self-correcting retry loop (Phase 2)
python3 scripts/run_agent.py tinydb-lru-falsy

# Same bug, single-shot, no retries (Phase 1 baseline, for comparison)
python3 scripts/run_baseline.py tinydb-lru-falsy

# Override the retry budget (default 4)
python3 scripts/run_agent.py slugify-stopword-separator --max-iterations 6

# Check real generation throughput on your hardware before trusting wall-clock numbers
python3 scripts/smoke_test_throughput.py
```

Available bug IDs (see `benchmark/bugs.py` for full detail on each):

```
funcy-throttle-timedelta
slugify-stopword-separator
tinydb-lru-falsy
tenacity-wait-underflow
tenacity-ordinal-suffix
humanize-naturalsize-rollover
slugify-uppercase-early-return
tinydb-lru-missing-update
```

Each run prints the full prompt, model response, diff, and test results to stdout, and
returns a structured summary (`final_outcome`, per-iteration log). Every log in
`logs/phase2_scaled/` is the literal output of the corresponding
`scripts/run_agent.py <bug-id>` invocation - nothing curated or hand-edited.

## Why these bugs

Every bug is a real, empirically confirmed regression: a genuine fix commit exists in
the candidate repo's history, its parent commit is the "buggy" state, and the fix
commit's own test-file changes are what define the target failing test - not something
written for this benchmark. The method for finding and confirming each one (worktree
checkout, dedicated venv per commit, confirm the predicted failure before trusting it)
is documented in `docs/PHASE1_BASELINE_BUGS.md` and `docs/PHASE2_ADDITIONAL_BUGS.md`.

The 8 bugs span a real difficulty range: 4 are simple (a single misplaced line or
missing statement), 4 require reasoning across non-adjacent statements or
floating-point/domain-specific logic - deliberately, so the resolve rate reflects
something real rather than an artificially easy set.
