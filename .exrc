" Auto-load Fiat Vim support from editors/vim when `set exrc` (Vim) or
" `vim.o.exrc = true` (Neovim) is enabled.
let s:fiat_vim = expand('<sfile>:p:h') . '/editors/vim'
if index(split(&runtimepath, ','), s:fiat_vim) < 0
  let &runtimepath = s:fiat_vim . ',' . &runtimepath
  runtime! ftdetect/fiat.vim
  if &filetype ==# '' && expand('%:e') ==# 'fi'
    setfiletype fiat
  endif
endif
unlet s:fiat_vim
