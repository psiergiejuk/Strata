-- Native zero-plugin Neovim LSP adapter for STRATA (`strata-lsp` 0.9.0).
-- Supports Neovim 0.9+ (`vim.lsp.start`) and Neovim 0.11+ (`vim.lsp.config`).

local M = {}

local function resolve_cmd(opts)
  opts = opts or {}
  local lsp = opts.lsp_path or vim.g.strata_lsp_path
  if not lsp or lsp == '' then
    lsp = vim.fn['strata#lsp']()
  end
  local cli = opts.cli_path or vim.g.strata_cli_path
  if not cli or cli == '' then
    cli = vim.fn['strata#cli']()
  end
  local cmd = { lsp, '--stdio' }
  if cli and cli ~= '' and vim.fn.executable(cli) == 1 then
    table.insert(cmd, cli)
  end
  return cmd
end

local function on_attach(_, bufnr)
  if vim.g.strata_no_default_lsp_maps == 1 then
    return
  end
  local map = function(mode, lhs, rhs, desc)
    vim.keymap.set(mode, lhs, rhs, { buffer = bufnr, silent = true, desc = 'STRATA: ' .. desc })
  end
  map('n', 'gd', vim.lsp.buf.definition, 'Go to definition')
  map('n', 'gr', vim.lsp.buf.references, 'Find references')
  map('n', 'K', vim.lsp.buf.hover, 'Hover documentation')
  map('n', '<C-k>', vim.lsp.buf.signature_help, 'Signature help')
  map('i', '<C-k>', vim.lsp.buf.signature_help, 'Signature help')
  map('n', '<leader>rn', vim.lsp.buf.rename, 'Rename symbol')
  map('n', '<leader>ca', vim.lsp.buf.code_action, 'Code action / Quick fix')
  map('n', '<leader>ds', vim.lsp.buf.document_symbol, 'Document symbols')
  map('n', '<leader>ws', vim.lsp.buf.workspace_symbol, 'Workspace symbols')
  map('n', '<leader>f', function() vim.lsp.buf.format({ async = false }) end, 'Format buffer')
  map('n', '[d', vim.diagnostic.goto_prev, 'Previous diagnostic')
  map('n', ']d', vim.diagnostic.goto_next, 'Next diagnostic')
  map('n', '<leader>e', vim.diagnostic.open_float, 'Diagnostic details')
end

function M.attach(opts)
  local root = (opts and opts.root_dir) or vim.fn['strata#root']()
  local cmd = resolve_cmd(opts)
  if vim.fn.executable(cmd[1]) ~= 1 then
    return nil
  end
  return vim.lsp.start({
    name = 'strata-lsp',
    cmd = cmd,
    root_dir = root,
    on_attach = (opts and opts.on_attach) or on_attach,
    capabilities = (opts and opts.capabilities) or vim.lsp.protocol.make_client_capabilities(),
  })
end

function M.setup(opts)
  opts = opts or {}
  -- Neovim 0.11+ declarative config if available
  if vim.lsp and vim.lsp.config and vim.lsp.enable then
    vim.lsp.config('strata_ls', {
      cmd = resolve_cmd(opts),
      filetypes = { 'strata' },
      root_markers = { 'strata.toml', 'Makefile', '.git' },
      on_attach = opts.on_attach or on_attach,
    })
    vim.lsp.enable('strata_ls')
    return
  end
  vim.api.nvim_create_autocmd('FileType', {
    pattern = 'strata',
    callback = function() M.attach(opts) end,
  })
end

return M
