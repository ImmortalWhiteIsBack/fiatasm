" Vim indent file for Fiat (.fi)
" Language: Fiat
" Maintainer: yrashk/fiatasm

if exists("b:did_indent")
  finish
endif
let b:did_indent = 1

setlocal indentexpr=GetFiatIndent(v:lnum)
setlocal indentkeys=o,O,0=else,0=end,0=struct.end,0=init.end,0=enum.end,0=bitfield.end,0=fn.end,0=trait.end,0=impl.end,0\|,0=>,:

let b:undo_indent = "setl inde< indk<"

if exists("*GetFiatIndent")
  finish
endif

let s:cpo_save = &cpo
set cpo&vim

function! s:strip_comment(line) abort
  " Remove trailing ';' comment outside double-quoted strings.
  let l:in_str = 0
  let l:i = 0
  let l:n = strlen(a:line)
  while l:i < l:n
    let l:c = a:line[l:i]
    if l:c ==# '"'
      let l:in_str = !l:in_str
    elseif l:c ==# ';' && !l:in_str
      return substitute(strpart(a:line, 0, l:i), '\s\+$', '', '')
    endif
    let l:i += 1
  endwhile
  return substitute(a:line, '\s\+$', '', '')
endfunction

function! GetFiatIndent(lnum) abort
  let l:cur = s:strip_comment(getline(a:lnum))

  " Labels (global or local) and annotations sit at column 0.
  if l:cur =~# '^\s*[A-Za-z_.][A-Za-z0-9_.]*:$'
    return 0
  endif
  if l:cur =~# '^\s*@[A-Za-z_.][A-Za-z0-9_.]*'
    return 0
  endif

  " Rule ratchet arms (`|`) and shape arrows (`=>`) sit at column 0.
  if l:cur =~# '^\s*|' || l:cur =~# '^\s*=>'
    return 0
  endif

  let l:plnum = prevnonblank(a:lnum - 1)
  if l:plnum == 0
    return 0
  endif

  " Skip pure comment or annotation lines when finding indent context.
  while l:plnum > 0
    let l:prev = s:strip_comment(getline(l:plnum))
    if l:prev !=# '' && l:prev !~# '^\s*@[A-Za-z_.][A-Za-z0-9_.]*'
      break
    endif
    let l:plnum = prevnonblank(l:plnum - 1)
  endwhile
  if l:plnum == 0
    return 0
  endif

  let l:ind = indent(l:plnum)
  let l:sw = shiftwidth()

  " Lines that open an indented block.
  if l:prev =~# '^\s*rule\>' && l:prev !~# '=>'
    let l:ind += l:sw
  elseif l:prev =~# '^\s*|' && l:prev !~# '=>'
    let l:ind += l:sw
  elseif l:prev =~# '^\s*=>'
    let l:ind += l:sw
  elseif l:prev =~# '^\s*\(if\|else\|struct\|init\|enum\|bitfield\|fn\|trait\|impl\)\>'
    let l:ind += l:sw
  elseif l:prev =~# '^\s*[A-Za-z_.][A-Za-z0-9_.]*:$'
    let l:ind += l:sw
  endif

  " Lines that close an indented block.
  if l:cur =~# '^\s*\(else\|end\|struct\.end\|init\.end\|enum\.end\|bitfield\.end\|fn\.end\|trait\.end\|impl\.end\)\>'
    let l:ind -= l:sw
  endif

  return l:ind < 0 ? 0 : l:ind
endfunction

let &cpo = s:cpo_save
unlet s:cpo_save
