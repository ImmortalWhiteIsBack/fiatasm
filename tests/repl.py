#!/usr/bin/env python3
"""Exercise Fiat's native REPL through pipes and a real pseudo-terminal."""

import errno
import fcntl
import os
import pty
import re
import select
import subprocess
import struct
import sys
import termios
import time


FIAT = sys.argv[1]
PROMPT = b"\x1b[008G"
ANSI = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]")


def batch(source):
    result = subprocess.run(
        [FIAT], input=source, text=True, capture_output=True, check=True, timeout=30
    )
    assert "\x1b" not in result.stdout, result.stdout
    return result.stdout, result.stderr


def test_native_state():
    output, errors = batch("""
set r0, 40
add r0, 2
:p $r0
push r0
:x $sp, 8
set r0, 0
pop r0
:p $r0
cmp x0, x0
:p $nzcv
set r1, 0x3ff0000000000000
fmov d0, x1
fmov x2, d0
:p $x2
:regs
:begin
double_add_one:
add r0, r0, r0
add r0, 1
ret
:code
set r0, 20
call double_add_one
:p $r0
:begin
spin:
jmp spin
:run
:cancel
:p $r0
:reset
:p $r0
""")
    assert [line for line in output.splitlines() if re.fullmatch(r"0x[0-9a-f]{16}", line)] == [
        "0x000000000000002a", "0x000000000000002a", "0x0000000000000006",
        "0x3ff0000000000000", "0x0000000000000029", "0x0000000000000029",
        "0x0000000000000000",
    ], output
    assert "2a 00 00 00 00 00 00 00" in output
    assert "x2  0x3ff0000000000000" in output
    assert "execution timed out; cell rolled back" in errors, errors


def test_memory_and_recovery():
    output, errors = batch("""
:x 10000
:x
:x @data
:run
:run unknown_instruction
org 16
:begin
struct Record
    field Record.tag :: t.u8
    field Record.value :: t.u64
struct.end
init record :: Record
    init.set Record.tag, 65
    init.set Record.value, 42
init.end
:data
:offset Record.value
:field record, Record.value
:symbols record
:x record, 16
:x @0, 2
:x @data, 2
:maps
lea r1, record
set r0, 66
st1 [r1 + 0], r0
:begin
set r0, 67
st1 [r1 + 0], r0
ld r0, [r3 + 0]
:run
:cancel
:p $r0
:x record, 1
:maps
""")
    assert "0x0000000000002710" in output and "Try :x" in output
    assert "rw-  stack  @stack" in output
    assert "rw-  data   @data" in output
    assert "r-x  code   @code" in output
    assert "No pending source." in output
    assert "offset  0x0000000000000008  size  0x0000000000000008" in output
    assert "2a 00 00 00 00 00 00 00" in output
    assert "|A.......*.......|" in output
    assert output.count("|A.|") == 2, output
    assert re.search(r"^record  0x[0-9a-f]{16}$", output, re.MULTILINE)
    assert "fault at 0x" in output and "(cell rolled back)" in output
    assert "\n0x0000000000000042\n" in output and "|B|" in output
    assert "That map alias is unavailable" in errors
    assert "no rule: unknown_instruction" in errors
    assert "org: the REPL assigns cell addresses" in errors


def test_archive_and_tutorial():
    output, errors = batch("""
ghost version[0] = 0
:code emit 4, 0xd503201f + last(version[0])
ghost version[0] = 1
:p version[0]
:tutorial ?
:tutorial memory
:tutorial structs
:tutorial registers
:tutorial missing
""")
    assert "submission would change committed bytes or addresses" in errors, errors
    assert output.startswith("0x0000000000000000\n"), output
    for clue in ("Fiat quick start", "|Fiat.|", ":field tutorial_point, TutorialPoint.value",
                 ":p $x0", "Unknown tutorial topic"):
        assert clue in output, (clue, output)


def test_rules():
    output, errors = batch("""
rule example.one d:reg => set d, 1
:begin
rule example.two d:reg
    set d, 2
end
:code
:rule example.*
:rule no?
:rule struct
:rule missing
""")
    assert not errors, errors
    assert "rule example.one d:reg => set d, 1" in output
    assert "rule example.two d:reg\n    set d, 2\nend" in output
    assert output.index("example.two") < output.index("example.one")
    assert "<fiat>/a64.fi:" in output and "rule nop =>" in output
    assert "struct name\n    body...\n    struct.end" in output
    assert "No matching rules." in output


def test_terminal(panels=False):
    master, slave = pty.openpty()
    if panels:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 110, 0, 0))
    original = termios.tcgetattr(slave)
    env = {**os.environ, "TERM": "xterm-256color"}
    env.pop("NO_COLOR", None)
    process = subprocess.Popen([FIAT], stdin=slave, stdout=slave, stderr=slave, env=env)
    pending = b""

    def read_until(marker):
        nonlocal pending
        deadline = time.monotonic() + 8
        while marker not in pending:
            assert select.select([master], [], [], max(0, deadline - time.monotonic()))[0], (
                marker, pending
            )
            try:
                pending += os.read(master, 65536)
            except OSError as error:
                assert error.errno != errno.EIO, (marker, pending)
                raise
        end = pending.index(marker) + len(marker)
        result, pending = pending[:end], pending[end:]
        return ANSI.sub(b"", result)

    def send(keys):
        os.write(master, keys)

    try:
        header = read_until(PROMPT)
        assert b"FIAT  /  arm64 native" in header
        if panels:
            assert b"REGISTERS" in header and b"MEMORY" in header
            send(b"set r0, 40\r")
            assert b"x0  0x0000000000000028" in read_until(PROMPT)
            send(b":x @stack, 8\r")
            assert b"MEMORY" in read_until(PROMPT)
            send(b"\x1b[5~")
            assert b"REGISTERS" in read_until(PROMPT)
            send(b":panels off\r")
            assert b"REGISTERS" not in read_until(PROMPT)
            send(b":quit\r")
            assert process.wait(timeout=8) == 0
            return
        send(b":tut\t?\r")
        assert b"Fiat quick start" in read_until(PROMPT)
        send(b":x \t, 4\r")
        assert b"|....|" in read_until(PROMPT)
        send(b"add r\t")
        assert b"r0  r1  r2  r3  r4  r5  r6" in read_until(b"r6\r\n")
        send(b"0, 2\r")
        assert b"0x0000000000000002" in read_until(PROMPT)
        send(b"\x1b[A\x7f9\r")
        assert b"0x000000000000000b" in read_until(PROMPT)
        send(b"\x1b[200~set r0, 40\nadd r0, 2\x1b[201~:show\r")
        read_until(b"set r0, 40\r\nadd r0, 2\r\n")
        read_until(PROMPT)
        send(b":run\r")
        assert b"0x000000000000002a" in read_until(PROMPT)
        send(b":x @\t")
        maps = read_until(b"@code\r\n")
        assert b"@stack" in maps and b"@image" in maps and b"@data" not in maps
        send(b"\x03:rule no\t\r")
        assert b"rule nop =>" in read_until(b"rule nop =>")
        read_until(PROMPT)
        send(b"\x1b[200~sample_text:\nemit 1, \"Fiat\", 0\x1b[201~:data\r")
        read_until(b"\x1b[?2004l")
        read_until(PROMPT)
        send(b":x sample_t, 5" + b"\x1b[D" * 3 + b"\t\r")
        assert b"|Fiat.|" in read_until(PROMPT)
        send(b"\x03:quit\r")
        assert process.wait(timeout=8) == 0
        restored = termios.tcgetattr(slave)
        restored[3] &= ~termios.PENDIN   # Darwin may mark queued input for retyping
        original[3] &= ~termios.PENDIN
        assert restored == original, (restored, original)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(slave)
        os.close(master)


test_native_state()
test_memory_and_recovery()
test_archive_and_tutorial()
test_rules()
test_terminal()
test_terminal(panels=True)
print("REPL native state, maps, tutorial and terminal checks passed")
