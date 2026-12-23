" Vim / Neovim filetype plugin for STRATA (.core) — v0.9.0
if exists("b:did_ftplugin")
  finish
endif
let b:did_ftplugin = 1

setlocal commentstring=//\ %s
setlocal comments=:///,://!,://,:#
setlocal formatoptions-=t formatoptions+=croql
setlocal expandtab
setlocal shiftwidth=4
setlocal softtabstop=4
setlocal tabstop=4
setlocal suffixesadd=.core
setlocal foldmethod=syntax
setlocal foldlevelstart=99
compiler strata

command! -buffer StrataCheck          call strata#run_qf('check ' . shellescape(expand('%')))
command! -buffer StrataRun            call strata#run_term('run ' . shellescape(expand('%')))
command! -buffer StrataBuild          call strata#run_qf('build ' . shellescape(expand('%')))
command! -buffer StrataBuildUniversal call strata#run_qf('build --target universal-x86_64 ' . shellescape(expand('%')))
command! -buffer StrataBuildWindows   call strata#run_qf('build --target windows-x86_64 ' . shellescape(expand('%')))
command! -buffer StrataTest           call strata#run_term('test ' . shellescape(expand('%')))
command! -buffer StrataTestAll        call strata#run_term('test --all')
command! -buffer StrataBench          call strata#run_term('bench ' . shellescape(expand('%')))
command! -buffer StrataXray           call strata#run_term('xray ' . shellescape(expand('%')))
command! -buffer StrataVerify         call strata#run_term('verify ' . shellescape(expand('%')))
command! -buffer StrataDoc            call strata#run_term('doc ' . shellescape(expand('%')))
command! -buffer StrataRepl           call strata#run_term('repl')
command! -buffer StrataFmt            call strata#format()

if !get(g:, 'strata_no_default_maps', 0)
  nnoremap <buffer> <LocalLeader>c :StrataCheck<CR>
  nnoremap <buffer> <LocalLeader>r :StrataRun<CR>
  nnoremap <buffer> <LocalLeader>b :StrataBuild<CR>
  nnoremap <buffer> <LocalLeader>t :StrataTest<CR>
  nnoremap <buffer> <LocalLeader>T :StrataTestAll<CR>
  nnoremap <buffer> <LocalLeader>x :StrataXray<CR>
  nnoremap <buffer> <LocalLeader>v :StrataVerify<CR>
  nnoremap <buffer> <LocalLeader>f :StrataFmt<CR>
  nnoremap <buffer> <LocalLeader>d :StrataDoc<CR>
  nnoremap <buffer> <LocalLeader>p :StrataRepl<CR>
endif

" Auto-attach built-in Neovim LSP client (zero extra plugins needed in Neovim 0.9+)
if has('nvim') && get(g:, 'strata_auto_lsp', 1)
  lua pcall(function() require('strata.lsp').attach() end)
endif

let b:undo_ftplugin = "setl cms< com< fo< et< sw< sts< ts< sua< fdm< fls< mp<"
