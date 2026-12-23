-- lazy.nvim / packer.nvim entry point for STRATA.
local M = {}

function M.setup(opts)
  opts = opts or {}
  if opts.auto_lsp ~= false then
    require('strata.lsp').setup(opts)
  end
  if opts.format_on_save then
    vim.api.nvim_create_autocmd('BufWritePre', {
      pattern = '*.core',
      callback = function()
        vim.lsp.buf.format({ async = false })
      end,
    })
  end
end

return M
