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
| M4. Real instruction sets | **done** | `tools/lint.py` enforces `@from` on `lib/{x64,a64,wasm}.fi`; `spikes/isa_diff.py` verifies 108 x86-64 forms and 73 AArch64 forms against `as`/`aarch64-linux-gnu-as` (0 diffs), invalid-operand rejection, and `tools/dis.py` round-trip |
| M5. Formats (ELF segments/reloc, DWARF, Mach-O) | **done** | `lib/elf-seg.fi` (R/RX/RW `PT_LOAD` + real `.bss`), `lib/elf-obj.fi` (`ET_REL` `.o` linked with `gcc`/`aarch64-linux-gnu-gcc`), `--provenance-note`, `--dwarf` (DWARF v4 `.debug_line`/`.debug_info`/`.debug_abbrev` verified with `readelf` and `addr2line`); native signed arm64 Mach-O (`#5`) verified with `otool -l` and `codesign --verify --strict` |
| M6a. Overlays & search | pending | Parallel after M3 (`#7`) |
| M6b. Translation & disassembly | pending | Parallel after M3 (`#8`) |
| M6. Library (`libfiat`) | **next** | Parallel after M3 (`#6`) |
| M7. Resident engine & live trace | pending | Blocked on M6 (`#9`) |
| M8. Network (`use`, `fiatd`) | pending | Blocked on M7 (`#10`) |

## Implementations

- **`src/fiat-x64.fi` & `src/fiat-a64.fi`** (self-hosted core, portable Lira): implements `SPEC.md` §§1–6 and `--with`. 94/94 conformance tests pass on x86-64 and AArch64; self-hosts `A = B = C` at 26,912 bytes (x64) / 26,904 bytes (a64); all 4 cross-build routes byte-identical.
- **`src/fiat-macos-arm64.fi`** (same core, Apple silicon): 94/94 native conformance tests pass and signed stages `A = B = C`. Linux ELF output from macOS matches the C bootstrap. Unsigned Mach-O matches across both Linux targets and macOS. `make check` selects the native gate on Apple silicon.
- **`seed/fiat0.c`** (stage 0 bootstrap & reference CLI, C99): implements `SPEC.md` §§1–6, 10.1 (`--session` memo), 11–13 (`--trace`, `--why`, `--listing`, `--provenance`, `--provenance-note`, `--dwarf`, `--coverage`, `--stats`, `--with`, `--names`, `--probe`). 94/94 conformance tests pass; ASan/UBSan + `spikes/twins.py` (vs `build/fiat-x64`) clean.
- `seed/lab.py` has been retired; `seed/fiat0.c` and `src/fiat-*.fi` are the two independent implementations.

## Libraries

- `lib/x64.fi`: 64/32/16/8-bit GPRs + `xmm0`–`xmm15`, SIB `[base + index*scale + disp]`, RIP-relative memory, shifts/rotates/bit ops, `cmovcc`/`setcc`, atomics (`xchg`, `lock.cmpxchg`, `lock.xadd`) & fences, SSE2 scalar/packed FP. Every rule carries `@from` (`tools/lint.py`).
- `lib/a64.fi`: 64/32-bit GPRs + `d0`–`d31` / `f0`–`f31` FP regs, `ldp`/`stp`, pre/post-index and sign-extending loads, `adrp`/`add.lo12`, logical bitmask immediates, `csel`/`cset`, bitfield (`ubfx`/`sbfx`/`bfi`), LSE atomics (`ldaddal`/`swpal`/`casal`, `dmb.ish`), scalar FP. Every rule carries `@from` (`tools/lint.py`).
- `lib/lira-x64.fi`, `lib/lira-a64.fi`: Lira lowering + Linux syscalls (`read`, `write`, `open` mode 0755, `close`, `exit`, `mmap`), verified by 6,696 emulated cases per CPU (`spikes/semantics.py`).
- `lib/dev.fi`, `lib/linux.fi`, `lib/std.fi`: Linux startup and device slots 0–6.
- `lib/macos.fi`, `lib/macho.fi`: Apple arm64 startup and device slots 0–6 via libSystem, in a PIE Mach-O with RX/RW/R segments. Make ad hoc signs Mach-O executables on macOS. The Linux cross-build artifact is unsigned.
- `lib/elf.fi`, `lib/elf-seg.fi`, `lib/elf-obj.fi`: minimal single-segment static ELF64 (`lib/elf.fi`, used by the <= 32 KB self-hosted binary), multi-segment W^X static ELF64 with R/RX/RW `PT_LOAD` + real `.bss` + section headers (`lib/elf-seg.fi`), and relocatable `ET_REL` `.o` objects using ghost memory tables (`lib/elf-obj.fi`).
- `lib/wasm.fi`: WebAssembly seed (`spikes/wasm.fi` runs in Node), documented with `@from` and `@says`.
- `lib/x64-on-a64.fi`: x86-64-to-AArch64 translation sketch with ghost flags (`spikes/translate.py`).

## Known limitations & deferred follow-ups

- Bare-metal AArch64 Linux verification (`#1`) is still pending.
- Device slots 7 (`dir`, `#6`) and 8 (`trace`, `src/trace.fi`, `#9`) are specified in `SPEC.md` §8 and `include/fiat.h` but not yet wired in `lib/linux.fi` / `src/`.
