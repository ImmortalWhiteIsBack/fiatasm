" Vim filetype plugin for Fiat (.fi)
" Language: Fiat
" Maintainer: yrashk/fiatasm

if exists("b:did_ftplugin")
  finish
endif
let b:did_ftplugin = 1

let s:cpo_save = &cpo
set cpo&vim

setlocal commentstring=;\ %s
setlocal comments=:;
setlocal formatoptions-=t formatoptions+=croql
setlocal expandtab
setlocal shiftwidth=4
setlocal softtabstop=4
setlocal suffixesadd=.fi
setlocal include=^\\s*\\(include\\\|with\\\|use\\)\\s\\+"

let b:undo_ftplugin = "setl cms< com< fo< et< sw< sts< sua< inc<"

if exists("loaded_matchit") && !exists("b:match_words")
  let b:match_ignorecase = 0
  let b:match_words =
        \ '\<rule\>:\<end\>,' .
        \ '\<if\>:\<else\>:\<end\>,' .
        \ '\<struct\>:\<struct\.end\>,' .
        \ '\<init\>:\<init\.end\>,' .
        \ '\<enum\>:\<enum\.end\>,' .
        \ '\<bitfield\>:\<bitfield\.end\>,' .
        \ '\<fn\>:\<fn\.end\>,' .
        \ '\<trait\>:\<trait\.end\>,' .
        \ '\<impl\>:\<impl\.end\>'
  let b:undo_ftplugin .= " | unlet! b:match_words b:match_ignorecase"
endif

let &cpo = s:cpo_save
unlet s:cpo_save
