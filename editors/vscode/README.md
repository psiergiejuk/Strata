# STRATA for Visual Studio Code (`0.9.0`)

Full zero-dependency VSCode extension powered by the native zero-Python **`strata-lsp`** server (no `node_modules`, no npm install needed).

## Features

- **Native LSP (`strata-lsp` `0.9.110`):**
  - Live diagnostics with error codes (`E1001`, `E2001`–`E2008`, plus live `strata-core-level` `E6000`–`E6010` / `E6900`) & typo hints
  - One-click **Quick Fixes** (`did you mean 'X'?`)
  - **Hover** docs (local `fn`/`struct`/`enum`/`type`, all 72 `std.*` modules via `///` comments, built-ins, `@attributes`)
  - **Completion** (triggers: `.` for `std.*` / module members, `@` for contract attributes, local symbols, keywords & built-ins)
  - **Signature Help** (triggers: `(`, `,`) with active parameter tracking
  - **Go to Definition** (same file, local modules, `std/*.core`, `import` paths)
  - **Find References**, **Document Highlights**, **Rename** (with `prepareRename`)
  - **Document Symbols** & **Workspace Symbols**
  - **Document Formatting** (optional `strata.format.onSave`)
  - **Folding Ranges** (`{ ... }`, comment blocks, `import` groups)
  - **Semantic Tokens** (namespaces, types, functions, methods, keywords, `@macros`, strings, numbers, comments)
- **VSCode-Native Tooling:**
  - **Test Explorer** integration (discovers `test "..."` and `gui_test "..."` blocks)
  - **CodeLens** (`▶ Run`, `🧪 Run Test`, `📊 Xray`, `🛡 Verify`)
  - **19 Commands** (Run, Build, Universal SUEF v1, Windows `.exe`, Android ARM64, ESP32-C3, Test/All, Bench, Xray, Verify, Doc, REPL, New Project, Sync, Features, Restart LSP)
  - **Tasks & Problem Matcher** (`$strata`), **27 Snippets**, **Status Bar** quick-actions menu
  - Full **TextMate grammar** (`//`, `///`, `//!`, `#`, `{expr}` string interpolation, all 64 `std.*`, Core 0–8, x86-64/ARM64 registers)

## Install

### Option 1: Install `.vsix`
```bash
# Linux / macOS
./editors/vscode/build_vsix.sh
code --install-extension editors/vscode/strata-lang-0.9.110.vsix
```
```bat
:: Windows (cmd.exe)
editors\vscode\build_vsix.bat
code --install-extension editors\vscode\strata-lang-0.9.110.vsix
```

### Option 2: Dev symlink
```bash
ln -s "$(pwd)/editors/vscode" ~/.vscode/extensions/strata.strata-lang-0.9.110
```

Make sure `build/strata` and `build/strata-lsp` exist (`make bootstrap`), or set `strata.lsp.path` and `strata.cli.path` in VSCode settings.

## Keybindings (inside `.core` files)

| Shortcut | Action |
| --- | --- |
| `Ctrl+F5` / `Cmd+F5` | Run current file |
| `Ctrl+Shift+T` / `Cmd+Shift+T` | Test current file |
| `Ctrl+Shift+B` / `Cmd+Shift+B` | Build current file |
| `Ctrl+Alt+X` / `Cmd+Alt+X` | Xray compiler layers |

## Settings

| Setting | Default | Description |
| --- | --- | --- |
| `strata.lsp.enabled` | `true` | Enable `strata-lsp` |
| `strata.lsp.path` | `""` | Explicit path to `strata-lsp` (auto-detected) |
| `strata.cli.path` | `""` | Explicit path to `strata` CLI (auto-detected) |
| `strata.format.onSave` | `false` | Format `.core` files on save |
| `strata.codeLens.enabled` | `true` | Show Run/Test/Xray/Verify CodeLens |
| `strata.defaultTarget` | `"linux-x86_64"` | Default target for Build command |
| `strata.trace.server` | `"off"` | Log LSP JSON-RPC messages (`"off"` \| `"messages"`) |
