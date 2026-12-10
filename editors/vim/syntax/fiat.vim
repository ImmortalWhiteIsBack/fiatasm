" Vim syntax file
" Language: Fiat (SPEC.md v0, portable Lira, lib/types.fi)
" Maintainer: yrashk/fiatasm

if exists("b:current_syntax")
  finish
endif

let s:cpo_save = &cpo
set cpo&vim

" SPEC §2: Case matters; words are [A-Za-z_.][A-Za-z0-9_.]*
syntax case match
syntax iskeyword @,48-57,_,.,192-255

" ---- Comments (SPEC §2) ----
syn keyword fiatTodo contained TODO FIXME XXX NOTE HACK
syn match   fiatComment ";.*$" contains=fiatTodo,@Spell

" ---- Strings & character literals (SPEC §2: no escapes, single line) ----
syn region  fiatString start=+"+ end=+"+ oneline
syn match   fiatChar   "'[^']'"

" ---- Numbers (SPEC §2: decimal, 0x hex, 0b binary, '_' separators) ----
syn match   fiatNumber "\<\d[0-9_]*\>"
syn match   fiatHex    "\<0x[0-9A-Fa-f_]\+\>"
syn match   fiatBin    "\<0b[01_]\+\>"

" ---- Annotations (SPEC §13: line whose first token is @word) ----
syn match   fiatAnnotation "^\s*@[A-Za-z_.][A-Za-z0-9_.]*"

" ---- Labels & local names (SPEC §3) ----
" Local name reference in operands/expressions (e.g. `.loop`, excluding `...`)
syn match   fiatLocalRef   "\(^\|[^A-Za-z0-9_.]\)\zs\.[A-Za-z_][A-Za-z0-9_.]*"
" Local label alone on a line (e.g. `.loop:`) — after fiatLocalRef so label wins
syn match   fiatLocalLabel "^\s*\.[A-Za-z0-9_.]*:\ze\s*\(;.*\)\?$"
" Top-level label alone on a line (e.g. `write_cstr_err:`)
syn match   fiatLabel      "^\s*[A-Za-z_][A-Za-z0-9_.]*:\ze\s*\(;.*\)\?$"

" ---- Core directives & statements (SPEC §§3, 5, 10.2, 12) ----
syn match   fiatInclude    "^\s*\zs\(include\|with\)\>"
syn match   fiatInclude    "^\s*\zsuse\>\ze\s\+\"" nextgroup=fiatUseString skipwhite
syn region  fiatUseString  contained start=+"+ end=+"+ oneline nextgroup=fiatUseAs skipwhite
syn keyword fiatUseAs      contained as

syn keyword fiatDefine     rule let ghost
syn keyword fiatConditional if else end
syn keyword fiatStatement  emit fill org assert next

" ---- Built-in functions (SPEC §§4, 10.2) ----
syn match   fiatBuiltin    "\<\(fits\|len\|file\|arg\|known\|last\|bytes\)\>\ze("

" ---- Special tokens, operators & pattern syntax (SPEC §§2, 4, 5) ----
syn match   fiatOperator   "<<\|>>\|==\|!=\|<=\|>=\|[-+*/%&|^~!<>=]"
syn match   fiatCursor     "\$"
syn match   fiatSpecial    "?"
syn match   fiatEllipsis   "[A-Za-z_.][A-Za-z0-9_.]*\zs\.\.\."
syn match   fiatArrow      "=>"
syn match   fiatArrow      "->"
syn match   fiatTypeSep    "::"
syn match   fiatRatchet    "^\s*|"
syn match   fiatShapeNeg   "^\s*!\(\s\+has\>\)\?"
syn match   fiatClass      "\<[A-Za-z_][A-Za-z0-9_.]*\s*\zs:\s*[A-Za-z_][A-Za-z0-9_.]*\>"

" ---- Portable Lira registers & instructions (SPEC §7) ----
syn keyword fiatRegister   r0 r1 r2 r3 r4 r5 r6
syn keyword fiatRegister   s0 s1 s2 s3 s4 ctx t0 t1

" Common native ISA registers (unambiguous names)
syn keyword fiatRegister   rax rbx rcx rdx rsi rdi rbp rsp rip
syn keyword fiatRegister   r8 r9 r10 r11 r12 r13 r14 r15
syn keyword fiatRegister   eax ebx ecx edx esi edi ebp esp
syn keyword fiatRegister   r8d r9d r10d r11d r12d r13d r14d r15d
syn keyword fiatRegister   r8w r9w r10w r11w r12w r13w r14w r15w
syn keyword fiatRegister   r8b r9b r10b r11b r12b r13b r14b r15b
syn keyword fiatRegister   xmm0 xmm1 xmm2 xmm3 xmm4 xmm5 xmm6 xmm7
syn keyword fiatRegister   xmm8 xmm9 xmm10 xmm11 xmm12 xmm13 xmm14 xmm15
syn keyword fiatRegister   xzr wzr

syn keyword fiatLiraOp     begin return push pop dev c.enter c.leave align
syn keyword fiatLiraOp     set lea mov ld ld4 ld1 st st4 st1
syn keyword fiatLiraOp     add sub and or xor mul div rem shl shr sar
syn keyword fiatLiraOp     jeq jne jlt jle jgt jge jb jae jmp call callr

" ---- High-level assembly (lib/types.fi, docs/TYPES.md) ----
syn keyword fiatTypeDecl   struct struct.end field
syn keyword fiatTypeDecl   init init.end init.set
syn keyword fiatTypeDecl   enum enum.end tag enum.set_unit enum.set enum.tag enum.get
syn keyword fiatTypeDecl   bitfield bitfield.end bits
syn keyword fiatTypeDecl   pack.start pack.set pack.emit pack.into bf.get
syn keyword fiatTypeDecl   sig fn fn.end call.t callr.t
syn keyword fiatTypeDecl   trait trait.end method impl impl.end bind for
syn keyword fiatTypeDecl   vcall vcall.fat lea.vtab
syn keyword fiatTypeDecl   apply reduce
syn keyword fiatTypeDecl   mov.t lea.t set.t get lea.f idx.ptr
syn match   fiatTypeDecl   "^\s*\zsas\>"

syn keyword fiatType       t.void t.bool t.u8 t.i8 t.u16 t.i16 t.u32 t.i32 t.u64 t.i64 t.ptr
syn keyword fiatCombinator op.add op.sub op.mul op.and op.or op.xor op.min op.max

" ---- Default highlight links ----
hi def link fiatComment     Comment
hi def link fiatTodo        Todo
hi def link fiatString      String
hi def link fiatChar        Character
hi def link fiatNumber      Number
hi def link fiatHex         Number
hi def link fiatBin         Number
hi def link fiatAnnotation  PreProc
hi def link fiatLabel       Function
hi def link fiatLocalLabel  Label
hi def link fiatLocalRef    Label
hi def link fiatInclude     Include
hi def link fiatUseString   fiatString
hi def link fiatUseAs       fiatInclude
hi def link fiatDefine      Keyword
hi def link fiatConditional Conditional
hi def link fiatStatement   Statement
hi def link fiatBuiltin     Function
hi def link fiatCursor      Special
hi def link fiatSpecial     Special
hi def link fiatEllipsis    Special
hi def link fiatArrow       Operator
hi def link fiatTypeSep     Delimiter
hi def link fiatRatchet     Conditional
hi def link fiatShapeNeg    Special
hi def link fiatClass       Type
hi def link fiatOperator    Operator
hi def link fiatRegister    Identifier
hi def link fiatLiraOp      Statement
hi def link fiatTypeDecl    Structure
hi def link fiatType        Type
hi def link fiatCombinator  Constant

let b:current_syntax = "fiat"

let &cpo = s:cpo_save
unlet s:cpo_save
