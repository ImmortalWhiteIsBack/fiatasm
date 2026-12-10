# Status

Single source of truth for what is true of the codebase right now. Update this file whenever a milestone, gate or known limitation changes.

## Milestones

| Milestone | Status | Evidence |
|---|---|---|
| M0. Intake | **done** | `make check` ends `ALL GREEN`; CI workflow in `.github/workflows/ci.yml` |
| M1. Core in Lira (`src/`) | **done** | `src/{state,mem,lex,block,name,expr,match,exec,settle,main,fiat-x64,fiat-a64}.fi`; 94/94 conformance pass on x64 and a64; 30,000+ differential fuzz programs with 0 differences |
| M2. Self-hosting (`A = B = C`) | **done** | `stage0(src/fiat-x64.fi)` = `A` = `B` = `C` byte-for-byte (`make selfhost`); 26,912 bytes (<= 32 KB budget) |
| M3. Both CPUs (`{x64, a64}` × `{x64, a64}`) | **done (qemu)** | All four cross-build routes `{x64, a64} × {x64, a64}` byte-identical (`make cross`); 94/94 conformance pass on both CPUs; real AArch64 hardware run still pending |
| Post-M2. Fold `lab.py` into `fiat0.c` | **done** | `--trace`, `--why`, `--listing`, `--provenance`, `--coverage`, `--stats`, `@` annotations, `--names`, `--probe`, and `--session` cell memo folded into `seed/fiat0.c`; `seed/lab.py` retired |
| M4. Real instruction sets | **next** | Parallel after M3 |
| M5. Formats (ELF segments/reloc, Mach-O, DWARF) | pending | Parallel after M3 |
| M6a. Overlays & search | pending | Parallel after M3 |
| M6b. Translation & disassembly | pending | Parallel after M3 |
| M6. Library (`libfiat`) | pending | Parallel after M3 |
| M7. Resident engine & live trace | pending | Blocked on M6 |
| M8. Network (`use`, `fiatd`) | pending | Blocked on M7 |

## Implementations

- **`src/fiat-x64.fi` & `src/fiat-a64.fi`** (self-hosted core, portable Lira): implements `SPEC.md` §§1–6 and `--with`. 94/94 conformance tests pass on x86-64 and AArch64; self-hosts `A = B = C` at 26,912 bytes (x64) / 26,904 bytes (a64); all 4 cross-build routes byte-identical.
- **`seed/fiat0.c`** (stage 0 bootstrap & reference CLI, C99): implements `SPEC.md` §§1–6, 10.1 (`--session` memo), 11–13 (`--trace`, `--why`, `--listing`, `--provenance`, `--coverage`, `--stats`, `--with`, `--names`, `--probe`). 94/94 conformance tests pass; ASan/UBSan + `spikes/twins.py` (vs `build/fiat-x64`) clean.
- `seed/lab.py` has been retired; `seed/fiat0.c` and `src/fiat-*.fi` are the two independent implementations.

## Libraries

- `lib/x64.fi`, `lib/a64.fi`: minimal native instruction subsets for Lira lowering and spikes, documented with `@from` and `@says`.
- `lib/lira-x64.fi`, `lib/lira-a64.fi`: Lira lowering + Linux syscalls (`read`, `write`, `open` mode 0755, `close`, `exit`, `mmap`), verified by 6,696 emulated cases per CPU (`spikes/semantics.py`).
- `lib/dev.fi`, `lib/linux.fi`, `lib/elf.fi`, `lib/std.fi`: Linux startup, static single-segment RWX ELF header, device slots 0–6.
- `lib/wasm.fi`: WebAssembly seed (`spikes/wasm.fi` runs in Node), documented with `@from` and `@says`.
- `lib/x64-on-a64.fi`: x86-64-to-AArch64 translation sketch with ghost flags (`spikes/translate.py`).

## Known limitations & deferred follow-ups

- AArch64 execution is verified under `qemu-aarch64-static` only; real AArch64 Linux hardware verification (M3 hardware sign-off) is still pending.
- Device slots 7 (`dir`, M6) and 8 (`trace`, `src/trace.fi`) are specified in `SPEC.md` §8 and `include/fiat.h` but not yet wired in `lib/linux.fi` / `src/`.
- `lib/elf.fi` emits a single RWX `PT_LOAD` segment; separate R/RX/RW segments and real `.bss` land in M5.
- `tools/lint.py` enforcing `@from` on all native encodings lands in M4.
