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

## Apple silicon macOS

```sh
make build/fiat-macos-arm64
./build/fiat-macos-arm64 input.fi output.bin
make selfhost
```

The first build uses the C bootstrap. `make selfhost` then rebuilds Fiat twice with the native assembler and compares all three signed binaries byte for byte. The build uses macOS `codesign` for ad hoc signing. `make check` runs the native gate and compares Linux ELF output with the bootstrap.

To assemble a Mach-O source directly, sign the output before running it. For example, the native assembler can rebuild itself with these commands.

```sh
./build/fiat-macos-arm64 src/fiat-macos-arm64.fi build/fiat-local
codesign --force --sign - --timestamp=none --identifier fiatasm build/fiat-local
```

### Native REPL

```sh
make repl
./build/fiat-repl
```

The Apple silicon REPL is written in Fiat assembly and built by the self-hosted assembler. It ships with the AArch64, Lira, and types libraries. Enter assembles and runs one cell. Registers, flags, the stack, and writable data persist after a successful run.
Cells execute with your user privileges. Fault rollback covers the session's register and memory state.

```text
set r0, 40
add r0, 2
:p $r0
:x @stack, 16
:rule mov*
```

- Wide terminals show live register and hex/ASCII memory panels. Ctrl-T toggles them. Page Up and Page Down move the memory view, and a successful `:x ADDRESS` selects a new address.
- Tab completes commands, instruction names, operands, labels, and rule names. Press Tab after `:x ` for the available memory aliases. `:maps` shows the actual address ranges, and `:help x` explains address syntax.
- Use `:begin` for a multiline cell, then `:run`, `:code`, or `:data`. Bracketed paste stages assembly for review with `:show`. `:offset Type.field` shows layout, and `:field label, Type.field` reads the field.
- `:rule NAME` shows every definition for that head. Use `*` or `?` to match several heads. `:tutorial ?` lists runnable lessons.

## Repository

| Path | What |
|---|---|
| `SPEC.md` | The language, Lira, the devices, the library, the resident engine |
| `STATUS.md` | Single source of truth for what is true of the codebase right now |
| `PLAN.md` | What exists, what is proven, milestones with gates, open decisions |
| `GROWTH.md` | Beyond the plan: more CPUs, WebAssembly, GPUs, depth |
| `AGENTS.md` | Working rules |
| `src/` | **Self-hosted Fiat core in portable Lira** with Linux x64, AArch64 and RISC-V 64 entry points, and macOS arm64 |
| `seed/fiat0.c` | **The C99 bootstrap & reference CLI.** Implements SPEC 1–6, 11–13 (`--trace`, `--why`, `--listing`, `--provenance`, `--coverage`, `--probe`, `--session`) |
| `lib/x64.fi` `lib/a64.fi` | Native instruction subsets |
| `lib/lira-x64.fi` `lib/lira-a64.fi` | Lira lowered to native |
| `lib/dev.fi` `lib/linux.fi` `lib/elf.fi` `lib/std.fi` | Device slots, Linux startup, static ELF, helpers |
| `lib/macos.fi` `lib/macho.fi` | Apple arm64 startup and devices, dynamic Mach-O executable format |
| `lib/wasm.fi` | WebAssembly seed |
| `include/fiat.h` | Library ABI |
| `tools/dis.py` | Disassembler: the same rules, run backwards |
| `lib/x64-on-a64.fi` | Translation sketch: x86-64 source to AArch64 bytes |
| `tests/` | Conformance suite, runnable against any Fiat binary |
| `spikes/` | Experiments behind the claims in PLAN 2 |
