" Vim compiler file for STRATA (.core) — v0.9.0
if exists("current_compiler")
  finish
endif
let current_compiler = "strata"

if exists(":CompilerSet") != 2
  command -nargs=* CompilerSet setlocal <args>
endif

let s:strata = get(g:, 'strata_cli_path', './strata')
if !executable(s:strata)
  let s:strata = executable('build/strata') ? './build/strata' : (executable('strata') ? 'strata' : './strata')
endif

execute 'CompilerSet makeprg=' . escape(s:strata, ' ') . '\ check\ %'
CompilerSet errorformat=%f:%l:%c:\ error\ [E%n]:\ %m,%f:%l:%c:\ %tarning:\ %m,%f:%l:%c:\ %m,%-G%.%#
