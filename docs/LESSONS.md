# Lessons

Recurring pitfalls and their recoveries. Read before starting work; add an entry whenever a session burns time on a non-trivial trap. Keep entries short and concrete; promote recurring high-impact rules to `AGENTS.md` or `DECISIONS.md` and prune stale entries.

## Entries

- **Fuzz harnesses that catch `Exception` hide crashes in the lab.** `spikes/twins.py` counted unexpected Python exceptions in `odd` without failing the exit code, so `fits(0, 0)`, `arg(unknown)` and `file(123)` crashed `seed/lab.py` with `ValueError`/`TypeError`/`AttributeError` while `seed/fiat0.c` handled them cleanly.
  - Do: add explicit edge-case conformance tests in `tests/cases.txt` for every built-in function's domain boundaries (unknowns, wrong types, non-positive widths). Do not rely on fuzzing alone to catch unhandled exceptions.
  - Learned during M0 handoff review.

- **Linux `_start` `argv` walks straight into `envp` without an `argc` check.** In `lib/linux.fi`, `dev.arg(i)` indexed `[sp + 8 + i*8]` without checking `i < argc` (`[sp + 0]`), so `arg(i)` for `i > argc` returned `envp` pointers instead of `0`.
  - Do: always bounds-check `i` against `argc` (unsigned `jae`) in startup shims, and test out-of-range indices.
  - Learned during M0 handoff review.

- **Cancel CI in-progress only on pull requests, never on `master`/`main`.** Cancelling in-progress runs on the default branch starves branch-level checks when commits land quickly.
  - Do: set `cancel-in-progress: ${{ github.event_name == 'pull_request' }}` in `.github/workflows/ci.yml`.
  - Borrowed from `yrashk/ycxx`.
