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
| M6a. Overlays & search | **done** | `--with` byte-identical across `fiat0`, `fiat-x64`, `fiat-a64`; `tools/search.py` finds planted improvements with `@for`/`@tested` and rejects broken/worse candidates (`spikes/search_check.py`) |
| M6b. Translation & disassembly | **done** | `lib/x64-on-a64.fi` expanded (32/16/8-bit ops, unsigned/signed branches, `test`/bit ops, `push`/`pop`/`call`/`ret`, strict flag refusals), `docs/TRANSLATE.md` design note, 10,000 random inputs with 0 diffs (`spikes/translate.py`), `tools/dis.py` round-trip verified (`spikes/isa_diff.py`, `spikes/reverse.py`) |
| M6. Library (`libfiat`) | **done** | `src/libfiat-{x64,a64}.fi` (position-independent Lira blobs) + `src/libfiat.c` (`include/fiat.h`, `DEV_DIR`, `DEV_TRACE`); `spikes/libfiat_test.c` builds `src/fiat-x64.fi` purely from memory (byte-identical to `build/fiat-x64`), runs 10,000 builds with ~8 KiB RSS delta, and passes on x86-64 and AArch64 |
| M7. Resident engine & live trace | **done** | SPEC §10.1 cell memo + LRU eviction (`seed/fiat0.c --session`), 1-line edit to `src/fiat-x64.fi` executes 1/6508 cells (0.015% < 1%), 2,000+ edits across rules/shapes/classes/includes/locals with 0 diffs, live trace host `tools/trace.py` (`tree`, `hist`, `watch`), verified by `spikes/m7_check.py` |
| M8. Network (`use`, `fiatd`) | **done** | `use "path" as P` + `bytes(P)` isolated unit worlds in both `seed/fiat0.c` and self-hosted `src/` (97/97 conformance across all 4 assemblers); `src/fiatd.c` (Unix socket 0600, framed binary protocol SPEC §10.4, multi-threaded per-client `libfiat` isolation, comment-insensitive early cutoff) + `src/fiatc.c` (in-process fallback), verified by `spikes/m8_check.py` |
| Wave 1. RISC-V 64 (`rv64`) | **done** | `lib/rv64.fi` (all rules `@from`), `lib/lira-rv64.fi`, `src/fiat-rv64.fi` (33,240 bytes, core unchanged); 97/97 conformance pass under `qemu-riscv64-static`; 6,696 semantics cases pass; all 9 routes `{x64, a64, rv64} × {x64, a64, rv64}` byte-identical |
| Wave 3. WebAssembly 2.0 & eBPF | **done** | `lib/wasm.fi` (full i32/i64/memory/table/import/conversion ops, validated & executed in Node.js) and `lib/ebpf.fi` (RFC 9669 ALU64/ALU32/LDDW/LDX/STX/JMP/CALL/EXIT, `EM_BPF` ELF64 `.o` + RFC 9669 VM), all rules `@from`, verified by `spikes/wave3_check.py` |
| Wave 4. WebAssembly host (`lib/lira-wasm.fi`) | **done** | `lib/lira-wasm.fi` (`br_table` dispatch loop over 35 compact Lira ops + Data section at `0x10000`), `src/fiat-wasm.fi` (40,964 bytes, core unchanged), `tools/fiat-wasm.js`; `build/fiat.wasm` running in Node.js assembles `src/fiat-x64.fi` to the exact same bytes as native M2 and self-hosts `src/fiat-wasm.fi` byte-for-byte (`make wave4`) |
| Wave 6. Editor service (LSP) & lifter | **done** | `tools/fiat_lsp.py` (LSP 3.17 over `fiat0 --session`, 8.6 ms edit-to-bytes latency < 20 ms, live diagnostics, hover `@says`/`@from`, go-to-definition) and `tools/lift.py` (x86-64 -> portable Lira -> AArch64 & RISC-V 64, 100/100 inputs agree), verified by `spikes/lsp_check.py` |
| Wave 7. SMT proofs & proof-gated search | **done** | `tools/prove.py` decodes emitted machine code into `QF_ABV` SMT-LIB2 and proves 57/57 Lira lowering rules each on x86-64, AArch64, and RISC-V 64 (`z3` `unsat`, 171/171); `tools/search.py --prove` rejects unsound candidates and emits `@proven` overlays without altering default builds (`spikes/prove_check.py`) |

## Implementations

- **`src/fiat-{x64,a64,rv64}.fi`** (self-hosted core, portable Lira): implements `SPEC.md` §§1–6, §10.2 (`use "path" as P` / `bytes(P)`), `--with` and source-level `with "path"`, and `DEV_TRACE` (slot 8). 99/99 conformance tests pass on x86-64, AArch64, and RISC-V 64; self-hosts `A = B = C` (<= 32 KiB on x64); all 9 cross-build routes `{x64, a64, rv64} × {x64, a64, rv64}` byte-identical.
- **`src/fiat-macos-arm64.fi`** (same core, Apple silicon): native conformance tests pass and signed stages `A = B = C`. Linux ELF output from macOS matches the C bootstrap. Unsigned Mach-O matches across Linux x64, AArch64 and RISC-V 64 cross-builds. `make check` selects the native gate on Apple silicon.
- **`build/fiat-repl`** (Apple silicon, written in Fiat assembly): executes AArch64 cells with persistent registers, stack and writable data. The terminal provides live register and memory panels, syntax highlighting, history, staged paste, completion, a tutorial, and symbol, struct and rule inspection. `make replcheck` verifies native state, byte identity, and pseudo-terminal interaction.
- **`build/libfiat.a` (`src/libfiat.c` + `src/libfiat-{x64,a64}.fi`)** (embeddable C library): implements `include/fiat.h` (`SPEC.md` §§8–9) over the position-independent Lira blob with zero syscalls, virtual overlays, `DEV_DIR`, `DEV_TRACE`, `longjmp` error recovery, and per-build memory reclamation.
- **`build/fiatd` & `build/fiat-client` (`src/fiatd.c`, `src/fiatc.c`)**: multi-threaded Unix-socket resident daemon (`SPEC.md` §10.4) with comment-insensitive early cutoff (including transitive `include` and `with` targets), per-client isolation, and transparent in-process fallback.
- **`seed/fiat0.c`** (stage 0 bootstrap & reference CLI, C99): implements `SPEC.md` §§1–6, 10.1 (`--session` memo + LRU eviction), 10.2 (`use`/`bytes`), 11–13 (`--trace`, `--why`, `--listing`, `--provenance`, `--provenance-note`, `--dwarf`, `--coverage`, `--stats`, `--with` / `with "path"`, `--names`, `--probe`). 99/99 conformance tests pass; ASan/UBSan + `spikes/twins.py` (vs `build/fiat-x64`) clean.
- `seed/lab.py` has been retired; `seed/fiat0.c` and `src/fiat-*.fi` are the two independent implementations.

## Libraries

- `lib/x64.fi`: 64/32/16/8-bit GPRs + `xmm0`–`xmm15`, SIB `[base + index*scale + disp]`, RIP-relative memory, shifts/rotates/bit ops, `cmovcc`/`setcc`, atomics (`xchg`, `lock.cmpxchg`, `lock.xadd`) & fences, SSE2 scalar/packed FP. Every rule carries `@from` (`tools/lint.py`).
- `lib/a64.fi`: 64/32-bit GPRs + `d0`–`d31` / `f0`–`f31` FP regs, `ldp`/`stp`, pre/post-index and sign-extending loads, `adrp`/`add.lo12`, logical bitmask immediates, `csel`/`cset`, bitfield (`ubfx`/`sbfx`/`bfi`), LSE atomics (`ldaddal`/`swpal`/`casal`, `dmb.ish`), scalar FP. Every rule carries `@from` (`tools/lint.py`).
- `lib/rv64.fi`: RV64IM native instruction encodings (`x0`–`x31`, scattered J/B immediates, ratcheted ±4 KiB / ±1 MiB branches, exact 64-bit `li`). Every rule carries `@from` (`tools/lint.py`).
- `lib/lira-x64.fi`, `lib/lira-a64.fi`, `lib/lira-rv64.fi`: Lira lowering + Linux syscalls (`read`, `write`, `open` mode 0755, `close`, `exit`, `mmap`), verified by 6,696 emulated cases per CPU (`spikes/semantics.py`).
- `lib/dev.fi`, `lib/linux.fi`, `lib/std.fi`: Linux startup and device slots 0–8.
- `lib/macos.fi`, `lib/macho.fi`: Apple arm64 startup and device slots 0–6 via libSystem, in a PIE Mach-O with RX/RW/R segments. Make ad hoc signs Mach-O executables on macOS. The Linux cross-build artifact is unsigned.
- `lib/elf.fi`, `lib/elf-seg.fi`, `lib/elf-obj.fi`: minimal single-segment static ELF64 (`lib/elf.fi`, used by the <= 32 KB self-hosted binary), multi-segment W^X static ELF64 with R/RX/RW `PT_LOAD` + real `.bss` + section headers (`lib/elf-seg.fi`), and relocatable `ET_REL` `.o` objects using ghost memory tables (`lib/elf-obj.fi`).
- `lib/wasm.fi`: WebAssembly 2.0 native target (i32/i64, linear memory, tables, imports, conversions), all rules `@from`, verified in Node.js (`spikes/wasm.fi`, `spikes/wave3_check.py`).
- `lib/ebpf.fi`: Linux eBPF (RFC 9669) native target (ALU64/ALU32, LDDW, LDX/STX, JMP, CALL, EXIT), all rules `@from`, verified as `EM_BPF` ELF64 `.o` + RFC 9669 VM (`spikes/wave3_check.py`).
- `lib/x64-on-a64.fi`: x86-64-to-AArch64 static translation with ghost flags, 32/16/8-bit ops, and stack/call conventions (`spikes/translate.py`, 10,000 random inputs).
- `lib/types.fi`: pure-library higher-level programming layer over portable Lira (zero core changes) – basic & compound types (`t.void`, `t.bool`, `t.u8`–`t.u64`, `t.i8`–`t.i64`, `t.ptr`, `*T`, `T[N]`), `struct`/`enum`/`bitfield` + `init`/`pack.*`, function `sig`/`fn`/`call.t`/`callr.t` with flow-sensitive ghost register types (TAL, forgotten at labels), `trait`/`impl` vtables (embedded `vcall` and fat-pointer `vcall.fat`), and first-class `:op` combinators (`apply`/`reduce`). Used by `src/state.fi` (18 core structs) and verified by `spikes/types_check.py` (x64/a64/rv64 byte-identical across `fiat0` and `fiat-x64`, x64 native execution, and 10 compile-time negative rejection tests).

## Known limitations & deferred follow-ups

- Bare-metal AArch64 Linux verification (`#1`) is still pending.
- The REPL targets native Apple silicon. Foreign ISA selection, Linux execution adapters, and QEMU-backed execution are tracked in `#46`.
- The REPL has a 1 MiB image and a byte-oriented terminal editor. Source overlays and full excerpts across include boundaries are deferred to `#48`.
- Moving full observability & incremental memo into self-hosted Fiat (`src/`) and shrinking `seed/fiat0.c` back to a ~600-line pure bootstrap is tracked in `#22`.
- Optional compile-time effect / capability bitmasks on `sig`/`fn` in `lib/types.fi` are tracked in `#25`.
