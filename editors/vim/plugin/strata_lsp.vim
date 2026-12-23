" Auto-register native `strata-lsp` with popular Vim 8/9 LSP plugins when installed.
if exists('g:loaded_strata_lsp_bridge')
  finish
endif
let g:loaded_strata_lsp_bridge = 1

" 1. prabirshrestha/vim-lsp
if exists('*lsp#register_server')
  augroup strata_vim_lsp
    autocmd!
    autocmd User lsp_setup call lsp#register_server({
      \ 'name': 'strata-lsp',
      \ 'cmd': {server_info->[strata#lsp(), '--stdio', strata#cli()]},
      \ 'allowlist': ['strata'],
      \ })
  augroup END
endif

" 2. yegappan/lsp (Vim 9)
if exists('*LspAddServer')
  call LspAddServer([{
    \ 'name': 'strata-lsp',
    \ 'filetype': ['strata'],
    \ 'path': strata#lsp(),
    \ 'args': ['--stdio', strata#cli()],
    \ }])
endif

" 3. dense-analysis/ale
if exists('g:ale_linters')
  let g:ale_linters = extend(get(g:, 'ale_linters', {}), {
    \ 'strata': ['strata_lsp'],
    \ }, 'keep')
endif
if exists('*ale#linter#Define')
  call ale#linter#Define('strata', {
    \ 'name': 'strata_lsp',
    \ 'lsp': 'stdio',
    \ 'executable': {b -> strata#lsp()},
    \ 'command': {b -> strata#lsp() . ' --stdio ' . strata#cli()},
    \ 'project_root': {b -> strata#root()},
    \ })
endif
