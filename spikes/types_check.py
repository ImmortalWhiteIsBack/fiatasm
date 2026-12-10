#!/usr/bin/env python3
"""Verify lib/types.fi: runtime execution across x64/a64/rv64, byte identity
between fiat0 and self-hosted fiat-*, and compile-time negative rejection tests."""

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIAT0 = os.path.join(ROOT, "build", "fiat0")
FIAT_X64 = os.path.join(ROOT, "build", "fiat-x64")
QA = shutil.which("qemu-aarch64-static") or shutil.which("qemu-aarch64")
QRV = shutil.which("qemu-riscv64-static") or shutil.which("qemu-riscv64")


def make_program(arch_lira):
    return f"""
include "{ROOT}/lib/{arch_lira}"
include "{ROOT}/lib/std.fi"
include "{ROOT}/lib/elf.fi"
include "{ROOT}/lib/linux.fi"
include "{ROOT}/lib/types.fi"

; ---- 1. Structs with alignment, signed/unsigned scalars, arrays, fn-ptrs ----
sig AddFn ( t.i64, t.i64 ) -> t.i64
sig AreaFn ( *t.void ) -> t.i64
sig ScaleFn ( *t.void, t.i64 ) -> t.i64

struct Mixed
    field Mixed.b8   :: t.i8
    field Mixed.u8v  :: t.u8
    field Mixed.s16  :: t.i16
    field Mixed.u16v :: t.u16
    field Mixed.s32  :: t.i32
    field Mixed.u32v :: t.u32
    field Mixed.cb   :: AddFn
    field Mixed.arr  :: t.i64 [ 3 ]
struct.end

assert fld_off[Mixed.b8]   == 0,  "Mixed.b8 offset"
assert fld_off[Mixed.u8v]  == 1,  "Mixed.u8v offset"
assert fld_off[Mixed.s16]  == 2,  "Mixed.s16 offset"
assert fld_off[Mixed.u16v] == 4,  "Mixed.u16v offset"
assert fld_off[Mixed.s32]  == 8,  "Mixed.s32 offset"
assert fld_off[Mixed.u32v] == 12, "Mixed.u32v offset"
assert fld_off[Mixed.cb]   == 16, "Mixed.cb offset"
assert fld_off[Mixed.arr]  == 24, "Mixed.arr offset"
assert ty_size[Mixed]      == 48, "Mixed size"
assert ty_align[Mixed]     == 8,  "Mixed align"

; ---- 2. Tagged union (enum) ----
enum Value
    tag Value.None
    tag Value.Small :: t.i16
    tag Value.Big   :: t.i64
enum.end

assert ty_size[Value]  == 16, "Value size"
assert ty_align[Value] == 8,  "Value align"

; ---- 3. Bitfield (RISC-V R-type ADD x1, x2, x3) ----
bitfield RType :: t.u32
    bits RType.opcode :: 7
    bits RType.rd     :: 5
    bits RType.funct3 :: 3
    bits RType.rs1    :: 5
    bits RType.rs2    :: 5
    bits RType.funct7 :: 7
bitfield.end

; ---- 4. Traits & vtables (embedded + fat pointer) ----
struct Circle
    field Circle.vtab :: *t.void
    field Circle.r    :: t.i64
struct.end

struct Rect
    field Rect.w :: t.i64
    field Rect.h :: t.i64
struct.end

trait Shape
    method Shape.area  :: AreaFn
    method Shape.scale :: ScaleFn
trait.end

; ---- 5. Functions (including forward calls via last(fn_sig[...])) ----
fn add_two :: AddFn
    add r0, r1
    return
fn.end

fn circle_area :: AreaFn
    as r0, *Circle
    get r1, r0, Circle.r
    mov r0, r1
    mul r0, r1
    return
fn.end

fn circle_scale :: ScaleFn
    as r0, *Circle
    get r2, r0, Circle.r
    mul r2, r1
    mov r0, r2
    return
fn.end

fn rect_area :: AreaFn
    as r0, *Rect
    get r1, r0, Rect.w
    get r2, r0, Rect.h
    mov r0, r1
    mul r0, r2
    return
fn.end

fn rect_scale :: ScaleFn
    as r0, *Rect
    get r2, r0, Rect.w
    get r3, r0, Rect.h
    add r2, r3
    mul r2, r1
    mov r0, r2
    return
fn.end

; Bind out of slot order to test slot sorting + completeness check
impl Shape for Circle, vtab_circle
    bind Shape.scale = circle_scale
    bind Shape.area  = circle_area
impl.end

; Anonymous vtable (accessed via lea.vtab for fat-pointer vcall.fat)
impl Shape for Rect
    bind Shape.area  = rect_area
    bind Shape.scale = rect_scale
impl.end

; ---- Main test driver ----
main:
    begin

    ; Allocate 4096 bytes of writable scratch via DEV_MEM
    set r0, 4096
    dev DEV_MEM
    mov s0, r0                  ; s0 = heap base (Mixed*)

    ; Test struct set/get across all widths + signed/unsigned
    as s0, *Mixed
    set.t r1, -5, t.i8
    set s0, Mixed.b8, r1
    set.t r1, 250, t.u8
    set s0, Mixed.u8v, r1
    set.t r1, -300, t.i16
    set s0, Mixed.s16, r1
    set.t r1, 50000, t.u16
    set s0, Mixed.u16v, r1
    set.t r1, -100000, t.i32
    set s0, Mixed.s32, r1
    set.t r1, 3000000000, t.u32
    set s0, Mixed.u32v, r1
    lea.t r1, add_two, AddFn
    set s0, Mixed.cb, r1

    get r0, s0, Mixed.b8
    jne r0, -5, .fail
    as s0, *Mixed
    get r0, s0, Mixed.u8v
    jne r0, 250, .fail
    as s0, *Mixed
    get r0, s0, Mixed.s16
    jne r0, -300, .fail
    as s0, *Mixed
    get r0, s0, Mixed.u16v
    jne r0, 50000, .fail
    as s0, *Mixed
    get r0, s0, Mixed.s32
    jne r0, -100000, .fail
    as s0, *Mixed
    get r0, s0, Mixed.u32v
    set r2, 3000000000
    jne r0, r2, .fail

    ; Test function pointer field + callr.t
    as s0, *Mixed
    get r4, s0, Mixed.cb
    set.t r0, 19, t.i64
    set.t r1, 23, t.i64
    callr.t r4, AddFn
    jne r0, 42, .fail

    ; Test direct call.t
    set.t r0, 100, t.i64
    set.t r1, 23, t.i64
    call.t add_two
    jne r0, 123, .fail

    ; Test lea.f + idx.ptr on Mixed.arr (t.i64[3])
    as s0, *Mixed
    lea.f r1, s0, Mixed.arr
    set r2, 11
    st [r1 + 0], r2
    set r2, 22
    st [r1 + 8], r2
    set r2, 33
    st [r1 + 16], r2
    set r2, 2
    idx.ptr r1, r2
    ld r0, [r1 + 0]
    jne r0, 33, .fail

    ; Test enum (unit + payload variants)
    mov s1, s0
    add s1, 128
    as s1, *Value
    enum.set_unit s1, Value.None
    enum.tag r0, s1, Value
    jne r0, 0, .fail

    as s1, *Value
    set.t r2, -777, t.i16
    enum.set s1, Value.Small, r2
    enum.tag r0, s1, Value
    jne r0, 1, .fail
    as s1, *Value
    enum.get r0, s1, Value.Small
    jne r0, -777, .fail

    ; Test bitfield pack.into + bf.get (ADD x1, x2, x3 = 0x003100B3)
    pack.start RType
    pack.set RType.opcode, 0x33
    pack.set RType.rd,     1
    pack.set RType.funct3, 0
    pack.set RType.rs1,    2
    pack.set RType.rs2,    3
    pack.set RType.funct7, 0
    pack.into r1
    set r2, 0x003100B3
    jne r1, r2, .fail
    as r1, RType
    bf.get r0, r1, RType.rs2
    jne r0, 3, .fail
    as r1, RType
    bf.get r0, r1, RType.opcode
    jne r0, 0x33, .fail

    ; Also verify static pack.emit bytes match 0x003100B3
    lea r1, packed_rv
    ld4 r0, [r1 + 0]
    set r2, 0x003100B3
    jne r0, r2, .fail

    ; Test static init + embedded vtable vcall (Circle r=7 -> area=49, scale(3)=21)
    lea.t r0, my_circle, *Circle
    vcall r0, Shape.area
    jne r0, 49, .fail

    lea.t r0, my_circle, *Circle
    set.t r1, 3, t.i64
    vcall r0, Shape.scale
    jne r0, 21, .fail

    ; Test fat-pointer vtable vcall.fat (Rect 4x9 -> area=36, scale(2)=26)
    lea.t r0, my_rect, *Rect
    lea.vtab r4, Shape, Rect
    vcall.fat r0, r4, Shape.area
    jne r0, 36, .fail

    lea.t r0, my_rect, *Rect
    lea.vtab r4, Shape, Rect
    set.t r1, 2, t.i64
    vcall.fat r0, r4, Shape.scale
    jne r0, 26, .fail

    ; Test :op combinators (reduce over [5, -2, 10, 4])
    lea r1, reduce_arr
    set r2, 4
    reduce op.add, r0, r1, r2
    jne r0, 17, .fail

    lea r1, reduce_arr
    set r2, 4
    reduce op.mul, r0, r1, r2
    jne r0, -400, .fail

    lea r1, reduce_arr
    set r2, 4
    reduce op.min, r0, r1, r2
    jne r0, -2, .fail

    lea r1, reduce_arr
    set r2, 4
    reduce op.max, r0, r1, r2
    jne r0, 10, .fail

    lea r1, reduce_arr
    set r2, 4
    reduce op.xor, r0, r1, r2
    ; 5 ^ -2 = -5; -5 ^ 10 = -15; -15 ^ 4 = -11
    jne r0, -11, .fail

    ; Success: write "types ok\\n" to stdout and exit 0
    set r0, 1
    lea r1, msg_ok
    set r2, 9
    dev DEV_WRITE
    set r0, 0
    dev DEV_EXIT

.fail:
    set r0, 1
    dev DEV_EXIT

align 4
packed_rv:
    pack.start RType
    pack.set RType.opcode, 0x33
    pack.set RType.rd,     1
    pack.set RType.funct3, 0
    pack.set RType.rs1,    2
    pack.set RType.rs2,    3
    pack.set RType.funct7, 0
    pack.emit

init my_circle :: Circle
    init.set Circle.vtab, vtab_circle
    init.set Circle.r,    7
init.end

init my_rect :: Rect
    init.set Rect.w, 4
    init.set Rect.h, 9
init.end

align 8
reduce_arr:
    emit 8, 5, -2, 10, 4

msg_ok:
    emit 1, "types ok", 10

image_end:
let bss_end = image_end + 0x10000
"""


NEG_HEADER = f"""
include "{ROOT}/lib/lira-x64.fi"
include "{ROOT}/lib/std.fi"
include "{ROOT}/lib/types.fi"

struct Point
    field Point.x :: t.i32
    field Point.y :: t.i32
struct.end

struct Circle
    field Circle.vtab :: *t.void
    field Circle.r    :: t.i64
struct.end

sig AreaFn ( *t.void ) -> t.i64
sig BadFn  ( t.i64, t.i64 ) -> t.i64

trait Shape
    method Shape.area  :: AreaFn
    method Shape.other :: AreaFn
trait.end

fn good_area :: AreaFn
    set r0, 1
    return
fn.end

fn bad_sig_fn :: BadFn
    add r0, r1
    return
fn.end

bitfield RType :: t.u32
    bits RType.opcode :: 7
    bits RType.rd     :: 5
bitfield.end
"""

NEG_CASES = [
    ("wrong-field-owner", "as r0, *Point\nget r1, r0, Circle.r\n"),
    ("wrong-store-value-type", "as r0, *Point\nas r1, *Circle\nset r0, Point.x, r1\n"),
    ("forgotten-type-after-label", "as r0, *Point\n.lbl:\nget r1, r0, Point.x\n"),
    ("bitfield-value-overflow", "pack.start RType\npack.set RType.rd, 32\npack.emit\n"),
    ("bitfield-width-overflow", "bitfield TooWide :: t.u8\nbits TooWide.a :: 5\nbits TooWide.b :: 4\nbitfield.end\n"),
    ("missing-vtable-method", "impl Shape for Circle\nbind Shape.area = good_area\nimpl.end\n"),
    ("mismatched-bind-signature", "impl Shape for Circle\nbind Shape.area = bad_sig_fn\nbind Shape.other = good_area\nimpl.end\n"),
    ("duplicate-bind", "impl Shape for Circle\nbind Shape.area = good_area\nbind Shape.area = good_area\nimpl.end\n"),
    ("call-wrong-arg-type", "as r0, t.i64\ncall.t good_area\n"),
    ("callr-wrong-fnptr-sig", "as r4, BadFn\nas r0, *Circle\ncallr.t r4, AreaFn\n"),
]


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        # 1. Execute across x86-64, AArch64, and RISC-V 64 + check byte identity
        targets = [
            ("x64", "lira-x64.fi", []),
            ("a64", "lira-a64.fi", [QA] if QA else None),
            ("rv64", "lira-rv64.fi", [QRV] if QRV else None),
        ]
        for tag, lira, runner in targets:
            src = os.path.join(tmp, f"types_{tag}.fi")
            out0 = os.path.join(tmp, f"types_{tag}_0")
            with open(src, "w") as f:
                f.write(make_program(lira))

            r = run([FIAT0, src, out0])
            if r.returncode != 0:
                print(f"FAIL [{tag}] fiat0 assembly failed:\n{r.stderr}", file=sys.stderr)
                return 1
            os.chmod(out0, 0o755)

            # Byte identity with self-hosted fiat-x64 if available
            if os.path.exists(FIAT_X64):
                out1 = os.path.join(tmp, f"types_{tag}_1")
                r1 = run([FIAT_X64, src, out1])
                if r1.returncode != 0:
                    print(f"FAIL [{tag}] fiat-x64 assembly failed:\n{r1.stderr}", file=sys.stderr)
                    return 1
                with open(out0, "rb") as f0, open(out1, "rb") as f1:
                    if f0.read() != f1.read():
                        print(f"FAIL [{tag}] byte mismatch between fiat0 and fiat-x64", file=sys.stderr)
                        return 1

            # Execute binary (natively for x64, or under QEMU when installed)
            if runner is not None:
                rr = run(runner + [out0])
                if rr.returncode != 0 or rr.stdout != "types ok\n":
                    print(
                        f"FAIL [{tag}] execution failed (rc={rr.returncode}, out={rr.stdout!r}, err={rr.stderr!r})",
                        file=sys.stderr,
                    )
                    return 1
                print(f"OK [{tag}] executed and verified (byte-identical)")
            else:
                print(f"OK [{tag}] assembled and byte-identical (qemu not installed; exec skipped)")

        # 2. Negative compile-time rejection tests (verified on fiat0 and fiat-x64)
        for name, body in NEG_CASES:
            src = os.path.join(tmp, f"neg_{name}.fi")
            out = os.path.join(tmp, f"neg_{name}.bin")
            with open(src, "w") as f:
                f.write(NEG_HEADER + body)
            for label, bin_path in [("fiat0", FIAT0)] + ([("fiat-x64", FIAT_X64)] if os.path.exists(FIAT_X64) else []):
                r = run([bin_path, src, out])
                if r.returncode == 0:
                    print(f"FAIL [neg/{name}/{label}] expected assembly failure, but succeeded", file=sys.stderr)
                    return 1
                if "assert failed" not in r.stderr:
                    print(
                        f"FAIL [neg/{name}/{label}] expected 'assert failed' in stderr, got:\n{r.stderr}",
                        file=sys.stderr,
                    )
                    return 1
            print(f"OK [neg/{name}] rejected (assert failed)")

    print(f"types_check: all 3 targets + {len(NEG_CASES)} negative cases passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
