"""
Phase 1, step 1: measure actual tokens/sec for qwen2.5-coder:7b on this machine.

Uses a representative prompt (bug report + traceback + source snippet + a request
for a search/replace-style fix) rather than a toy prompt, since prompt length and
shape affect prefill time and this number is meant to inform real design decisions
(num_ctx, retry budget wall-clock cost), not just satisfy curiosity.

Ollama's /api/generate response includes eval_count and eval_duration (nanoseconds)
for the generation phase, and prompt_eval_count / prompt_eval_duration for the
prompt-processing (prefill) phase. Both are reported directly by Ollama, not
computed by us, so these numbers are measurements, not guesses.
"""

import json
import time
import urllib.request

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen2.5-coder:7b"

REPRESENTATIVE_PROMPT = '''You are a coding agent fixing a bug. You will be shown a bug \
report, a failing test's traceback, and the relevant source file. Propose a fix as one \
or more search/replace blocks in this exact format:

<<<FILE: path/to/file.py>>>
<<<SEARCH>>>
exact original code
<<<REPLACE>>>
exact new code
<<<END>>>

--- BUG REPORT ---
`Calculator.divide` raises ZeroDivisionError instead of returning a domain-specific
error when dividing by zero. Callers expect a `DivisionByZeroError` to be raised so
they can catch it distinctly from other arithmetic errors.

--- FAILING TEST TRACEBACK ---
tests/test_calculator.py::test_divide_by_zero_raises_domain_error FAILED

    def test_divide_by_zero_raises_domain_error():
        calc = Calculator()
        with pytest.raises(DivisionByZeroError):
>           calc.divide(10, 0)
E           ZeroDivisionError: division by zero

tests/test_calculator.py:42: ZeroDivisionError

--- SOURCE FILE: calculator.py ---
class DivisionByZeroError(Exception):
    """Raised when a division operation would divide by zero."""
    pass


class Calculator:
    def __init__(self):
        self.history = []

    def add(self, a, b):
        result = a + b
        self.history.append(("add", a, b, result))
        return result

    def subtract(self, a, b):
        result = a - b
        self.history.append(("subtract", a, b, result))
        return result

    def multiply(self, a, b):
        result = a * b
        self.history.append(("multiply", a, b, result))
        return result

    def divide(self, a, b):
        result = a / b
        self.history.append(("divide", a, b, result))
        return result

    def clear_history(self):
        self.history = []

--- END SOURCE FILE ---

Propose the fix now, using the search/replace block format shown above. Keep the \
change minimal and scoped to the bug described.'''


def main():
    payload = {
        "model": MODEL,
        "prompt": REPRESENTATIVE_PROMPT,
        "stream": False,
        "options": {
            "temperature": 0,
            "seed": 42,
            "num_ctx": 8192,
        },
    }

    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    wall_start = time.monotonic()
    with urllib.request.urlopen(req) as resp:
        body = json.loads(resp.read())
    wall_elapsed = time.monotonic() - wall_start

    prompt_tokens = body.get("prompt_eval_count", 0)
    prompt_duration_s = body.get("prompt_eval_duration", 0) / 1e9
    gen_tokens = body.get("eval_count", 0)
    gen_duration_s = body.get("eval_duration", 0) / 1e9

    prefill_tps = prompt_tokens / prompt_duration_s if prompt_duration_s > 0 else float("nan")
    decode_tps = gen_tokens / gen_duration_s if gen_duration_s > 0 else float("nan")

    print("=== Ollama throughput smoke test: qwen2.5-coder:7b ===")
    print(f"Prompt tokens:        {prompt_tokens}")
    print(f"Prefill time (s):     {prompt_duration_s:.2f}")
    print(f"Prefill tok/s:        {prefill_tps:.1f}")
    print()
    print(f"Generated tokens:     {gen_tokens}")
    print(f"Decode time (s):      {gen_duration_s:.2f}")
    print(f"Decode tok/s:         {decode_tps:.1f}")
    print()
    print(f"Total wall-clock (s): {wall_elapsed:.2f}")
    print()
    print("--- Model output ---")
    print(body.get("response", "<no response field>"))


if __name__ == "__main__":
    main()
