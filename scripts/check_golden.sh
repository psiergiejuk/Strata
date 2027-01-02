#!/bin/sh
# STRATA Golden Rules Gate (zero-Python pure POSIX sh + awk + grep + readelf).
# Enforces non-negotiable architectural, security, hygiene, and anti-monster invariants.
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"

FAIL=0
fail() {
    printf 'GOLDEN FAIL: %s\n' "$1" >&2
    FAIL=1
}
pass() {
    printf '  [OK] %s\n' "$1"
}

echo "=== STRATA Golden Rules Gate ==="

# ---------------------------------------------------------------------------
# G1) Zero Python runtime/fallback in toolchain, Makefile, CI, scripts, std
# ---------------------------------------------------------------------------
PY_HITS="$(
    grep -rnE '(^|[;&|[:space:]])python3?([[:space:]]|$)' \
        Makefile strata scripts/*.sh .github/workflows/*.yml \
        compiler/src/*.core tools/*.core std/*.core 2>/dev/null \
    | grep -vE ':[0-9]+:[[:space:]]*(#|//)' \
    | grep -vE 'scripts/check_golden\.sh:' \
    || true
)"
if [ -n "$PY_HITS" ]; then
    printf '%s\n' "$PY_HITS" >&2
    fail "G1: Python invocation found in runtime/CI/scripts/toolchain"
else
    pass "G1: zero Python invocations in runtime, Makefile, CI, scripts, compiler, tools, std"
fi

# ---------------------------------------------------------------------------
# G2) Zero libc (no PT_INTERP, no PT_DYNAMIC) & Unconditional W^X (no RWE/RWX)
#     on all 14 built toolchain binaries + a fresh default user binary
# ---------------------------------------------------------------------------
BINS="strata stratac strata-exec strata-pack strata-doc strata-mutate strata-fetch strata-pkg strata-debug strata-lsp strata-mcp strata-core-level strata-c67 strata-repl strata-fmt"
BIN_COUNT=0
for b in $BINS; do
    BIN_PATH="$ROOT/build/$b"
    if [ ! -x "$BIN_PATH" ]; then
        fail "G2: missing built binary build/$b (run 'make bootstrap')"
        continue
    fi
    BIN_COUNT=$((BIN_COUNT + 1))
    PH="$(readelf -lW "$BIN_PATH" 2>/dev/null || true)"
    if [ -z "$PH" ]; then
        fail "G2: readelf failed on build/$b"
        continue
    fi
    if printf '%s\n' "$PH" | grep -qE '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]'; then
        fail "G2: build/$b is dynamically linked (PT_INTERP/PT_DYNAMIC forbidden)"
    fi
    if printf '%s\n' "$PH" | grep -qE '^[[:space:]]*LOAD[[:space:]].*[[:space:]]RWE[[:space:]]'; then
        fail "G2: build/$b violates W^X (RWE/RWX PT_LOAD segment found)"
    fi
done
TMPG="$(mktemp -d)"
trap 'rm -rf "$TMPG"' EXIT
"$ROOT/build/strata" build "$ROOT/examples/exit42.core" -o "$TMPG/exit42" >/dev/null 2>&1 || fail "G2: failed to build examples/exit42.core"
if [ -x "$TMPG/exit42" ]; then
    UPH="$(readelf -lW "$TMPG/exit42" 2>/dev/null || true)"
    if printf '%s\n' "$UPH" | grep -qE '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]'; then
        fail "G2: default user binary exit42 is not static zero-libc"
    fi
    if printf '%s\n' "$UPH" | grep -qE '^[[:space:]]*LOAD[[:space:]].*[[:space:]]RWE[[:space:]]'; then
        fail "G2: default user binary exit42 violates W^X"
    fi
fi
if [ "$FAIL" -eq 0 ]; then
    pass "G2: all $BIN_COUNT toolchain binaries + user ELF64 are static zero-libc and strictly W^X"
fi

# ---------------------------------------------------------------------------
# G3) `strata features` JSON matches std/*.core on disk (no drift/dupes)
# ---------------------------------------------------------------------------
FEAT="$("$ROOT/build/strata" features)"
STD_DISK="$(ls -1 "$ROOT"/std/*.core | wc -l | tr -d ' ')"
STD_JSON="$(printf '%s\n' "$FEAT" | grep -cE '"std\.[a-z0-9_]+"' | tr -d ' ')"
if [ "$STD_DISK" != "$STD_JSON" ]; then
    fail "G3: std/*.core count ($STD_DISK) != features stdlib count ($STD_JSON)"
else
    DUP_STD="$(printf '%s\n' "$FEAT" | grep -oE '"std\.[a-z0-9_]+"' | sort | uniq -d || true)"
    if [ -n "$DUP_STD" ]; then
        fail "G3: duplicate stdlib entries in features: $DUP_STD"
    else
        for f in "$ROOT"/std/*.core; do
            m="$(basename "$f" .core)"
            if ! printf '%s\n' "$FEAT" | grep -q "\"std\.$m\""; then
                fail "G3: std/$m.core missing from './strata features'"
            fi
        done
        pass "G3: features JSON matches all $STD_DISK std/*.core modules with 0 duplicates"
    fi
fi
DUP_CMD="$(printf '%s\n' "$FEAT" | awk '/"commands": \[/{flag=1; next} /\]/{flag=0} flag{print}' | grep -oE '"[a-z0-9_-]+"' | sort | uniq -d || true)"
if [ -n "$DUP_CMD" ]; then
    fail "G3: duplicate commands in features JSON: $DUP_CMD"
fi

# ---------------------------------------------------------------------------
# G4) No forbidden implicit heap / C FFI calls in std/*.core
# ---------------------------------------------------------------------------
STD_BAD="$(
    grep -rnE 'extern[[:space:]]+"C"|\bmalloc[[:space:]]*\(|\bfree[[:space:]]*\(' std/*.core 2>/dev/null \
    | grep -vE ':[0-9]+:[[:space:]]*(#|//)' \
    || true
)"
if [ -n "$STD_BAD" ]; then
    printf '%s\n' "$STD_BAD" >&2
    fail "G4: forbidden extern \"C\" / malloc / free found in std/"
else
    pass "G4: std/ is free of extern \"C\", malloc(), and free()"
fi

# ---------------------------------------------------------------------------
# G5) Anti-Monster Ratchet (files & functions cannot silently bloat)
#     New files <= 1500 lines; new functions <= 320 lines.
#     Legacy exceptions are strictly ratcheted (lower them when refactoring).
# ---------------------------------------------------------------------------
awk '
function file_limit(p) {
    # 4900 (było 4800): +100 zapasu na optymalizacje CLI (v0.9.29); plik ma 4680 linii.
    if (p == "tools/strata_cli.core") return 4900
    # 4760 (było 4640): v0.9.29 podnosi ratchet świadomie — priorytetem są optymalizacje (unrolling,
    # inline, szybszy kod) kosztem większego źródła i binarki, patrz komentarz przy G7. Plik ma 4646
    # linii, zapas 114. To nadal NIE zaproszenie do wzrostu bez powodu: przy okazji każdej większej
    # zmiany w tym pliku `parse_buf_decl` i parsing tablic `const` powinny wyjść do osobnego modułu.
    # 4790 (było 4760): v0.9.99 dodaje 14 linii w parse_stmt (E1006 wołanie, guard `assert(`,
    # hook W1001). Sama logika obu strażników siedzi w nowym, małym `39_parse_guards.core`,
    # więc wzrost jest minimalny — a kolejna większa zmiana tutaj nadal powinna wynieść
    # `parse_buf_decl` i parsing tablic `const` do osobnego modułu.
    # 4860 (było 4790): naprawa `defer` (bug zgłoszony przez użytkownika — defer nie
    # wykonywał się bez `return`, na top-levelu ani per iteracja pętli) dokłada emisję
    # deferów w epilogu funkcji, na końcu programu, na końcu ciała pętli i na break/continue
    # (`emit_fn_exit_cleanup`, `emit_defers_since`, stan `g_ldbase`). To ~55 linii i wszystkie
    # należą do tematu „wyjście z zakresu”. Plik ma 4845 linii, zapas 15 — kolejna zmiana
    # tutaj NADAL powinna wynieść emisję deferów/scope-exitów do osobnego modułu
    # (`41_exit_paths.core`) zamiast podnosić limit.
    # v0.9.101: +26 linii na diagnostykę cichych pułapek (E2037/E2040/E2041, duplikat const)
    # 3760 (bylo 4935): v0.9.102 wyniosla parsery pojedynczych rodzajow instrukcji do
    # nowego 41_stmt_parts.core. To jest ten podzial, ktory zapowiadal komentarz przy
    # poprzednich podwyzkach - parse_stmt ma teraz 60 linii i jest czysta dyspozycja.
    # Zapas 38 linii, a kazda kolejna zmiana tutaj powinna dokladac funkcje w 41_*.
    # 3820 (bylo 3760): v0.9.106 - struct-by-value na miejscach wywolania (`emit_call` i
    # `emit_struct_method_call`): rozwijanie argumentu-struktury i konstruktora w pola + E2052.
    # 3860 (było 3820): v0.9.107 — parametr `f: fn(...) -> T` w `parse_fn` + `fn_pfn` dla
    # kontroli sygnatury argumentu + snapshot licznika wskaźników przy wejściu do funkcji.
    if (p == "compiler/src/40_stmt_fn.core") return 3870
    # 1360: parsery instrukcji po wydzieleniu z parse_stmt (1322 linii). Nowy plik, wiec
    # limit jest ciasny od poczatku - kolejne rodzaje instrukcji maja miescic sie w zapasie.
    # 1410 (bylo 1360): v0.9.106 - `assign_svar_copy_rhs` (`q = p` kopiuje pola slot->slot).
    # 1440 (było 1410): v0.9.107 — `s = f()` i `p = f()` dla wskaźników (fat return i sret
    # rozpoznawane po typie `fn(...)`, nie po `fns`).
    if (p == "compiler/src/41_stmt_parts.core") return 1440
    # 3160 (było 3060): +100 zapasu na optymalizacje w ścieżce wyrażeń (v0.9.29).
    # 3060: Core 8 pipeline lowering lives here: rate_class, pipe_step and the parse_expr chain
    # hook, plus tag_clear/g_last_tagged and the per-operator tag resets. v0.9.2 adds the
    # per-value Outcome tag and the @rate class carried by a variable, so "t = fast(v)?" then
    # "t |> slow" still raises E8020. File is 3050 lines.
    # 3270 (było 3160): naprawa `print` na f64 (bug: drukowane były surowe bity IEEE-754,
    # a duże wartości — śmieci z cvttsd2si, np. print(1.0e30) -> -9223372036854775808).
    # Formatter to teraz trzy emitery w tym pliku: emit_f64_fixed_body (część całkowita
    # + ułamek z przyciętymi zerami), emit_f64_sci_body (normalizacja do [1,10) i rząd
    # dziesiętny) oraz emit_print_f64 (nan/inf/zero + wybór formatu po wzorcu bitowym).
    # Plik ma 3256 linii, zapas 14. Kolejna zmiana tutaj powinna wynieść konwersje
    # f64->tekst do własnego modułu (np. `34_f64_format.core`), a nie podnosić limit.
    # v0.9.101: +13 linii na kontrole typów operandów `+`/`-` (E2042) i `find_const_idx_mod`
    # 3430 (bylo 3330): podzial parse_primary - 1388 linii rozbite na 17 funkcji. Kazde
    # wydzielenie kosztuje sygnature, `return` i klamry, wiec plik urosl o ~90 linii, ale
    # najwieksza funkcja w nim to teraz emit_call z 276 liniami. Limity funkcji ponizej
    # pilnuja, zeby zaden z nowych kawalkow nie zaczal rosnac z powrotem.
    # 3470 (było 3430): v0.9.107 — wskaźniki na funkcje: rozpoznanie wywołania pośredniego,
    # adres funkcji w pozycji wartości (`x = add`), sret/fat typ dla wywołania przez wskaźnik.
    if (p == "compiler/src/30_symbols_expr.core") return 3470
    # 1600 (było 1500): std/blocks.core to katalog bloków — 117 bloków plus pomocniki na `[]u8`
    # (§16.5: word_map/word_count/word_pack/word_unpack/word_eq/word_has), które tymi blokami
    # sterują. Wydzielenie ich do osobnego pliku wymagałoby albo zduplikowania logiki znaków,
    # albo 65. modułu `std.*` + zmian w manifeście features. Plik ma 1550 linii.
    if (p == "std/blocks.core") return 1650
    if (p == "tools/strata_pkg.core") return 2760
    # 1600 (było 1550): `tensor_core.softmax` (f64) dostał podział wierszy na wątki
    # (`_sm64_rows_exec`/`_sm64_tramp` + blok jobów) — 41 linii za 1,5–1,8× na CPU.
    # Plik ma 1591 linii, zapas 9. To NIE zaproszenie do wzrostu: przy następnej
    # większej zmianie operacje wierszowe f64 (softmax, mse_loss) powinny wyjść do
    # własnego modułu `std/tensor_row64.core`, tak jak f32 siedzi w `tensor_nn`.
    if (p == "std/tensor_core.core") return 1600
    # 1560: v0.9.101 doksztalcilo 2 linie w `36_loop_opt.core` — peephole nie moze omijac
    # sprawdzania dzielnika w `-g` (inaczej `x / 0` dalej konczylo sie SIGFPE).
    if (p == "compiler/src/36_loop_opt.core") return 1560
    # 1550 (było 1500): zapas dla modułów `std/*` stojących pod sufitem (tensor_core 1495,
    # wayland 1493, image 1477) — v0.9.29.
    # 1600 (było 1550): budowniczy MIR dostał powiązanie HIR z funkcjami
    # (fns.hir_first/hir_last) i testy wielofunkcyjne. Plik ma 1559 linii.
    # 1900 (było 1690/1600/1550): `46_mir.core` dostał w Fazie 6, kroku 28
    # obniżenie nowych wezlow HIR do MIR (`MIR_SLICE_LOAD/STORE/ADDR`,
    # `MIR_STR_ADDR`), zapis do elementu wycinka rozbity na ADDR + STORE (trzy
    # wartosci, a operacja MIR ma tylko `a` i `b`) oraz RESET mapy
    # nazwa->wartosc per funkcja (`g_mir_var_cnt`). Bez resetu parametr `n`
    # w funkcji B rozwiazywal sie do wartosci z funkcji A, wiec prolog B nie
    # ladowal go ze stosu i funkcja czytala 0 - cichy blad. Plik ma 1793 linie.
    if (p == "compiler/src/46_mir.core") return 1900
    # 2000 (było 1550): `std/spirv.core` dostał strukturalny weryfikator modułu
    # (validate_module + tabela słów-ID + 8 kodów błędów). To jest ~160 linii
    # kodu, którego nie da się przetestować na maszynie bez Vulkan ICD, więc
    # walidator jest jedynym sposobem, żeby złapać błąd emittera w CI.
    # Limit podniesiony do 2000, żeby kolejne emiter shaderów (FP16, quant,
    # grafika UI) nie blokowały bramki G5 na każdym kroku. Plik ma 1686 linii.
    if (p == "std/spirv.core") return 2000
    # 1100 (było 717): warstwa TIR dostała `tir_dump` (§8 specyfikacji) i gałąź
    # wyboru jądra GPU w `tir_pick_kernel`. To jest ~190 linii, a kolejne etapy
    # Fazy 5 (hierarchia wykonania GPU, obniżanie kerneli per-target) będą
    # dochodzić tutaj — limit podniesiony z wyprzedzeniem. Plik ma 906 linii.
    # 1300 (było 1100): warstwa TIR dostała obniżanie jądra (Faza 5, item 5) —
    # `tir_ew_opcode`, `tir_kernel_family`, `tir_can_lower`, `tir_kernel_name`.
    # To jest mapowanie węzła grafu na konkretny wpis do runtime
    # (`std/tensor_core.core` `_ewise` / `_ewise_f32`), bez którego `kernel=`
    # w dumpie jest etykietą, a nie decyzją. Plik ma 1227 linii; limit
    # podniesiony z zapasem, bo kolejne etapy Fazy 5 (hierarchia wykonania GPU,
    # obniżenie całego grafu do jednego emitowanego jądra) dochodzą tutaj.
    # 1450 (było 1300): warstwa TIR dostała hierarchię wykonania GPU (Faza 5,
    # item 4) — `tir_gpu_level`, `tir_gpu_level_name` i pola `gpu_levels` /
    # `gpu_min_elems` w opisie celu. Plik ma 1380 linii; limit podniesiony
    # z zapasem, bo to jest ostatni otwarty element Fazy 5 w tym pliku.
    # 1600 (było 1450): hierarchia dostała koszt rozjazdu — `tir_gpu_level_cost`
    # porównuje koszt ekwiwalentny poziomów, zamiast brać najgłębszy, na jaki
    # pozwala urządzenie. Bez tego "im więcej równoległości, tym lepiej" jest
    # falszywe: rozjazd gridu kosztuje stałą kwotę, i dla węzła blisko progu
    # poziom 2 przegrywa z poziomem 1. Dwa testy pokazują, że drogi rozjazd
    # schodzi do poziomu 1, a tani bierze poziom 3. Plik ma 1480 linii.
    # 1900 (było 1600): item 5 Fazy 5 domknięty — obniżenie CAŁYCH łańcuchów do
    # jednego jądra (`tir_lower_graph`, `tir_chain_root`, `tir_chain_len`,
    # `_tir_chain_next`, `tir_passes_saved`, `tir_fused_kernels`,
    # `tir_emit_dump`, tabela `tir_kern` + pięć testów). Do tej pory
    # `tir_kernel_name` mówił, do jakiego wpisu runtime obniża się JEDEN węzeł,
    # a nikt nie sprawdzał, które węzły idą RAZEM w jedno jądro — czyli fuzja
    # była obietnicą w komentarzu, nie mierzalną właściwością. Plik ma 1880
    # linii; limit podniesiony z 1900 do 2000, bo obniżenie całego grafu
    # (item 5: tir_lower_graph + 5 testów) dodało ~76 linii. To jest ostatni
    # otwarty element Fazy 5 w tym pliku i kolejny (emitery kodu per rodzina
    # targetów) będzie dochodzić do tej samej warstwy, nie do nowego modułu.
    if (p == "compiler/src/60_tir.core") return 2000
    # 1620 (było 1550, czyli limit domyślny): `std/tensor_gpu.core` dostał
    # `try_gpu_ewise_into` — parę do `try_gpu_matmul_into`. Do tej pory
    # `should_use_gpu_ewise` było napisane, przetestowane i nie wołane przez
    # nic: próg istniał, ale nikt go nie czytał. Dodanie miejsca wywołania to
    # ~60 linii. Plik ma 1591 linii; limit podniesiony z zapasem, bo kolejne
    # operacje elementwise (softmax, layernorm) będą dochodzić do tej samej
    # ścieżki auto-dispatchu, a nie do nowego modułu.
    # 1800 (było 1620): `std/tensor_gpu.core` dostał stronę runtime hierarchii
    # wykonania GPU — `gpu_hierarchy_levels`, `gpu_setup_cost`,
    # `gpu_pick_level`, `dispatch_gpu_ewise`. Kompilator wybiera poziom per
    # węzeł, ale to runtime zna koszt rozjazdu konkretnego urządzenia
    # (T4 vs llvmpipe), więc ostateczna decyzja o poziomie musi tu być.
    # Plik ma 1718 linii; `_gt_disp` urosło z 32 do 48 B o pole poziomu.
    if (p == "std/tensor_gpu.core") return 1800
    # 1600 (było 1550, czyli limit domyślny): `45_hir.core` dostało naprawę
    # przeciążonego pola `aux`. Łańcuch argumentów wywołania szedł przez `aux`,
    # a u HIR_BINOP to pole trzyma KOD OPERACJI — zamknięcie łańcucha
    # (`aux[last_arg] = -1`) nadpisywało kod i `f(a - b)` przestawał się
    # budować (E7101 przy każdej rekurencji typu `fact(n - 1)`). Łańcuch
    # przeszedł na `next`, do którego `hir_new` już ustawia HIR_NO_OPERAND.
    # Plik ma 1556 linii; limit podniesiony z zapasem, bo komentarz opisujący
    # tę pułapkę jest dłuższy niż sam kod — i to on jest cenną częścią.
    # 1650 (było 1600/1550, czyli limit domyślny): `45_hir.core` dostał
    # w Fazie 6 cztery uzupełnienia pokrycia jezyka - operatory bitowe
    # (`&`, `|`, `^`, `<<`, `>>`), operator unarny (`-x`, `!x`), łańcuchy
    # porównań z `and`/`or` oraz przypisania złożone (`+=`, `-=`, `*=`).
    # Bez nich 2060 odmów na `if` i 2791 na wyrażeniu (`.`/`[`/`&`/`|`)
    # zostawało na poziomie IR.
    # 1900 (było 1810/1650/1600/1550): `45_hir.core` dostał w Fazie 6
    # indeksowanie kolumny tabeli (`_tbl.col[idx]`, `_hir_find_tbl`,
    # `_hir_find_col_off`, `_hir_col_elem`) - odczyt i zapis. Bez tego
    # kazde `_wl_st.v[11]` z std/wayland.core i std/ui.core odmawialo cala
    # funkcje; to byl ostatni duzy blok odmow reason=9.
    # 2110 (było 2050/1900/...): `45_hir.core` dostał wycinek `buf[a..b]`
    # (wezel `HIR_SLICE`) oraz `s.len` (rejestr `hir_slice_var`, ktorego
    # budowniczy `.` szuka po nazwie zrodla). Dodatkowo dwa testy jednostkowe
    # potwierdzajace, ze `..` buduje HIR_SLICE, a bez `..` zostaje HIR_INDEX -
    # bez nich latwo zle obnizyc kazde `_b[i]` do wycinka.
    # 2500 (było 2110/2050/1900/...): `45_hir.core` dostał w Fazie 6, kroku 28
    # indeksowanie wycinka (`HIR_SLICE_INDEX`), pod-wycinek `s[a..b]`
    # (`HIR_SLICE_SUB` + trzeci operand `hir_node.c`), adres literalu stringowego
    # w .rodata (`HIR_STR_ADDR` + `hir_str_rodata`), indeksowanie stalej tablicy
    # bajtow (`const T = [..]`), rejestracje parametrow-slic (`hir_slice_param`)
    # oraz obsluge `for` wewnatrz `if`/`else` (`hir_build_if`). Plik ma 2410 linii.
    # 2600 (było 2500, wcześniej 2110): `match` z galaziami `case` na stalych
    # calkowitych (`hir_build_match` + tabela `hir_match_arm`), obnizany do
    # lancucha HIR_IF - dokladnie tego samego ksztaltu, ktory `hir_build_if`
    # produkuje dla `else if`, wiec backend MIR nie dostaje nowej reprezentacji.
    if (p == "compiler/src/45_hir.core") return 2600
    # 2100 (było 1900, wcześniej 1800/1550): `61_x86_backend.core` dostał obniżanie
    # wbudowanych funkcji kompilatora (`x86_intrinsic_id`,
    # `x86_lower_intrinsic`, `x86_load_arg_rax/rcx/r8`) oraz - w Fazie 6 -
    # materializacje parametrow i starych (`x86_param_index`), zapis wyniku
    # wywolania do slotu i epilog w `MIR_RET`. Bez tych trzech ostatnich
    # sciezka IR emitowala kod, ktory czytal niezainicjalizowane sloty i
    # wychodzil z funkcji przez `ret` bez `mov rsp,rbp; pop rbp` - program
    # skakal pod 0x0 i padal z SIGSEGV przy kazdym wywolaniu. Plik ma 1863
    # linie; limit podniesiony z zapasem, bo kolejne wbudowane funkcje
    # (`__sys_wx_exec`, `__sys_subprocess_run`, `__mem_copy`) beda dochodzic
    # do tej samej warstwy. Dodatkowo: `x86_lower_intrinsic` (11 wbudowanych)
    # i `MIR_COPY` (przypisanie `lhs = rhs`, bez ktorego petle z akumulatorem
    # nie mialy ciala). Plik ma 1919 linii.
    # 2160 (było 2100/1900/1800/1550): `61_x86_backend.core` dostał w Fazie 6
    # obniżanie operatorów bitowych (`MIR_AND/OR/XOR/SHL/SHR`) i unarnych
    # (`MIR_NEG/NOT`) oraz spięcia logiczne (`x86_lower_logic_andor`, które
    # rozróżnia `a & b` od `a and b` po typie wyniku w `lir_op.ty`).
    # Bez tych trzech gałęzi backend zwracał -1, czyli odmawiał CAŁEJ
    # funkcji - a to były 614 odmowy na `return -x` i 131 na `&`.
    # 2240 (było 2210/2160/2100/1900/1800/1550): `61_x86_backend.core` dostał
    # w Fazie 6 obniżanie kolumny tabeli. `aux` < 0 oznacza kolumne
    # (`-1-tid`), a adres ladujemy przez `emit_load_ptr_reg`, bo `ro_off`
    # tabeli jest offsetem w .bss TYLKO gdy `in_bss=1` (sciezka z `link_dl`
    # alokuje slot w .rwdata). Na slepo `lea rcx,[rip+bss]` czytal smieci.
    # 2436 (było 2310/2240/2210/2160/2100/1900/1800/1550): `61_x86_backend.core`
    # dostał obniżanie f64 (MIR_FADD/FSUB/FMUL/FDIV/FCMP w SSE2 — bez tego
    # backend zwracał -1 i KAŻDA funkcja z obliczeniem zmiennoprzecinkowym była
    # odmawiana), `exit()` jako wbudowana 12 (w legacy `exit` jest poleceniem
    # parsera, a nie funkcją — relokacja z tą nazwą dawała E2002, więc każde
    # `exit()` w ciele `if` odmawiało całą funkcję) oraz tryb
    # `g_x86_intr_arg_mode`, który czyta argumenty wbudowanych z vregów zamiast
    # z ramki własnej funkcji. Plik ma 2436 linii; limit podniesiony z zapasem,
    # bo kolejne operacje (`f64_sqrt`, `f64_abs`, `f64_bits`, `f64_from_bits`,
    # `__mem_copy`) dochodzą do tej samej warstwy, nie do nowego modułu.
    # 2810 (było 2750): `61_x86_backend.core` dostał ujednolicenie konwencji
    # wywołań z legacy (`x86_param_count`, `x86_arg_disp`, push argumentów w
    # kolejności rosnącej). IR i legacy używały PRZECIWNYCH kolejności
    # argumentów; każda ścieżka była spojna sama ze sobą, ale na granicy
    # IR->legacy (funkcja odmowiona dostaje kopię legacy) argumenty wychodziły
    # zamienione: `helper(3,4)` zwracało 403 zamiast 304. Plik ma 2789 linii.
    # 2900 (było 2810/2750): `61_x86_backend.core` dostał obsługę tlustych
    # wskaźników - `x86_call_arg_is_slice`/`x86_call_arg_len`, `_x86_is_slice_param_at`,
    # `_x86_is_len_suffix`, oraz fat-aware `x86_param_count`/`x86_param_index`.
    # Wywolujacy pushuje dwa sloty (ptr, len), wywolywany liczy slice jako dwa
    # parametry i czyta `s.len` z slotu o jeden dalej. Plik ma 2870 linii.
    # 3000 (było 2900/2810/2750): `61_x86_backend.core` dostał w Fazie 6, kroku
    # 28 obniżenie indeksowania wycinka (`x86_lower_slice_index`,
    # `x86_lower_slice_store`) oraz adresu literalu stringowego (`MIR_STR_ADDR`
    # -> `lea rax, [rip+off]` z relokacja ro). Obie sciezki sa wlasnymi
    # funkcjami, zeby nie rozdmuchac `x86_lower_op` (limit 340 linii). Plik ma
    # 2946 linii.
    # 3040 (było 3000, wcześniej 2900/2810): `x86_is_builtin_name` rozpoznaje
    # teraz wszystkie wbudowane legacy obnizane SYNTAKTYCZNIE (`Ok`/`Err`/
    # `is_ok`/`unwrap`/`expect`, `file_open`/`file_read`/`file_close`,
    # `thread_spawn`/`thread_join`, agregaty tabel, `not`, `slice_ptr`) - bez
    # tego backend rejestrowal relokacje, ktorych resolver legacy nie potrafi
    # rozwiazac, i CAŁY program padal `E2002`. Plus poprawione zlecenie zapisu
    # do bufora/kolumny (`48 89 14 C1` zamiast `48 89 04 D1`).
    # 3340 (było 3260/3140): `61_x86_backend.core` dostał optymalizacje kodowania x86
    # (bezpośrednie operacje reg-reg `add/sub/imul/and/or/xor/cmp rax, r12..r15`,
    # fuzję `cmp+jcc` `x86_lower_cmp_br`, `x86_load_rcx_slot`, `x86_push_slot`,
    # kompaktowe stałe `x86_mov_rax_imm_opt`, selektywne zapisywanie `r12..r15`
    # `x86_fn_needed_saves`, ramkę per funkcja oraz bezpośredni TCO `x86_lower_tco`).
    if (p == "compiler/src/61_x86_backend.core") return 3340
    # 1600 (było 1550, czyli limit domyślny): `57_ir_pipeline.core` dostał
    # rozpoznanie parametru-slicy (`_irp_slice_param_count`) i odmowę dla funkcji
    # z nim przy wiecej niz jednym parametrze. Sciezka IR nie obsluguje tlustych
    # wskaznikow: wywolujacy przepycha slica jako JEDEN slot, a wywolywany czyta
    # sloty po indeksie parametru, wiec przy dwoch parametrach odczyt trafia w
    # obcy slot i funkcja EMITUJE ZLY KOD bez zadnej diagnozy (sprawdzone:
    # `g(a,b) { return a.len }` dawalo legacy=10, IR=2). Odmowa cofa taka
    # funkcje do kopii legacy, ktora liczy dobrze - to zamiana cichego bledu na
    # widoczna decyzje. Plik ma 1575 linii; pelna obsluga tlustych wskaznikow
    # to osobny krok i nie powinna tu rosnac.
    # 1620 (było 1600): rozpoznanie `match` w przejsciu po tokenach funkcji
    # (galaz `hir_build_match`), ktorego brak sprawial, ze kazda funkcja z
    # `match` odmawiala cala sciezke IR (reason=3).
    if (p == "compiler/src/57_ir_pipeline.core") return 1620
    return 1550
}
function fn_limit(name) {
    # 1550 (było 1465): zapas na optymalizacje emiterów SIMD; funkcja ma 1452 linie.
    if (name == "try_emit_simd_intrinsic") return 1550
    # 1290: the Core 8 tag-state transitions (tag_clear() + the six tag constructors) live here.
    # 1370 (było 1290): 1288 linii przy starym limicie (2 linie zapasu) — v0.9.29 dokłada 80.
    # 1395 -> 40: parse_primary jest teraz rozgalezieniem po rodzaju tokenu - 18 linii.
    # Ratchet trzymamy nisko, bo to wlasnie ta funkcja urosla kiedys do 1388 linii.
    if (name == "parse_primary") return 40
    # 1260 (było 1190): 1158 linii + zapas na optymalizacje rozwijania pętli (v0.9.29).
    # 1270 -> 70: parse_stmt jest teraz dyspozycja po rodzajach instrukcji - 60 linii.
    # Parsery mieszkaja w 41_stmt_parts.core; ratchet trzymamy nisko, zeby nie wrocila
    # do rozmiaru monstrum, tak jak parse_primary.
    if (name == "parse_stmt") return 70
    # 566: std/spirv.core emit_matmul_f32 ma 514 linii + ~10% zapasu.
    if (name == "emit_matmul_f32") return 566
    # 365 (było 340 = domyślny limit): v0.9.107 — `emit_call` ma 358 linii, bo doszły dwie gałęzie
    # wywołania pośredniego (rozpoznanie wskaźnika + kontrola arności względem typu `fn(...)`)
    # i sret liczony także dla wywołania przez wskaźnik. Następny wzrost tego miejsca powinien
    # wyjąć pętlę argumentów do osobnej funkcji, nie podnosić limit dalej.
    if (name == "emit_call") return 365
    # 340 (było 320): `parse_fn` ma 309 linii, `lex_range` 305 — 11 linii zapasu to za mało,
    # żeby cokolwiek zoptymalizować bez fałszywego alarmu (v0.9.29).
    return 340
}
function count_braces(s,   t, o, c) {
    sub(/#.*/, "", s)
    t = s; o = gsub(/\{/, "{", t)
    t = s; c = gsub(/\}/, "}", t)
    return o - c
}
BEGIN { bad = 0 }
FNR == 1 {
    if (prev_file != "") {
        lim = file_limit(prev_file)
        if (prev_lines > lim) {
            printf "GOLDEN FAIL: G5 file bloat: %s has %d lines (ratchet limit %d)\n", prev_file, prev_lines, lim > "/dev/stderr"
            bad = 1
        }
    }
    prev_file = FILENAME
    prev_lines = 0
    in_fn = 0
    depth = 0
    started = 0
}
{
    prev_lines = FNR
    line = $0
    stripped = line
    sub(/^[[:space:]]+/, "", stripped)
    code = line
    sub(/#.*/, "", code)
    if (!in_fn) {
        if (stripped ~ /^(pub[[:space:]]+|core1[[:space:]]+)?fn[[:space:]]+[A-Za-z0-9_.]+\(/ && code !~ /\)[[:space:]]*(->[[:space:]]*[^={]+)?=/) {
            nm = stripped
            sub(/^(pub[[:space:]]+|core1[[:space:]]+)?fn[[:space:]]+/, "", nm)
            sub(/\(.*/, "", nm)
            in_fn = 1
            fn_name = nm
            fn_start = FNR
            depth = count_braces(line)
            started = (code ~ /\{/)
            if (started && depth <= 0) in_fn = 0
        }
    } else {
        if (code ~ /\{/) started = 1
        depth += count_braces(line)
        if (started && depth <= 0) {
            flen = FNR - fn_start + 1
            flim = fn_limit(fn_name)
            if (flen > flim) {
                printf "GOLDEN FAIL: G5 function bloat: %s:%d %s() has %d lines (ratchet limit %d)\n", FILENAME, fn_start, fn_name, flen, flim > "/dev/stderr"
                bad = 1
            }
            in_fn = 0
        }
    }
}
END {
    if (prev_file != "") {
        lim = file_limit(prev_file)
        if (prev_lines > lim) {
            printf "GOLDEN FAIL: G5 file bloat: %s has %d lines (ratchet limit %d)\n", prev_file, prev_lines, lim > "/dev/stderr"
            bad = 1
        }
    }
    exit bad
}
' compiler/src/*.core tools/*.core std/*.core examples/android_ui/*.core || FAIL=1
if [ "$FAIL" -eq 0 ]; then
    pass "G5: all files and functions respect anti-monster ratchet limits"
fi

# ---------------------------------------------------------------------------
# G6) No re-implemented raw byte helpers in tools/ & no stray sdup_report.json
# ---------------------------------------------------------------------------
RAW_DUP="$(grep -rnE '^(pub[[:space:]]+)?fn[[:space:]]+_?(rd8|wr8)[[:space:]]*\(' tools/*.core 2>/dev/null || true)"
if [ -n "$RAW_DUP" ]; then
    printf '%s\n' "$RAW_DUP" >&2
    fail "G6: duplicated _rd8/_wr8 helper in tools/ (use strata_common.rd_u8/wr_u8)"
else
    pass "G6: tools/ reuses strata_common.rd_u8/wr_u8 (no raw _rd8/_wr8 clones)"
fi
if [ -e "$ROOT/sdup_report.json" ]; then
    fail "G6: stray sdup_report.json left in repo root"
fi

# ---------------------------------------------------------------------------
# G7) Binary & asset size budgets
# ---------------------------------------------------------------------------
check_max_kb() {
    f="$1"
    max_kb="$2"
    sz_b="$(wc -c < "$f" | tr -d ' ')"
    sz_kb=$(( (sz_b + 1023) / 1024 ))
    if [ "$sz_kb" -gt "$max_kb" ]; then
        fail "G7: $f is ${sz_kb} KB (budget <= ${max_kb} KB)"
    fi
}
# 612 KB: 608 KB was the round-5 ceiling (+1.1 KB for the __mem_copy emitters), and round 8
# added ~1.2 KB: one target-aware write helper shared by the f64/[]u8 printers, the Windows
# `expect` panic path, honest `win_unsupported()` rejects (file I/O + syscall builtins that
# would otherwise emit a Linux `syscall` into a PE) and the PE32+ `.reloc` section that makes
# DYNAMIC_BASE/HIGH_ENTROPY_VA effective. Kept tight on purpose: bump only with a justification.
# v0.9.1: 630 654 B (616 KB, 87 B headroom) after Core 8 + review fixes; legacy in-memory
# REPL v3 (compiler/src/60_repl.core, 1 502 L) removed -> 588 406 B / 575 KB. The ceiling stays
# at 616 KB on purpose: the next work (silent-wrong-code fixes in 40_stmt_fn) needs room, and a
# ratchet nobody can move is not a ratchet. Bump only with a justification, as before.
# Core 8 (superblocks) on top of 612 KB: the `|>` chain lowering + implicit Outcome-tag
# propagation, `@rate` parsing with the E8020/E8021/E8024 checks, the Buffered/Dropped
# constructors, the tri-state `match` arms, the review fixes (mend stack, tag state machine,
# `fns.ret_tagged`) and `std.blocks`. Measured 630 654 B = 616 KB. Kept tight on purpose.
# v0.9.29 — świadoma zmiana polityki: **szybszy kod > mniejsza binarka**. Poprzednie rundy
# trzymały budżet `stratac` tak ciasno (616 KB przy 604 KB zmierzonych, 2 % zapasu), że każda
# optymalizacja (rozwijanie pętli, inline, szybszy dispatcher) zapalała G7 i zmuszała do wyboru
# „kod albo bramka". Budżet rośnie o 40 KB (616 -> 656 KB) i od teraz obowiązuje **reguła zapasu**:
# budżet musi mieć co najmniej 16 KB nad zmierzonym rozmiarem, inaczej G7 pada i trzeba podnieść
# budżet świadomie (albo zmniejszyć kod). Jedna liczba, jedno miejsce — patrz też `scripts/test.sh`.
# v0.9.100: +16 KB (656 -> 672 KB) na auto-wektoryzator pętli AVX2 (i64 AXPY + stream-sum:
# `matmul` 13.6 -> 8.6 ms, `memory_bw` 17.1 -> 10.8 ms); zapas 29 KB >= 16 KB.
# v0.9.x (win64-iat): +16 KB (672 -> 688 KB). Dynamiczny PE32+ Import Table (`extern "<DLL>" fn`,
# pe_ext_layout/pe_emit_ext, Win64 ABI lowering) + lowering file I/O na KERNEL32
# (CreateFileA/ReadFile/WriteFile/CloseHandle, pętla file_read_to) + parser importów w osobnym
# module 26_ext_imports.core. Zmierzone 678 616 B = 663 KB, zapas 25 KB >= 16 KB.
# Runda 17: 756 -> 768 KB. Sześć poprawek diagnostyki (E2050/E2051/E1040/parse_cond/blok/hint
# importu) zmieściło się po usunięciu 8 martwych funkcji, ale zapas spadł do 0,7 KB — poniżej
# reguły 16 KB. Budżet to nasza wewnętrzna granica (nie kontrakt publiczny), więc podnosimy go
# świadomie: 768 KB daje 13 KB pola na kolejne rundy przy zmierzonym 757 008 B (739 KB).
# Runda 20 (v0.9.107): 768 -> 800 KB. Wskaźniki na funkcje to +20 KB kodu (parsowanie typu
# `fn(...)`, własna tabela relokacji adresów, wywołanie pośrednie z paniką na null, kontrole
# sygnatur, ścieżka arm64 odmawiająca jawnie). Zmierzone 776 208 B = 759 KB, zapas 41 KB.
# Faza 2 migracji Hardware-First (arena/1d8641da-strata): 800 -> 1024 KB (1 MB). Świadoma
# rezerwa na okres, w którym kompilator realnie rośnie: weryfikator MIR/LIR (48_verify.core) +
# tabele IR + konstrukcja HIR/MIR/LIR. Rozmiar binarki jest tymczasowo odłożony (nie jest
# celem), więc limit podniesiony do 1 MB, żeby bramka G7 nie blokowała prac nad IR.
# Runda GPU (arena/1d8641da-strata): 1024 -> 2048 KB (2 MB). Świadoma decyzja: weryfikator
# SPIR-V w `std/spirv.core` (~160 linii) i warstwa TIR w `60_tir.core` (~190 linii) rosną,
# a kompilator sam siebie kompiluje, więc każdy dodany kod mnoży się w binarce. Zmniejszanie
# rozmiaru jest odłożone do momentu, gdy drzewo będzie stabilne — wtedy redukcja robi się
# na jednym obrazie, nie na każdym kroku. Do tego czasu limit 2 MB pilnuje, żeby bramka
# nie blokowała pracy nad GPU, a rezerwa 16 KB nadal łapie przypadkowy wzrost.
G7_STRATAC_KB=2048
G7_STRATA_KB=368
G7_STRATA_PKG_KB=344
G7_RESERVE_KB=16
check_max_kb "$ROOT/build/stratac" "$G7_STRATAC_KB"
check_max_kb "$ROOT/build/strata" "$G7_STRATA_KB"
check_max_kb "$ROOT/build/strata-pkg" "$G7_STRATA_PKG_KB"
if [ -f "$ROOT/docs/assets/logo.png" ]; then
    check_max_kb "$ROOT/docs/assets/logo.png" 150
fi
# Reguła zapasu: budżet bez rezerwy to budżet, który pęknie przy następnej optymalizacji.
if [ -f "$ROOT/build/stratac" ]; then
    SA_B="$(wc -c < "$ROOT/build/stratac" | tr -d ' ')"
    SA_KB=$(( (SA_B + 1023) / 1024 ))
    SA_HEAD=$(( G7_STRATAC_KB - SA_KB ))
    if [ "$SA_HEAD" -lt "$G7_RESERVE_KB" ]; then
        fail "G7: stratac ma ${SA_KB} KB przy budżecie ${G7_STRATAC_KB} KB (zapas ${SA_HEAD} KB < ${G7_RESERVE_KB} KB) — podnieś budżet świadomie albo zmniejsz kod"
    fi
fi
if [ "$FAIL" -eq 0 ]; then
    pass "G7: size budgets respected (stratac ${SA_KB}K/${G7_STRATAC_KB}K, zapas ${SA_HEAD}K >= ${G7_RESERVE_KB}K; strata<=${G7_STRATA_KB}K, strata-pkg<=${G7_STRATA_PKG_KB}K, logo<=150K)"
fi

# ---------------------------------------------------------------------------
# G8) Doc internal link check (docs/*.md referenced from README.md & AGENTS.md)
# ---------------------------------------------------------------------------
for doc in $(grep -ohE 'docs/[A-Za-z0-9_/-]+\.md' README.md AGENTS.md 2>/dev/null | sort -u); do
    if [ ! -f "$ROOT/$doc" ]; then
        fail "G8: broken doc link '$doc' in README.md/AGENTS.md"
    fi
done
if [ "$FAIL" -eq 0 ]; then
    pass "G8: all docs/*.md links in README.md and AGENTS.md resolve"
fi

# ---------------------------------------------------------------------------
# G9) Release coverage: every binary `make bootstrap` produces must be packaged by
# .github/workflows/release.yml (it shipped 9 of 14 before round 8: strata-c67,
# strata-core-level, strata-lsp, strata-mcp and strata-repl never reached a release).
# ---------------------------------------------------------------------------
REL_YML="$ROOT/.github/workflows/release.yml"
if [ -f "$REL_YML" ]; then
    g9_bad=0
    for b in $(grep -oE 'build/strata[a-z0-9-]*' "$ROOT/Makefile" | sed 's|build/||' | sort -u); do
        case "$b" in
            strata-lsp|strata-mcp) ;;   # adapters, shipped as build/* only
        esac
        if [ ! -f "$ROOT/build/$b" ]; then continue; fi
        # must be in the packaging loop *and* in the published asset list
        loop_ok=0; asset_ok=0
        if grep -E "^ *for b in .*" "$REL_YML" | grep -qE "(^| )${b}( |;|$)"; then loop_ok=1; fi
        if grep -qxE " *dist/release/${b}-linux-x86_64" "$REL_YML"; then asset_ok=1; fi
        if [ "$loop_ok" -eq 0 ] || [ "$asset_ok" -eq 0 ]; then
            fail "G9: $b is built but not packaged in release.yml"
            g9_bad=1
        fi
    done
    if [ "$g9_bad" -eq 0 ]; then
        pass "G9: every built binary is packaged by release.yml"
    fi
fi

# ---------------------------------------------------------------------------
# G10) The README's external baselines exist in benchmark_log.jsonl
# ---------------------------------------------------------------------------
#
# README.md claims that the PyTorch and TensorFlow columns in its T4 table are
# "also recorded in benchmark_log.jsonl" as backend="torch" and backend="tf".
# That claim was added in 91dde7d together with the machinery to make it true
# (emit_rb in compare_external.py, the import path in bench_real.sh) - but the
# data itself was never imported, so the log had ZERO torch/tf rows while the
# README said they were there. Nothing caught it: check_golden checks sizes and
# ratchets, docs_doctor checks counts and links, and neither reads the log.
#
# The point of this gate is not to police the README. It is that a comparison
# which exists only in a README cannot be re-run, checked or refuted - and a
# claim that it can be is worse than no claim, because it invites trust in a
# number that has no record behind it.
#
# The rule is narrow on purpose: if the README says a backend is in the log, the
# log must contain at least one row of it. It does not check that the numbers
# match the table, which would be too brittle for a document that is updated by
# hand from a real run.
if [ -f "$ROOT/benchmark_log.jsonl" ] && [ -f "$ROOT/README.md" ]; then
    for ext_backend in torch tf llama; do
        # The README spells these inside backticks with an escaped quote -
        # `backend:\"torch\"` - so the pattern tolerates both the backslash and
        # the backtick. Two earlier versions of this pattern matched nothing in
        # the README while the claim was plainly there, which is exactly the kind
        # of silent pass this gate exists to prevent; the pattern is now checked
        # by running the gate, not by reading it.
        if grep -q "backend.*$ext_backend" "$ROOT/README.md" 2>/dev/null; then
            if grep -q "\"backend\":\"$ext_backend\"" "$ROOT/benchmark_log.jsonl" 2>/dev/null; then
                pass "G10: README names backend=$ext_backend and benchmark_log.jsonl has rows for it"
            else
                fail "G10: README claims backend=\"$ext_backend\" rows are in benchmark_log.jsonl, but the log has none - import them with ./scripts/bench_real.sh --import"
            fi
        fi
    done
fi

if [ "$FAIL" -ne 0 ]; then
    echo "=== GOLDEN RULES FAILED ===" >&2
    exit 1
fi
echo "=== GOLDEN RULES PASSED (10/10) ==="
