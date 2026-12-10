#!/usr/bin/env python3
"""Exercise real QEMU guests through the native Fiat REPL's command interface."""

import subprocess
import sys


FIAT = sys.argv[1]


for isa in ("rv64", "x86-64", "arm64"):
    result = subprocess.run(
        [FIAT],
        text=True,
        capture_output=True,
        check=True,
        timeout=35,
        input=f"""
set r0, 17
:qemu {isa}
:target
:begin
guest_data:
emit 1, 65
:data
lea r1, guest_data
set r0, 65
add r0, 1
st1 [r1 + 0], r0
:p $r0
:x guest_data, 1
:begin
set r0, 67
st1 [r1 + 0], r0
set r2, 0
ld r3, [r2 + 0]
:run
:cancel
:p $r0
:x guest_data, 1
:quit
:p $r0
:quit
""",
    )
    assert not result.stderr, (isa, result.stderr, result.stdout)
    host_start, guest, host_end = result.stdout.partition("Returned from the QEMU guest.")
    assert f"Target  {isa}  (QEMU guest execution)" in host_start, host_start
    assert guest, result.stdout
    assert host_start.count("|B|") == 2, host_start
    assert "fault at 0x" in host_start and "(cell rolled back)" in host_start, host_start
    assert host_start.count("\n0x0000000000000042\n") == 2, host_start
    assert host_end.rstrip().endswith("0x0000000000000011"), host_end
    print(f"QEMU {isa}: guest register and memory state, fault recovery, host return passed")
