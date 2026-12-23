# STRATA Editor Plugins (`0.9.0`)

Both **VSCode** and **Vim/Neovim** share the native zero-Python **`build/strata-lsp`** server (`JSON-RPC 2.0`, 14 LSP capabilities, static W^X ELF64, ~135 KB).

| Feature | VSCode (`editors/vscode/`) | Vim/Neovim (`editors/vim/`) |
| --- | --- | --- |
| Diagnostics + error codes (`E1001`–`E2008`) + hints | Yes (LSP) | Yes (Neovim LSP / `vim-lsp` / `yegappan/lsp` / `ALE` / `:make`) |
| Quick Fix code actions (`did you mean 'X'?`) | Yes | Yes (Neovim LSP / `coc.nvim`) |
| Hover docs (`///`, all 58 `std.*`, `@attrs`, built-ins) | Yes | Yes |
| Completion (`std.`, `mod.`, `@`, local, keywords) | Yes | Yes |
| Signature Help (`(`, `,`) | Yes | Yes |
| Go to Definition (local, `std/*.core`, `import`) | Yes | Yes |
| Find References / Workspace Symbols / Rename | Yes | Yes |
| Document Symbols / Folding / Highlights | Yes | Yes |
| Semantic Tokens (14 token types) | Yes | Yes (Neovim 0.9+) |
| Document Formatting (+ optional format-on-save) | Yes | Yes (`:StrataFmt` / LSP) |
| Syntax (`//`, `///`, `//!`, `#`, `{interp}`, 58 `std.*`) | TextMate | Vim syntax |
| Smart Indenting & Snippets | Yes (27 snippets) | Yes (`indent/strata.vim`, 20 snippets) |
| Run / Build / Universal / Windows / Test / Xray / Verify / REPL | Commands + CodeLens + Test Explorer + Tasks | Commands + `<LocalLeader>` maps + terminal split |

## Quick Setup
- **VSCode:** see [vscode/README.md](vscode/README.md) (`./editors/vscode/build_vsix.sh` → `.vsix`)
- **Vim / Neovim:** see [vim/README.md](vim/README.md)
