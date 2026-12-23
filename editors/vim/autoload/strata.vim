" Autoload helpers for STRATA Vim/Neovim plugin — v0.9.0

function! strata#find_bin(name, gvar) abort
  if exists(a:gvar) && !empty(get(g:, a:gvar[2:], ''))
    return get(g:, a:gvar[2:], '')
  endif
  let l:root = expand('%:p:h')
  for l:i in range(6)
    for l:rel in ['build/' . a:name, 'bin/' . a:name, a:name]
      let l:cand = l:root . '/' . l:rel
      if executable(l:cand)
        return l:cand
      endif
    endfor
    let l:parent = fnamemodify(l:root, ':h')
    if l:parent ==# l:root
      break
    endif
    let l:root = l:parent
  endfor
  if executable(a:name)
    return a:name
  endif
  return a:name
endfunction

function! strata#cli() abort
  return strata#find_bin('strata', 'g:strata_cli_path')
endfunction

function! strata#lsp() abort
  return strata#find_bin('strata-lsp', 'g:strata_lsp_path')
endfunction

function! strata#root() abort
  let l:dir = expand('%:p:h')
  for l:i in range(8)
    if filereadable(l:dir . '/strata.toml') || isdirectory(l:dir . '/std') || isdirectory(l:dir . '/.git')
      return l:dir
    endif
    let l:parent = fnamemodify(l:dir, ':h')
    if l:parent ==# l:dir
      break
    endif
    let l:dir = l:parent
  endfor
  return expand('%:p:h')
endfunction

function! strata#run_qf(args) abort
  let l:cmd = shellescape(strata#cli()) . ' ' . a:args
  let l:old_mp = &l:makeprg
  try
    let &l:makeprg = l:cmd
    silent make!
    cwindow
  finally
    let &l:makeprg = l:old_mp
  endtry
endfunction

function! strata#run_term(args) abort
  let l:cmd = shellescape(strata#cli()) . ' ' . a:args
  if exists(':terminal') == 2
    if has('nvim')
      execute 'botright split | terminal ' . l:cmd
    else
      execute 'botright terminal ' . l:cmd
    endif
  else
    execute '!' . l:cmd
  endif
endfunction

function! strata#format() abort
  if has('nvim')
    let l:has_lsp = luaeval('(function() local fn = vim.lsp.get_clients or vim.lsp.get_active_clients; return fn ~= nil and #fn({ bufnr = 0 }) > 0 end)()')
    if l:has_lsp
      lua vim.lsp.buf.format({ async = false })
      return
    endif
  endif
  let l:view = winsaveview()
  silent normal! gg=G
  call winrestview(l:view)
endfunction
