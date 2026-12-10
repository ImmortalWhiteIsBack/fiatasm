# Status

Single source of truth for what is true of the codebase right now. Update this file whenever a milestone, gate or known limitation changes.

## Milestones

| Milestone | Status | Evidence |
|---|---|---|
| M0. Intake | **done** | `make check` ends `ALL GREEN`; CI workflow in `.github/workflows/ci.yml` |
| M1. Core in Lira (`src/`) | **in progress** | Step 1 (`src/state.fi`, `src/mem.fi`, `DEV_MEM`) done & verified on x64/a64 (`make memcheck`); next: step 2 (`src/lex.fi`) |
| M2. Self-hosting (`A = B = C`) | pending | Blocked on M1 |
| M3. Both CPUs (`{x64, a64}` × `{x64, a64}`) | pending | Blocked on M2 |
| M4. Real instruction sets | pending | Parallel after M3 |
| M5. Formats (ELF segments/reloc, Mach-O, DWARF) | pending | Parallel after M3 |
| M6a. Overlays & search | pending | Parallel after M3 |
| M6b. Translation & disassembly | pending | Parallel after M3 |
| M6. Library (`libfiat`) | pending | Parallel after M3 |
| M7. Resident engine & live trace | pending | Blocked on M6 |
| M8. Network (`use`, `fiatd`) | pending | Blocked on M7 |

## Implementations

- **`seed/fiat0.c`** (stage 0 bootstrap, C99): implements `SPEC.md` §§1–6 and `--with`. 93/93 conformance tests pass; ASan/UBSan + `spikes/twins.py` clean.
- **`seed/lab.py`** (lab, Python 3): independent implementation of `SPEC.md` §§1–6, 11–13 (`--trace`, `--why`, `--listing`, `--provenance`, `--with`, `--coverage`, memo). 93/93 conformance tests pass.
- **`src/`** (self-hosted core, Lira): `src/state.fi` and `src/mem.fi` implemented and verified on x86-64 and AArch64 (`spikes/memcheck.fi`). Remaining M1 modules: `lex.fi`, `block.fi`, `name.fi`, `expr.fi`, `match.fi`, `exec.fi`, `settle.fi`, `trace.fi`, `main.fi`.

## Libraries

- `lib/x64.fi`, `lib/a64.fi`: minimal native instruction subsets for Lira lowering and spikes, documented with `@from` and `@says`.
- `lib/lira-x64.fi`, `lib/lira-a64.fi`: Lira lowering + Linux syscalls (including `sys.mmap`), verified by 6,696 emulated cases per CPU (`spikes/semantics.py`).
- `lib/dev.fi`, `lib/linux.fi`, `lib/elf.fi`, `lib/std.fi`: Linux startup, static single-segment RWX ELF header, device slots 0–6 (`read`, `write`, `open`, `close`, `exit`, `arg`, `mem`).
- `lib/wasm.fi`: WebAssembly seed (`spikes/wasm.fi` runs in Node), documented with `@from` and `@says`.
- `lib/x64-on-a64.fi`: x86-64-to-AArch64 translation sketch with ghost flags (`spikes/translate.py`).

## Known limitations & deferred follow-ups

- Device slots 7 (`dir`, M6) and 8 (`trace`, M1 step 7) are specified in `SPEC.md` §8 and `include/fiat.h` but not yet wired in `lib/linux.fi`.
- `lib/elf.fi` emits a single RWX `PT_LOAD` segment; separate R/RX/RW segments and real `.bss` land in M5.
- AArch64 execution is currently verified under `qemu-aarch64-static` only; real AArch64 hardware verification is part of M3.
- Most native encoding rules in `lib/x64.fi` and `lib/a64.fi` do not yet have `tools/lint.py` enforcing `@from` (M4 gate), though annotations are being added now.
- `seed/lab.py` does not yet include arm-level annotations in `--trace` output (`SPEC.md` §13).
