# Fiat

A small generic macro assembler that assembles itself.

> A program is a set of decrees. Assembly is checking that they hold.

Fiat's core knows bytes, names, rules and guards. It knows no CPU and no file format: those are libraries of rules. Fiat is written in **Lira**, a portable assembly language, which is itself only rules.

    Lira            ld  r0, [s0 + 8]          portable: what Fiat is written in
      -> native     ldr x0, [x19 + 8]         x64.fi / a64.fi: real instructions, usable directly
        -> bytes    60 06 40 f9               emit

All three layers run inside Fiat. There is no external assembler or linker. To build it: `make fiat0`, which needs only a C compiler.

`build/fiat0 --listing IN OUT` prints every layer; `--why 0x400389` explains any byte, line or name; `--provenance FILE` follows every output byte to its source and the manual page behind it.

Read in this order: `AGENTS.md`, `STATUS.md`, `SPEC.md`, `PLAN.md`, then `GROWTH.md` when PLAN reaches M3. Run `make check` first.

| Path | What |
|---|---|
| `SPEC.md` | The language, Lira, the devices, the library, the resident engine |
| `STATUS.md` | Single source of truth for what is true of the codebase right now |
| `PLAN.md` | What exists, what is proven, milestones with gates, open decisions |
| `GROWTH.md` | Beyond the plan: more CPUs, WebAssembly, GPUs, depth |
| `AGENTS.md` | Working rules |
| `src/` | **Self-hosted Fiat core in portable Lira** (`fiat-x64.fi`, `fiat-a64.fi`) |
| `seed/fiat0.c` | **The C99 bootstrap & reference CLI.** Implements SPEC 1–6, 11–13 (`--trace`, `--why`, `--listing`, `--provenance`, `--coverage`, `--probe`, `--session`) |
| `lib/x64.fi` `lib/a64.fi` | Native instruction subsets |
| `lib/lira-x64.fi` `lib/lira-a64.fi` | Lira lowered to native |
| `lib/dev.fi` `lib/linux.fi` `lib/elf.fi` `lib/std.fi` | Device slots, Linux startup, static ELF, helpers |
| `lib/wasm.fi` | WebAssembly seed |
| `include/fiat.h` | Library ABI |
| `tools/dis.py` | Disassembler: the same rules, run backwards |
| `lib/x64-on-a64.fi` | Translation sketch: x86-64 source to AArch64 bytes |
| `tests/` | Conformance suite, runnable against any Fiat binary |
| `spikes/` | Experiments behind the claims in PLAN 2 |
