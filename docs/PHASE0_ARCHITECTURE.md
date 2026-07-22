# Phase 0 — Architecture

Status: **agreed baseline**, subject to revision as Phase 1 empirical results come in.

## Target hardware

- 16GB unified memory, Apple Silicon (assumed base M-series chip; 16GB configs are
  almost always base tier, not Pro/Max).
- This is the binding constraint on model size and context window. Model weights, KV
  cache, OS, and any other running apps share the same memory pool.

## 1. Model choice

**`qwen2.5-coder:7b`, Q4_K_M quantization, served locally via Ollama.**

### Why this size

Realistic usable budget for Ollama on this machine, before swapping starts, is roughly
9-10GB. A Q4_K_M 14B model alone is ~9GB, leaving almost nothing for context (this agent
needs real context: bug report + file contents + traceback + retry history) — ruled out
as the primary choice. 7B at Q4_K_M is ~4.7GB, leaving comfortable headroom for an 8K
context window plus the OS.

### Why code-specialized over general-purpose

The task per iteration is narrow and well-specified (a concrete failing test + traceback,
not open-ended reasoning), so precise code editing matters more than broad conversational
reasoning. Code-specialized models are trained heavily on repo-level code and diff/edit
data, so at equal parameter count they're measurably better at "make exactly this change,
don't touch anything else."

Considered and rejected:
- **DeepSeek-Coder-V2-Lite** (16B total / 2.4B active MoE) — MoE saves compute, not
  memory; all 16B of weights are still resident. Too risky on 16GB.
- **CodeLlama-7B/13B** — older generation, weaker instruction-following than
  Qwen2.5-Coder on current benchmarks.
- **Llama-3.1-8B-Instruct** — solid generalist, no advantage over Qwen2.5-Coder-7B here,
  and weaker on code-specific evals.

### Honesty check

No throughput number here is a measurement — it's a rough expectation from published
M-series benchmarks (very roughly 15-25 tok/s for a 7B Q4 model on a base M-series chip).
**First task in Phase 1 is an actual throughput smoke test** on this machine, before any
agent logic is written, so every later latency claim in the write-up is measured, not
guessed.

## 2. System architecture

Hand-rolled Python control flow. Deliberately no LangChain/AutoGen/similar framework —
for an interview, "I wrote the loop myself and can explain every line" beats "the
framework did X" when X is the entire point of the project.

```
┌─────────────────────────────────────────────────────────────┐
│                        Orchestrator                          │
│              (Python, hand-rolled state machine)              │
└───────┬─────────────┬──────────────┬──────────────┬──────────┘
        │             │              │              │
        ▼             ▼              ▼              ▼
  ┌──────────┐  ┌───────────┐  ┌───────────┐  ┌──────────────┐
  │  Model   │  │ Workspace │  │   Edit    │  │  Test Runner │
  │  Client  │  │  Manager  │  │  Applier  │  │              │
  │(Ollama   │  │(git-backed│  │(search/   │  │(pytest, per- │
  │ REST API)│  │ checkout, │  │ replace,  │  │ node-id      │
  │          │  │ revert)   │  │ exact-    │  │ pass/fail/   │
  │          │  │           │  │ match)    │  │ error sets)  │
  └──────────┘  └───────────┘  └───────────┘  └──────────────┘
                                                      │
                                                      ▼
                                            ┌────────────────────┐
                                            │ Regression Detector │
                                            │ (baseline vs.       │
                                            │  post-patch set     │
                                            │  diff)              │
                                            └────────────────────┘
```

**Components:**
- **Model client** — thin wrapper over Ollama's `/api/generate`. Fixed low temperature
  (0 or near-0) and a fixed seed where supported, so results are as reproducible as a
  sampling-based system can be.
- **Workspace manager** — every bug attempt operates on a git-backed checkout. Baseline
  = clean commit before the fix. Each retry iteration reverts to baseline
  (`git checkout -- .`) before applying the next candidate patch, so failed attempts
  never compound and the model always edits from a known-clean state.
- **Edit applier** — model output is parsed as one or more **search/replace blocks**
  (exact `old_string` → `new_string` per file), not a unified diff. See rationale below.
- **Test runner** — runs the full suite via `pytest` with a JSON/structured report
  plugin, returns per-test-node-id pass/fail/error sets, not just an exit code.
- **Regression detector** — pure Python set comparison (§4).

### Why search/replace blocks instead of unified diffs

Small local models are unreliable at diff *line-number/hunk-header math* — a
semantically-correct edit frequently fails to apply because the model miscounted context
lines, polluting results with "patch didn't apply" failures unrelated to code-reasoning
quality. Search/replace with exact string matching removes that failure mode: either
`old_string` is found verbatim (apply it) or it isn't (fail loudly, feed back as a
*distinct* error type from "test still fails").

## 3. The agent loop, precisely

```
INIT
  - checkout repo at pre-fix commit
  - run full suite 3x to fingerprint flaky tests (see 4)
  - record baseline pass/fail/error set B0
  - assert target bug's test is in B0's failing set (sanity check the bug is real)

LOOP (iteration = 1..N, N=4 default, configurable):
  PLAN
    - build prompt: bug report + target traceback + source file(s) from traceback
      + (if retry) structured feedback from previous iteration
      -> model returns reasoning (logged, not executed) + edit block(s)

  ACT
    - apply edit block(s) via exact-match search/replace
      if any block fails to match -> STOP this iteration immediately,
      feed back "edit did not apply: <which block, why>", go to next iteration
      (no test run wasted on an unapplicable patch)

  OBSERVE
    - run full suite -> post-patch set B1 (passed/failed/errored, with node ids)

  DECIDE
    - target test still failing?             -> FAIL, feed traceback back, retry
    - target passing, but B1 has a           -> FAIL, feed regression list back, retry
      regression vs B0 (see 4)
    - target passing, zero regressions       -> SUCCESS, stop
    - iteration budget exhausted             -> STOP, mark UNRESOLVED
    - identical patch proposed twice in a    -> STOP, mark NO-PROGRESS
      row (loop detection)

  before next iteration: git checkout -- . (revert to B0 baseline)
```

Every terminal state (`SUCCESS`, `UNRESOLVED`, `NO-PROGRESS`) is logged with: iteration
count, wall-clock time, full diff of the accepted/last-attempted patch, and raw test
result sets. This is the source of truth for Phase 4/5 analysis — nothing gets
recomputed after the fact.

**Retry cap: N=4** — balances giving the model enough chances to self-correct against
keeping eval wall-clock time reasonable given full-suite reruns on every iteration.

## 4. What "regression" means, operationally

**Definition:** a test whose `nodeid` was in the **passing** subset of baseline set `B0`,
and is **not passing** (failed or errored) in post-patch set `B1`. Matched by exact
pytest node id, always against the *original* baseline — never against the previous
iteration's result — so a regression can't be laundered by comparing against an
already-broken intermediate state.

**Flakiness handling:** before the agent touches anything, the full suite runs 3x on the
untouched baseline. Any test whose result isn't identical across those 3 runs is tagged
`flaky` and excluded from strict regression accounting — reported separately in the
write-up ("N tests were flaky and excluded from regression scoring"), not silently
dropped and not counted against the agent.

**Collection errors** (e.g. an edit breaks an import and pytest can't collect a test
file) count as regressions on every test that fails to collect.

## 5. Tool contracts

Plain Python functions, not Ollama's native function-calling. 7B-class function-calling
reliability is uneven, and a second point of nondeterminism (did the model format the
call correctly *and* did the harness parse it correctly) is harder to debug and defend
than parsing a fenced block in a fixed, prompted format.

```python
read_file(path: str, start_line: int | None, end_line: int | None) -> str

apply_edit(path: str, old_string: str, new_string: str) -> EditResult
  # EditResult = { success: bool, error: str | None }
  # error in {"not_found", "ambiguous_match(n_occurrences)"}

run_tests(test_path: str | None = None) -> TestResult
  # TestResult = {
  #   passed: set[str], failed: set[str], errored: set[str],
  #   duration_s: float, raw_output: str
  # }

get_diff() -> str             # git diff of working tree, for audit log
revert_to_baseline() -> None  # git checkout -- .
```

The model never calls these directly — it emits structured text, the orchestrator
parses it and invokes these. Every call is logged per iteration.

## 6. Risks and limitations — flagged now, not discovered later

- **Resolve rate will be modest, deliberately.** A 7B local model has a real ceiling.
  Rough prior (not a claim, to be replaced by measurement): 15-40% single-shot resolve
  rate depending on bug difficulty, with self-correction lifting it somewhat. The
  portfolio value is the **harness** — regression-safe retry loop, reproducible eval
  methodology — not the headline resolve number.
- **Suite speed is the binding constraint on N.** Every iteration reruns the full suite.
  Benchmark repos must have sub-few-second-to-low-tens-of-seconds suites, or N=4 retries
  x full-suite cost gets expensive fast.
- **Context window limits scope to small, mostly single-file bugs.** Multi-file,
  cross-cutting bugs are out of scope and should be excluded at benchmark-curation time,
  not silently failed on.
- **Sampling nondeterminism.** Fixed seed/low temperature narrows this but doesn't
  eliminate it. Write-up must state this is a single run per bug (unless we later choose
  to spend the time on repeated trials to report variance — a Phase 4 decision).
- **Bugs this cannot handle, by design:** concurrency/race-condition bugs, performance
  bugs (no failing functional test to target), bugs requiring new test fixtures/data the
  agent can't infer, environment/dependency-version bugs, anything needing
  network/external services, bugs whose fix requires product/requirements knowledge not
  present in the repo.
- **16GB is genuinely tight.** Eval runs should happen with other heavy apps closed. If
  Phase 1 throughput testing shows unacceptable slowdowns from context length, the
  documented fallback is a lower `num_ctx` or a smaller quant/model.
