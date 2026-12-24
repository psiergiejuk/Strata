" Vim / Neovim syntax file for STRATA (.core) — v0.9.0
if exists("b:current_syntax")
  finish
endif

" Comments & Doc-Comments
syntax keyword strataTodo contained TODO FIXME NOTE SAFETY HACK
syntax match strataDocComment "///.*$" contains=strataTodo,strataDocCode
syntax match strataModComment "//!.*$" contains=strataTodo,strataDocCode
syntax match strataComment "//.*$" contains=strataTodo
syntax match strataComment "#.*$" contains=strataTodo
syntax match strataDocCode contained "`[^`]*`"

" Keywords across Core 0..7 (native lowering Core 5 -> Core 0)
syntax keyword strataKeyword pub fn core1 core2 clobbers extern struct enum type table buf var const import
syntax keyword strataConditional if else match case when guard
syntax keyword strataRepeat loop for in break continue
syntax keyword strataStatement return scope defer
syntax keyword strataTest test gui_test with mock
syntax keyword strataOperatorWord and or not
syntax keyword strataBoolean true false

" Built-ins
syntax keyword strataBuiltin print fmt exit assert
syntax keyword strataBuiltin file_open file_read file_write file_write_buf file_close
syntax keyword strataBuiltin slice_from_raw unwrap_or unwrap_err expect
syntax keyword strataBuiltin thread_spawn thread_join syscall __sys_wx_exec __sys_argv_ptr
syntax keyword strataBuiltin lines split list flist strlist dict

" All 58 std.* module names (after std.)
syntax match strataStdMod "\<std\.\(arena\|atomic\|audio\|bits\|channel\|cli\|codec\|collections\|compress\|crypto\|csv\|datetime\|dev\|dict\|file\|flist\|fmt\|fs\|game\|gfx\|http\|image\|ini\|io\|ipc\|json\|json_scan\|list\|log\|math\|net\|os\|particles\|path\|physics2d\|png\|process\|rand\|re\|sha256\|sort\|spirv\|spkg\|strbuf\|string\|strlist\|sync\|sys\|tensor\|time\|toml\|tween\|ui\|uuid\|vec\|vulkan\|wayland\|xml\)\>"

" Types & Enums
syntax keyword strataType i8 i16 i32 i64 u8 u16 u32 u64 f32 f64 bool SoA AoS
syntax match strataType "\[\]u8"
syntax keyword strataEnumType Option Result Some None Ok Err
syntax match strataUserType "\<[A-Z][A-Za-z0-9_]*\>"

" Contracts & annotations (@no_alloc, @pure, @target, @mutate, ...)
syntax match strataTag "@[a-zA-Z_][a-zA-Z0-9_]*"

" x86-64 and ARM64 registers (for inline core1 blocks)
syntax keyword strataReg rax rbx rcx rdx rsi rdi rbp rsp r8 r9 r10 r11 r12 r13 r14 r15
syntax keyword strataReg eax ebx ecx edx esi edi ebp esp
syntax keyword strataReg xmm0 xmm1 xmm2 xmm3 xmm4 xmm5 xmm6 xmm7
syntax keyword strataReg ymm0 ymm1 ymm2 ymm3 ymm4 ymm5 ymm6 ymm7
syntax keyword strataReg zmm0 zmm1 zmm2 zmm3 zmm4 zmm5 zmm6 zmm7
syntax keyword strataReg x0 x1 x2 x3 x4 x5 x6 x7 x8 x9 x10 x11 x12 x13 x14 x15 x16 x17 x18 x19 x20 x21 x22 x23 x24 x25 x26 x27 x28 x29 x30
syntax keyword strataReg w0 w1 w2 w3 w4 w5 w6 w7 w8 w9 w10 w11 w12 w13 w14 w15 sp lr xzr wzr

" Declarations & Function Calls
syntax match strataFnDecl "\<\(fn\)\s\+\zs[A-Za-z_][A-Za-z0-9_]*\(\.[A-Za-z_][A-Za-z0-9_]*\)\?"
syntax match strataFnCall "\<[a-zA-Z_][a-zA-Z0-9_]*\ze\s*("

" String literals with escapes and {expr} interpolation
syntax match strataEscape contained /\\\([nrt\\"'0]\|x[0-9a-fA-F]\{2}\|u[0-9a-fA-F]\{4}\)/
syntax region strataInterp contained matchgroup=strataInterpDelim start="{\ze\s*[^\" ]" end="}" contains=strataNumber,strataFnCall,strataOperator,strataKeyword,strataOperatorWord
syntax region strataString start=/"/ skip=/\\./ end=/"/ contains=strataEscape,strataInterp
syntax match strataChar /'\\[nrt\\"'0]'/
syntax match strataChar /'[^'\\]'/

" Numeric literals
syntax match strataNumber "\<\d\+\(\.\d\+\([eE][+-]\?\d\+\)\?\)\?\>"
syntax match strataNumber "\<0[xX][0-9a-fA-F_]\+\>"
syntax match strataNumber "\<0[bB][01_]\+\>"

" Operators
syntax match strataOperator "\(->\|=>\|\.\.\|+=\|-=\|\*=\|/=\|%=\|==\|!=\|<=\|>=\|<<\|>>\|[=+\-*/%<>&|^?]\)"

highlight default link strataTodo        Todo
highlight default link strataDocComment  SpecialComment
highlight default link strataModComment  SpecialComment
highlight default link strataDocCode     Constant
highlight default link strataComment     Comment
highlight default link strataKeyword     Keyword
highlight default link strataConditional Conditional
highlight default link strataRepeat      Repeat
highlight default link strataStatement   Statement
highlight default link strataTest        PreProc
highlight default link strataOperatorWord Operator
highlight default link strataBoolean     Boolean
highlight default link strataBuiltin     Function
highlight default link strataStdMod      Include
highlight default link strataType        Type
highlight default link strataEnumType    Constant
highlight default link strataUserType    Type
highlight default link strataTag         PreProc
highlight default link strataReg         Identifier
highlight default link strataFnDecl      Function
highlight default link strataFnCall      Function
highlight default link strataEscape      SpecialChar
highlight default link strataInterpDelim Delimiter
highlight default link strataString      String
highlight default link strataChar        Character
highlight default link strataNumber      Number
highlight default link strataOperator    Operator

let b:current_syntax = "strata"
