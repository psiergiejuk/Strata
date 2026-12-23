# STRATA for Vim 8/9 & Neovim (`0.9.0`)

Full zero-Python editor integration backed by the native **`strata-lsp`** server:
syntax (`//`, `///`, `//!`, `#`, `{expr}` interpolation, all 58 `std.*`, x86-64/ARM64 regs),
smart brace indent, folding, `:compiler strata` quickfix, 12 buffer commands, `<LocalLeader>`
mappings, snippets, and automatic LSP attachment.

## Install

### Neovim (`lazy.nvim`)
```lua
{
  dir = '/path/to/Strata/editors/vim',
  ft = 'strata',
  opts = {
    format_on_save = true, -- optional
  },
}
```
Neovim 0.9+ attaches `strata-lsp` automatically via built-in `vim.lsp.start` (Neovim 0.11+ uses `vim.lsp.config`). **Zero extra LSP plugins required.**

### Vim 8 / Vim 9 (native packages)
```bash
mkdir -p ~/.vim/pack/strata/start
ln -s "$(pwd)/editors/vim" ~/.vim/pack/strata/start/strata
```
If you use **`prabirshrestha/vim-lsp`**, **`yegappan/lsp`**, or **`dense-analysis/ale`**, `plugin/strata_lsp.vim` registers `strata-lsp` automatically.

### `coc.nvim` (`:CocConfig`)
```json
{
  "languageserver": {
    "strata": {
      "command": "/path/to/Strata/build/strata-lsp",
      "args": ["--stdio", "/path/to/Strata/build/strata"],
      "filetypes": ["strata"],
      "rootPatterns": ["strata.toml", ".git"]
    }
  }
}
```

## Commands & Keymaps

| Key | Command | Action |
| --- | --- | --- |
| `<LocalLeader>c` | `:StrataCheck` | Type-check into quickfix (`:copen`) |
| `<LocalLeader>r` | `:StrataRun` | Run in terminal split |
| `<LocalLeader>b` | `:StrataBuild` | Build into quickfix |
| — | `:StrataBuildUniversal` | Build 1-file Linux + Windows SUEF v1 |
| — | `:StrataBuildWindows` | Cross-compile Windows `.exe` |
| `<LocalLeader>t` | `:StrataTest` | Run tests in current file |
| `<LocalLeader>T` | `:StrataTestAll` | Run all workspace tests |
| `<LocalLeader>x` | `:StrataXray` | Inspect compiler layers |
| `<LocalLeader>v` | `:StrataVerify` | Verify W^X & `STRACAP` policy |
| `<LocalLeader>f` | `:StrataFmt` | Format via LSP (fallback: `gg=G`) |
| `<LocalLeader>d` | `:StrataDoc` | Generate Markdown docs |
| `<LocalLeader>p` | `:StrataRepl` | Open native W^X REPL |

Default Neovim LSP mappings (disable with `let g:strata_no_default_lsp_maps = 1`):
`gd` definition · `gr` references · `K` hover · `<C-k>` signature help · `<leader>rn` rename ·
`<leader>ca` quick-fix code action · `<leader>ds` document symbols · `<leader>ws` workspace symbols ·
`<leader>f` format · `[d` / `]d` diagnostics · `<leader>e` diagnostic float.

## Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `g:strata_cli_path` | auto-detected | Path to `strata` CLI |
| `g:strata_lsp_path` | auto-detected | Path to `strata-lsp` binary |
| `g:strata_auto_lsp` | `1` | Auto-attach Neovim LSP on `.core` open |
| `g:strata_no_default_maps` | `0` | Disable `<LocalLeader>` mappings |
| `g:strata_no_default_lsp_maps` | `0` | Disable default Neovim LSP mappings |
