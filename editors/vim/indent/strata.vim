" Vim indent file for STRATA (.core) — v0.9.0
if exists("b:did_indent")
  finish
endif
let b:did_indent = 1

setlocal indentexpr=GetStrataIndent()
setlocal indentkeys=0{,0},!^F,o,O

let b:undo_indent = "setl indentexpr< indentkeys<"

if exists("*GetStrataIndent")
  finish
endif

function! s:StripStringsComments(line) abort
  let l:out = substitute(a:line, '"\(\\.\|[^"\\]\)*"', '""', 'g')
  let l:out = substitute(l:out, '''\(\\.\|[^''\\]\)''', "''", 'g')
  let l:out = substitute(l:out, '\(//\|#\).*$', '', '')
  return l:out
endfunction

function! GetStrataIndent() abort
  let l:lnum = prevnonblank(v:lnum - 1)
  if l:lnum == 0
    return 0
  endif

  let l:prev_raw = getline(l:lnum)
  let l:cur_raw = getline(v:lnum)
  let l:prev = s:StripStringsComments(l:prev_raw)
  let l:cur = s:StripStringsComments(l:cur_raw)

  let l:ind = indent(l:lnum)
  let l:sw = shiftwidth()

  let l:opens = strlen(substitute(l:prev, '[^{]', '', 'g'))
  let l:closes = strlen(substitute(l:prev, '[^}]', '', 'g'))
  let l:ind += (l:opens - l:closes) * l:sw

  if l:cur =~# '^\s*}'
    let l:ind -= l:sw
  endif

  if l:ind < 0
    return 0
  endif
  return l:ind
endfunction
