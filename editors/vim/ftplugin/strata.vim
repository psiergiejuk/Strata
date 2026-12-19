" Vim filetype plugin for STRATA (.core)
if exists("b:did_ftplugin")
  finish
endif
let b:did_ftplugin = 1

setlocal commentstring=#\ %s
setlocal expandtab
setlocal shiftwidth=4
setlocal softtabstop=4
setlocal tabstop=4
setlocal makeprg=./strata\ build\ %

let b:undo_ftplugin = "setl cms< et< sw< sts< ts< mp<"
