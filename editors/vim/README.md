# Vim / Neovim support for Fiat (`.fi`)

Provides filetype detection (`ftdetect/fiat.vim`), syntax highlighting (`syntax/fiat.vim`), buffer settings & `matchit` pairs (`ftplugin/fiat.vim`), and indentation (`indent/fiat.vim`) for Fiat (`SPEC.md` v0, portable Lira, and `lib/types.fi`).

## Installation

### Auto-load inside the `fiatasm` directory

The repository includes a root [`.exrc`](../../.exrc) that adds `editors/vim` to `runtimepath` automatically whenever you open Vim or Neovim inside `fiatasm`. For security, both editors require opting in once:

- **Vim** (`~/.vimrc`):
  ```vim
  set exrc secure
  ```
- **Neovim >= 0.9** (`~/.config/nvim/init.lua`):
  ```lua
  vim.o.exrc = true
  ```
  (Neovim prompts once to trust `.exrc` via `:trust`, and also detects it when opening files from subdirectories.)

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

## LSP (optional)

Fiat includes an LSP 3.17 server at `tools/fiat_lsp.py` (diagnostics, hover for `@says`/`@from`, go-to-definition). Wire it with your preferred LSP client (`nvim-lspconfig`, `vim-lsp`, `coc.nvim`) using command `python3 /path/to/fiatasm/tools/fiat_lsp.py` for filetype `fiat`.
