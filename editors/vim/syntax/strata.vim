" Vim syntax file for STRATA (.core)
if exists("b:current_syntax")
  finish
endif

" Comments
syntax match strataComment "#.*$"

" Keywords across Core 4 -> Core 1
syntax keyword strataKeyword if else match case loop for in fn var return import table clobbers core1 core2 and or not true false
syntax keyword strataBuiltin exit print syscall ret

" Types and explicit memory layouts
syntax keyword strataType i8 i16 i32 i64 u8 u16 u32 u64 f32 f64 bool Slice Table AoS SoA Result

" Contracts & annotations (@no_alloc, @arch, @readonly, @noalias, ...)
syntax match strataTag "@[a-zA-Z_][a-zA-Z0-9_]*"

" x86-64 registers (for inline core1 blocks)
syntax keyword strataReg rax rbx rcx rdx rsi rdi rbp rsp r8 r9 r10 r11 r12 r13 r14 r15
syntax keyword strataReg eax ebx ecx edx esi edi ebp esp
syntax keyword strataReg xmm0 xmm1 xmm2 xmm3 xmm4 xmm5 xmm6 xmm7

" Literals
syntax region strataString start=/"/ skip=/\\./ end=/"/
syntax match strataNumber "\<\d\+\>"

" Operators
syntax match strataOperator "\(==\|!=\|<=\|>=\|+=\|-=\|\*=\|->\|\.\.\|[=+\-*/<>]\)"

highlight default link strataComment  Comment
highlight default link strataKeyword  Keyword
highlight default link strataBuiltin  Function
highlight default link strataType     Type
highlight default link strataTag      PreProc
highlight default link strataReg      Identifier
highlight default link strataString   String
highlight default link strataNumber   Number
highlight default link strataOperator Operator

let b:current_syntax = "strata"
