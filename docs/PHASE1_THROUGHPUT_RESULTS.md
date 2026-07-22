# Phase 1, step 1 — measured throughput

Reproducible via `scripts/smoke_test_throughput.py`. Model: `qwen2.5-coder:7b`
(Q4_K_M, via Ollama 0.30.11). Hardware: 16GB unified memory, Apple Silicon.

## Results

| Run  | Prompt tokens | Prefill tok/s | Generated tokens | Decode tok/s | Total wall-clock |
|------|--------------:|--------------:|------------------:|-------------:|------------------:|
| Cold | 459           | 412.0         | 50                 | 27.6         | 6.68s             |
| Warm | 459           | 6619.4        | 50                 | 27.8         | 2.01s             |

**Cold vs. warm:** the first request pays a one-time model-load cost (reading ~4.7GB of
weights from disk into memory) that Ollama's `prompt_eval_duration`/`eval_duration`
timers don't capture — it shows up only in total wall-clock. Ollama keeps the model
resident in memory for a few minutes after last use by default, so within an agent run
(iterations happen seconds to tens of seconds apart), only the *first* iteration of the
*first* bug pays this cost. All subsequent calls should look like the warm numbers.

**Decode throughput (~27-28 tok/s) is the number that governs iteration latency** —
prefill is fast enough (Metal-accelerated) to be a rounding error even at a few thousand
prompt tokens. Confirms the rough prior in Phase 0 (15-25 tok/s) was conservative rather
than optimistic — good, since it means the design's latency assumptions hold with margin.

## What this implies for iteration latency (estimate, not yet measured end-to-end)

For a warm model, a representative iteration with ~2000 prompt tokens and a ~300-token
edit response:
- prefill: ~2000 / 6619 ≈ 0.3s
- decode: 300 / 27.8 ≈ 10.8s
- **model latency per iteration: ~11s**, before the full test-suite run is added

This is a projection from the measured tok/s figures above, not itself a measurement —
actual per-iteration wall-clock will be confirmed once the agent loop and a real
benchmark repo's test suite are wired up in the next Phase 1 steps.

## Reproduce

```
ollama pull qwen2.5-coder:7b
python3 scripts/smoke_test_throughput.py   # run twice; first call is cold, second is warm
```
