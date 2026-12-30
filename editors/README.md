# STRATA Editor Plugins (`0.9.0`)

Both **VSCode** and **Vim/Neovim** share the native zero-Python **`build/strata-lsp`** server (`JSON-RPC 2.0`, 14 LSP capabilities, static W^X ELF64, ~135 KB).

| Feature | VSCode (`editors/vscode/`) | Vim/Neovim (`editors/vim/`) |
| --- | --- | --- |
| Diagnostics + error codes (`E1001`–`E2008`) + hints | Yes (LSP) | Yes (Neovim LSP / `vim-lsp` / `yegappan/lsp` / `ALE` / `:make`) |
| Quick Fix code actions (`did you mean 'X'?`) | Yes | Yes (Neovim LSP / `coc.nvim`) |
| Hover docs (`///`, all 64 `std.*`, `@attrs`, built-ins) | Yes | Yes |
| Completion (`std.`, `mod.`, `@`, local, keywords) | Yes | Yes |
| Signature Help (`(`, `,`) | Yes | Yes |
| Go to Definition (local, `std/*.core`, `import`) | Yes | Yes |
| Find References / Workspace Symbols / Rename | Yes | Yes |
| Document Symbols / Folding / Highlights | Yes | Yes |
| Semantic Tokens (14 token types) | Yes | Yes (Neovim 0.9+) |
| Document Formatting (+ optional format-on-save) | Yes | Yes (`:StrataFmt` / LSP) |
| Syntax (`//`, `///`, `//!`, `#`, `{interp}`, 64 `std.*`) | TextMate | Vim syntax |
| Smart Indenting & Snippets | Yes (27 snippets) | Yes (`indent/strata.vim`, 20 snippets) |
| Run / Build / Universal / Windows / Test / Xray / Verify / REPL | Commands + CodeLens + Test Explorer + Tasks | Commands + `<LocalLeader>` maps + terminal split |

## Quick Setup
- **VSCode:** see [vscode/README.md](vscode/README.md) (`./editors/vscode/build_vsix.sh` or `editors\vscode\build_vsix.bat` → `.vsix`)
- **Vim / Neovim:** see [vim/README.md](vim/README.md)

## Remote-SSH Development

The entire STRATA toolchain (`strata`, `stratac`, `strata-c67`, `strata-core-level`, `strata-debug`, `strata-lsp`, `strata-mcp`, `strata dev`, `strata repl`) is pure terminal / `stdio` with zero `DISPLAY`/`WAYLAND` dependencies:

- **VS Code Remote-SSH:** `editors/vscode/package.json` sets `"extensionKind": ["workspace"]`, so the extension and `build/strata-lsp` (`JSON-RPC 2.0` over `stdio`) run directly on the remote host.
- **Vim / Neovim over SSH:** works out of the box inside `ssh` / `tmux` using `editors/vim/` + `build/strata-lsp`.
- **Remote MCP for AI agents:** run `strata-mcp` over SSH `stdio`:
  ```sh
  ssh user@host '/path/to/Strata/build/strata-mcp /path/to/Strata/build/strata'
  ```
- **Git dependencies over SSH:** both `ssh://git@host/org/repo.git` and SCP-style `git@host:org/repo.git` are accepted by `strata-fetch` and `strata-pkg` (forward your agent with `ssh -A` or keep a key on the remote host).
- **GUI & GPU limits over plain SSH:** `std.wayland` / `std.gfx` / `strata test --tag gui` require a Wayland/X11 session (e.g. `waypipe` or `ssh -X`); headless `--vulkan` compute works on a remote GPU without a display if `libvulkan.so.1` is installed.
