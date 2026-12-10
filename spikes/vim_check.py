#!/usr/bin/env python3
"""Verify editors/vim (ftdetect, syntax, ftplugin, indent) using headless Vim."""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIM_RTP = os.path.join(ROOT, "editors", "vim")

SAMPLE_FI = """\
; header comment TODO check
include "std.fi"
with "opt.fi"
use "x64.fi" as X

@says "demo rule"
@from "SPEC §5"
rule demo d:reg, v
| fits(8, v) => emit 1, 0x1F_00, 0b101_0, 42, 'A', "a;b"
|
    let k : reg = 0
    ghost fl = ?
    if known(fl)
        org $ + 4
        fill 8, 0
        assert last(fl) == 1, "bad"
        next demo d, v
    else
        emit 1, bytes(X)
    end
end

rule
    st [b:reg + o], s:reg
    g... 0, 8
    ! has b
    ld d:reg, [b + o]
=>
    g...
    mov d, s
end

struct Point
    field Point.x :: t.i32
    field Point.p :: t.ptr
struct.end

pack.emit
use r0

entry:
    begin
    set r0, 1
    add s0, ctx
    apply op.add, r0, r1
    jmp .done
.done:
    return
"""


def run_vim_script(vim_cmds):
    with tempfile.NamedTemporaryFile("w", suffix=".vim", delete=False) as tf:
        tf.write("\n".join(vim_cmds) + "\n")
        script = tf.name
    try:
        res = subprocess.run(
            ["vim", "-Nu", "NONE", "--not-a-term", "-es", "-S", script],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return res
    finally:
        os.unlink(script)


def test_syntax_and_ft():
    with tempfile.TemporaryDirectory() as td:
        fi_path = os.path.join(td, "sample.fi")
        out_path = os.path.join(td, "out.json")
        with open(fi_path, "w") as f:
            f.write(SAMPLE_FI)

        # (1-based line, 1-based col, expected_group)
        # Let's compute exact positions from SAMPLE_FI lines.
        lines = SAMPLE_FI.splitlines()

        def pos(needle, occurrence=1):
            seen = 0
            for i, line in enumerate(lines, 1):
                start = 0
                while True:
                    idx = line.find(needle, start)
                    if idx == -1:
                        break
                    seen += 1
                    if seen == occurrence:
                        return i, idx + 1
                    start = idx + 1
            raise KeyError(f"needle not found: {needle!r} (#{occurrence})")

        checks = [
            (*pos("; header"), "fiatComment"),
            (*pos("TODO"), "fiatTodo"),
            (*pos("include"), "fiatInclude"),
            (*pos('"std.fi"'), "fiatString"),
            (*pos("with"), "fiatInclude"),
            (*pos("use \"x64.fi\""), "fiatInclude"),
            (*pos("as X"), "fiatUseAs"),
            (*pos("@says"), "fiatAnnotation"),
            (*pos("@from"), "fiatAnnotation"),
            (*pos("rule demo"), "fiatDefine"),
            (*pos(":reg"), "fiatClass"),
            (*pos("| fits"), "fiatRatchet"),
            (*pos("fits("), "fiatBuiltin"),
            (*pos("=> emit"), "fiatArrow"),
            (*pos("emit 1"), "fiatStatement"),
            (*pos("0x1F_00"), "fiatHex"),
            (*pos("0b101_0"), "fiatBin"),
            (*pos("42"), "fiatNumber"),
            (*pos("'A'"), "fiatChar"),
            (*pos(";b"), "fiatString"),  # ';' inside string must stay fiatString
            (*pos("let k"), "fiatDefine"),
            (*pos("ghost fl"), "fiatDefine"),
            (*pos("?"), "fiatSpecial"),
            (*pos("if known"), "fiatConditional"),
            (*pos("known("), "fiatBuiltin"),
            (*pos("org $"), "fiatStatement"),
            (*pos("$ + 4"), "fiatCursor"),
            (*pos("fill 8"), "fiatStatement"),
            (*pos("assert "), "fiatStatement"),
            (*pos("last("), "fiatBuiltin"),
            (*pos("next demo"), "fiatStatement"),
            (*pos("else"), "fiatConditional"),
            (*pos("bytes("), "fiatBuiltin"),
            (*pos("end"), "fiatConditional"),
            (*pos("..."), "fiatEllipsis"),
            (*pos("! has"), "fiatShapeNeg"),
            (*pos("struct Point"), "fiatTypeDecl"),
            (*pos("field Point"), "fiatTypeDecl"),
            (*pos(":: t.i32"), "fiatTypeSep"),
            (*pos("t.i32"), "fiatType"),
            (*pos("t.ptr"), "fiatType"),
            (*pos("struct.end"), "fiatTypeDecl"),
            (*pos("pack.emit"), "fiatTypeDecl"),  # must NOT match bare `emit`
            (*pos("use r0"), ""),  # `use` without string is NOT a directive
            (*pos("entry:"), "fiatLabel"),
            (*pos("begin"), "fiatLiraOp"),
            (*pos("r0, 1"), "fiatRegister"),
            (*pos("s0, ctx"), "fiatRegister"),
            (*pos("ctx"), "fiatRegister"),
            (*pos("op.add"), "fiatCombinator"),
            (*pos(".done", 1), "fiatLocalRef"),
            (*pos(".done:", 1), "fiatLocalLabel"),
            (*pos("return"), "fiatLiraOp"),
        ]

        queries = []
        for idx, (ln, col, _exp) in enumerate(checks):
            queries.append(
                f"call add(g:res.groups, [ {ln}, {col}, synIDattr(synID({ln}, {col}, 1), 'name') ])"
            )

        cmds = [
            f"set rtp^={VIM_RTP}",
            "filetype plugin indent on",
            "syntax enable",
            f"edit {fi_path}",
            "let g:res = {'ft': &filetype, 'cms': &commentstring, 'errmsg': v:errmsg, 'groups': []}",
            *queries,
            f"call writefile([json_encode(g:res)], '{out_path}')",
            "qall!",
        ]
        run_vim_script(cmds)
        with open(out_path) as f:
            data = json.load(f)

        assert data["errmsg"] == "", f"Vim error: {data['errmsg']}"
        assert data["ft"] == "fiat", f"Expected filetype=fiat, got {data['ft']!r}"
        assert data["cms"] == "; %s", f"Expected commentstring='; %s', got {data['cms']!r}"

        failures = []
        for (ln, col, exp), (_gln, _gcol, got) in zip(checks, data["groups"]):
            if got != exp:
                failures.append(
                    f"line {ln} col {col} ({lines[ln-1]!r}): expected {exp!r}, got {got!r}"
                )
        if failures:
            raise AssertionError("Syntax group mismatches:\n  " + "\n  ".join(failures))


def test_real_files_clean():
    """Open real repo .fi files and verify zero Vim syntax/ftplugin errors."""
    real_files = [
        "src/lex.fi",
        "src/state.fi",
        "lib/x64.fi",
        "lib/types.fi",
        "spikes/forward.fi",
    ]
    with tempfile.TemporaryDirectory() as td:
        out_path = os.path.join(td, "real.json")
        cmds = [
            f"set rtp^={VIM_RTP}",
            "filetype plugin indent on",
            "syntax enable",
            "let g:errs = []",
        ]
        for rel in real_files:
            full = os.path.join(ROOT, rel)
            cmds += [
                "let v:errmsg = ''",
                f"edit {full}",
                "redraw!",
                f"call add(g:errs, ['{rel}', &filetype, v:errmsg])",
            ]
        cmds += [
            f"call writefile([json_encode(g:errs)], '{out_path}')",
            "qall!",
        ]
        run_vim_script(cmds)
        with open(out_path) as f:
            errs = json.load(f)
        for rel, ft, err in errs:
            assert ft == "fiat", f"{rel}: expected filetype=fiat, got {ft!r}"
            assert err == "", f"{rel}: Vim error: {err}"


def test_indent():
    unindented = """\
@from "test"
rule foo x
| x == 0
emit 1, 0
|
if x == 1
emit 1, 1
else
emit 1, 2
end
end

struct Pair
field Pair.a :: t.i64
struct.end

entry:
begin
.loop:
jmp .loop
return
"""
    expected = """\
@from "test"
rule foo x
| x == 0
    emit 1, 0
|
    if x == 1
        emit 1, 1
    else
        emit 1, 2
    end
end

struct Pair
    field Pair.a :: t.i64
struct.end

entry:
    begin
.loop:
    jmp .loop
    return
"""
    with tempfile.TemporaryDirectory() as td:
        fi_path = os.path.join(td, "ind.fi")
        out_path = os.path.join(td, "ind_out.fi")
        with open(fi_path, "w") as f:
            f.write(unindented)
        cmds = [
            f"set rtp^={VIM_RTP}",
            "filetype plugin indent on",
            f"edit {fi_path}",
            "normal! gg=G",
            f"write! {out_path}",
            "qall!",
        ]
        run_vim_script(cmds)
        with open(out_path) as f:
            got = f.read()
        assert got == expected, f"Indent mismatch:\n--- got ---\n{got}--- expected ---\n{expected}"


def test_exrc_autoload():
    """Verify repo-root .exrc autoloads editors/vim when `set exrc secure` is enabled."""
    with tempfile.TemporaryDirectory() as td:
        vimrc = os.path.join(td, ".vimrc")
        with open(vimrc, "w") as f:
            f.write("set nocompatible\nfiletype plugin indent on\nsyntax enable\nset exrc secure\n")
        out_path = os.path.join(td, "exrc.json")
        env = dict(os.environ, HOME=td)
        subprocess.run(
            [
                "vim", "--not-a-term",
                "-c", (
                    "call writefile([json_encode({"
                    "'ft': &filetype, "
                    "'cms': &commentstring, "
                    "'err': v:errmsg, "
                    "'syn': synIDattr(synID(20, 1, 1), 'name')"
                    "})], '" + out_path + "')"
                ),
                "-c", "qall!",
                "src/lex.fi",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        with open(out_path) as f:
            data = json.load(f)
        assert data["err"] == "", f".exrc autoload error: {data['err']}"
        assert data["ft"] == "fiat", f"Expected filetype=fiat via .exrc, got {data['ft']!r}"
        assert data["cms"] == "; %s", f"Expected commentstring='; %s' via .exrc, got {data['cms']!r}"
        assert data["syn"] == "fiatLabel", f"Expected fiatLabel on src/lex.fi:20, got {data['syn']!r}"


def main():
    test_syntax_and_ft()
    test_real_files_clean()
    test_indent()
    test_exrc_autoload()
    print("vim_check: PASS")


if __name__ == "__main__":
    main()
