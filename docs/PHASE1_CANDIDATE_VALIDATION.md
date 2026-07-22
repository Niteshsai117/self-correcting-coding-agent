# Phase 1 — candidate repo validation (empirical)

Method: clone each repo into `scab-workspace/candidates/<name>/` (sibling to this
project repo, never inside it), create an isolated venv, install the repo + its real
test dependencies, then run the suite with `pytest-socket`'s `--disable-socket` to
force any real network call to raise instead of silently succeeding/failing on
connectivity. `--allow-unix-socket` is added where needed to avoid false positives from
event-loop internals (see tenacity below) — this still blocks real `AF_INET` network
calls, it only permits local-process Unix domain sockets.

This is a measurement, not an inference from reading the repo's description or docs.

## Results

| Repo | Command used | Result | Wall-clock |
|---|---|---|---|
| funcy | `pytest --disable-socket -q` (after `pip install -r test_requirements.txt`) | 205 passed | 0.28s |
| tenacity | `pytest --disable-socket --allow-unix-socket -q` | 171 passed, 1 skipped | 2.01s |
| python-slugify | `pytest --disable-socket --allow-unix-socket -q` | 82 passed | 0.19s |
| humanize | `pytest --disable-socket --allow-unix-socket -q -p no:codspeed --benchmark-skip` | 700 passed, 84 skipped | 0.70s |
| tinydb | `pytest --disable-socket --allow-unix-socket -q` (after `pip install pytest-cov`) | 216 passed | 1.35s |
| dateutil | n/a | **disqualified** | n/a |

DB-client grep (`psycopg|pymongo|sqlalchemy|redis|boto3|pymysql`) against each `tests/`
directory: zero matches across all six repos.

## Notable findings from actually running these (not visible from just reading about them)

- **tenacity**: a naive `--disable-socket` run fails 29 tests in `test_asyncio.py` /
  `test_tornado.py` with `SocketBlockedError`. This is NOT tenacity making real network
  calls — asyncio's default event loop opens a local Unix-domain self-pipe socket pair
  for internal wakeup signaling, which `pytest-socket` blocks indiscriminately unless
  told to allow Unix sockets. Confirmed genuinely network-free only after re-running
  with `--allow-unix-socket` (which still blocks real `AF_INET`/`AF_INET6` connections).
- **humanize**: ships `pytest-benchmark`, which by default runs real microbenchmark
  timing loops (thousands of rounds) as part of the normal test run, inflating suite
  time from ~0.5s to ~7.5s with pure timing noise unrelated to correctness. Excluded via
  `--benchmark-skip` since our regression detector only cares about pass/fail, not
  timing variance.
- **tinydb**: `pytest.ini` hardcodes `--cov-append --cov-report --cov` flags; without
  `pytest-cov` installed, pytest refuses to even start (`unrecognized arguments`) —
  looks like a network/setup problem at first glance but is just a missing dev
  dependency.
- **dateutil**: latest pytest (9.x) turns a parametrize-related deprecation warning
  into a collection error outright. Pinning `pytest==7.4.3` fixes collection, but then
  42 timezone-related tests fail on local file I/O errors reading zoneinfo data;
  installing the `tzdata` PyPI package did not resolve this. Disqualified — not because
  of network dependency, but because of real dependency/environment fragility that
  would need further investigation to resolve, which conflicts with the project's
  "boring, low-friction test suites" goal.

## Shortlist for Phase 1 baseline (2-3 hand-picked bugs)

**funcy** and **python-slugify** first — both pure-function logic, easiest to verify a
candidate fix is unambiguously correct with no class/state complexity. **tinydb** as
the third pick, to confirm the pipeline also handles class-based/stateful code.

tenacity and humanize remain good candidates for Phase 3's larger 30-50 bug benchmark
(both have real async/perf-adjacent edge cases worth including for diversity), but
weren't needed for the initial 2-3 baseline bugs.

## Reproduce

```
mkdir -p scab-workspace/candidates && cd scab-workspace/candidates
git clone https://github.com/<org>/<repo>.git <name>
cd <name> && python3 -m venv .venv
./.venv/bin/pip install -e . pytest pytest-socket   # plus repo-specific test deps
./.venv/bin/python -m pytest --disable-socket --allow-unix-socket -q
```
