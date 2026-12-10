# Vim / Neovim support for Fiat (`.fi`)

Provides filetype detection (`ftdetect/fiat.vim`), syntax highlighting (`syntax/fiat.vim`), buffer settings & `matchit` pairs (`ftplugin/fiat.vim`), and indentation (`indent/fiat.vim`) for Fiat (`SPEC.md` v0, portable Lira, and `lib/types.fi`).

## Installation

### Auto-load inside the `fiatasm` directory

The repository includes a root [`.exrc`](../../.exrc) that adds `editors/vim` to `runtimepath` automatically whenever you open Vim or Neovim inside `fiatasm`. For security, both editors require opting in once:

- **Vim** (`~/.vimrc`):
  ```vim
  syntax on
  filetype plugin indent on
  set exrc secure
  ```
  (On macOS, creating `~/.vimrc` disables `defaults.vim`, so `syntax on` and `filetype plugin indent on` must be listed explicitly. Classic Vim only reads `.exrc` from the current working directory; use the package symlink below if you often launch `vim` from subdirectories.)
- **Neovim >= 0.9** (`~/.config/nvim/init.lua`):
  ```lua
  vim.o.exrc = true
  ```
  (Neovim enables syntax/filetype by default, prompts once to trust `.exrc` via `:trust`, and searches parent directories upward from subdirectories.)

### Manual `runtimepath`

Add to `~/.vimrc` or `~/.config/nvim/init.vim`:

```vim
set runtimepath+=/path/to/fiatasm/editors/vim
```

### Vim 8+ / Neovim native packages

```sh
mkdir -p ~/.vim/pack/fiat/start
ln -s /path/to/fiatasm/editors/vim ~/.vim/pack/fiat/start/fiat
```

### `vim-plug`

```vim
Plug 'yrashk/fiatasm', { 'rtp': 'editors/vim' }
```

### `lazy.nvim`

```lua
{
  "yrashk/fiatasm",
  config = function(plugin)
    vim.opt.rtp:append(plugin.dir .. "/editors/vim")
  end,
  ft = "fiat",
}
```

## Verification & troubleshooting

Run from the `fiatasm` root directory to check your Vim setup:

```sh
f=$(mktemp); vim --not-a-term -c 'call writefile(["exrc=" . &exrc, "syntax_on=" . exists("g:syntax_on"), "rtp_fiat=" . (stridx(&rtp,"editors/vim")>=0), "ft=" . &ft, "syn=" . synIDattr(synID(20,1,1),"name"), "err=" . v:errmsg], "'"$f"'")' -c 'qall!' src/lex.fi >/dev/null 2>&1; cat "$f"; rm -f "$f"
```

Expected output:

```text
exrc=1
syntax_on=1
rtp_fiat=1
ft=fiat
syn=fiatLabel
err=
```

- `exrc=0` – add `set exrc secure` to `~/.vimrc` (or install via package/plugin manager).
- `syntax_on=0` – add `syntax on` and `filetype plugin indent on` to `~/.vimrc`.
- `rtp_fiat=0` – launch `vim` from the `fiatasm` root (or install globally).

You can also run the automated test suite with `python3 spikes/vim_check.py`.

## LSP (optional)

Fiat includes an LSP 3.17 server at `tools/fiat_lsp.py` (diagnostics, hover for `@says`/`@from`, go-to-definition). Wire it with your preferred LSP client (`nvim-lspconfig`, `vim-lsp`, `coc.nvim`) using command `python3 /path/to/fiatasm/tools/fiat_lsp.py` for filetype `fiat`.
