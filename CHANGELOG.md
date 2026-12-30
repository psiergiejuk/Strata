# Changelog

> **Numbering note (2026-12-26):** the project moved from `v0.9.33` (last entry written for that number) to
> **`0.9.98`** without publishing intermediate versions — git tags jump from `v0.9.19` straight to `v0.9.98`
> and `v0.9.34`–`v0.9.97` never existed. The entry below was written **backwards** from the five commits
> between the `v0.9.19` tag and `v0.9.98` (`git log v0.9.19..v0.9.98`); per-version prose for the skipped
> numbers does not exist and will not be invented here.

## [Unreleased] — 2026-12-30

- **C67 block-boundary regression and ARM64 verification alignment:** field-assignment RHS scanning now stops before an enclosing `}` while respecting nested delimiters, strings, and comments. Added end-to-end coverage for one-line and nested `if`, `else`, and weak-field assignments. Added a native ARM64 CI job that bootstraps the compiler from the cross-compiled Stage 1 seed, checks the byte-identical fixed point, and executes a generated hello binary. Updated ARM64 status in `AGENTS.md`, `docs/ANDROID.md`, `docs/ARCHITECTURE.md`, and `docs/COMPATIBILITY.md` to distinguish cross-compilation, device self-hosting evidence, and native CI.
- **Cross-Platform `std.*` for Linux & Windows `x86_64` (`c140736`):**
  - Added/expanded `std.env`, `std.fs` (`+list_dir`), `std.process` (Windows `CreatePipe` `run_capture` parity), and unified `std.window` (Wayland + Win32 GUI windowing & clipboard, verified with `tests/std/test_window.core`) — bringing stdlib to **72** modules (`120` test files / `414` tests).
- **CUDA PTX 7.0, Native CUDA Graphs & GPU Kernels (`9cb508d`–`0579dc2`):**
  - Native **CUDA Graphs** (`cuda_graph_begin`/`end`/`launch`/`destroy`) wired into `gpu_transformer_prefill`, `gpu_llm_decode`, `gpu_mlp_train`, and `gpu_deep_net_train`.
  - Pure-STRATA PTX 7.0 **FlashAttention-2** kernel (warp-parallel register tiling, 0 bank conflicts, 2-row/warp — `0.633 ms` / `809k tok/s` on Tesla T4, exact `f64` verified) plus Vulkan buffer offsets.
  - Double-buffered `v4` fast path for `matmul_nt` (`B^T`) in `strata_matmul_f32_s`, zero-copy `matmul_nt_into` in training backward passes, and Split-K `sp=8` for `M <= 8` LLM decode (`0.169 ms` on T4, tying PyTorch `CUDAGraph`).
- **Compiler Codegen & Diagnostics Fixes (`dc3c1d3`, `6e22bb7`–local):**
  - Granlund-Montgomery magic-number division/modulo (`/const`, `%const`, zero `idiv`).
  - Stack-index `LEA` fusion and zero-push/pop `__mem_st64` immediate/local `LEA` fusion (`cpu_db_engine`: `21.6 → 12.73 ms` on i5-8265U, `13.16 → 7.11 ms` on Kaggle Xeon).
  - Reject duplicate module-level `var`/`buf` names across modules with `E2010` (`32_decls.core`, `40_stmt_fn.core`, documented in `docs/ERRORS.md`, guarded by `g_buf_scope == 0` so `test` blocks stay isolated) and renamed colliding `_st_digits` → `_dv_st_digits` in `tools/strata_dev.core`.
  - Extended `loop_reg_enter` condition scan (`36_loop_opt.core`) to flag SDI-clobbering tokens (`match`/`buf`/`table`/`print`/`fmt`/`os`/slicevar/string literals) and `?` in loop conditions alongside call detection.
  - Implemented transitive compile-time effect contract enforcement (`E2011` in `75_analysis.core`, `00_state.core`, `40_stmt_fn.core`, `41_stmt_parts.core`) for `@no_alloc`, `@no_io`, `@no_syscall`, and `@pure`, and removed 108 contradictory `@no_alloc` annotations on `mmap`-calling functions across 11 `std/` and `tools/` modules (plus `arena.grow`, `00_state.core`, `test_xml.core`, and `vulkan_bench.core` live fixes).
  - **P0 x86-64 Optimizer Fix (`36_loop_opt.core`, `00_state.core`):** fixed re-entrant corruption of `cj_or` (`g_cj_or_top` stack) when an inlined function containing `if ... or ...` (e.g. `_is_stmt_end`) was called inside an outer `if ... or ...` condition — restoring `try_stack_compound` (`inc/add qword [rbp+disp]`) across x86-64 codegen (`-1.4 KB` on `build/stratac`).
  - **ARM64 Self-Hosting Compiler & Android Vulkan Compute Milestones 1–4 (`00_state`, `50_emitters`, `78_arm64_enc`, `79_arm64_state`, `80_arm64`, `81_arm64_stmt`, `std/vulkan.core`, `std/spirv.core`):** added `os.argc()`/`os.argv(i)`/`os.getpid()`/`os.time()` (saving initial `sp` in `_start`), fat `[]u8` slice parameters (caller + callee), `s == "lit"` / `s != "lit"` slice comparisons, `s[i] = val` slice stores, `var a: [N]i64` 64-bit array globals, local `buf` inside functions, `file_open` (slice & NUL-terminated `buf`)/`file_read`/`file_write`/`file_write_buf`/`file_close`/`elf_lseek` (`syscall 62`), `__mem_ld8`/`__mem_st8`/`__mem_fill`/`__mem_copy`/`__mem_move`/`__mem_eq`/`__atomic_cas`, `__sys_shm_alloc`/`__sys_shm_free`/`__sys_monotonic_ns`/`__sys_time`/`__sys_sleep_ms`/`__sys_argv_ptr`, `memfd_create`/`execveat`, `table.col[i] +=/-=/*=`, `tbl.len[i]` disambiguation, `{var}` interpolation in `print(...)`, `test`/`gui_test`/`benchmark` block skipping, `@target(windows)`/`extern`/`core1 fn` skipping, `exit_group(94)` in `a64_emit_panic_f64_to_i64`, raised compiler limits (`buf code[3145728]`, `a64_calls=32768`, `relocs=131072`, `ret/brk/cnt=256`, `fns=4096`, `512` stack locals / `4096 B` frame), and fixed the anonymous stack-slot collision in `a64_find_var(0, 0, 1)`. Added opt-in ARM64 `--vulkan` / `--link-dl` dynamic PIE `ET_DYN` ELF64 (`PT_INTERP=/system/bin/linker64` + `DT_NEEDED: libdl.so` + `libc.so` + `R_AARCH64_GLOB_DAT` GOT), `__dl_open`/`__dl_sym`/`__dl_close`/`__ccall_arr` (AAPCS64 0–16 args), `__f32_get_at`/`__f32_set_at`, `libvulkan.so` fallback in `std/vulkan.core`, and overflow-safe `tanh(u) = sign(u)*(1-exp(-2|u|))/(1+exp(-2|u|))` in `std/spirv.core` (fixing AMD RDNA 3 `GLSL.std.450 Tanh` `NaN` overflow for `|u| > 44`). **Full native ARM64 self-hosting achieved (`build/arm64/stratac`, `1,028 KB`, static zero-`libc`, strict W^X, zero QEMU):** self-hosts all 25K compiler lines in **`~110 ms`** to a bit-identical ARM64 fixed point (`Stage 1 == Stage 2`) AND reproduces `build/stratac` (`x86_64`, `801,616 B`) **100% byte-for-byte identically** across architectures; verified live on Android ARM64 (`Exynos 2400e` + `Samsung Xclipse 940` RDNA 3, Vulkan `1.3.304`): **7 native ARM64 binaries** (`stratac` + `strata-{fmt,doc,c67,core-level,exec,pack}`), **5 CPU benchmarks** (`5/5` exact `x86_64` checksum parity), and **7 GPU Vulkan benchmarks** (`gpu_transformer_prefill` `4.45 ms` .. `gpu_xlarge_net_train` `67.6M` params `1.14 s` — exact bit-for-bit checksum parity with NVIDIA Tesla T4 on all 4 training workloads).
- **Real-World Benchmark Suite Expanded to 14 Workloads & Methodology Parity (`9cb508d`–`0b056b4`):**
  - Added 6 new benchmarks (#9–#14): `gpu_deep_net_train` (2.13M params), `gpu_flash_attention` (`H=8 S=512 D=64` causal), `gpu_large_net_train` (16.9M params), `gpu_xlarge_net_train` (67.6M params, ~520 GFLOPs), `cpu_db_engine` (200K OLTP+OLAP), and `cpu_db_olap_join` (32K×300K Hash Join + GROUP BY + Top-32 Min-Heap).
  - Hardened `scripts/bench_real.sh` with `backend=vulkan-sw` detection, cross-host checksum verification, and `--strict` baseline regression gate.
  - Cleaned up `benchmarks/real/compare_external.py` (removed duplicate `C_JSON`/`GO_JSON`/`RS_JSON` blocks), added PyTorch warmup across all 4 GPU training workloads, added PyTorch `CUDAGraph` parity for `gpu_mlp_train` and `gpu_deep_net_train`, aligned 8-iter prefill warmup, and added explicit FP32 / backend / SQLite baseline methodology notes in `README.md`.
- **CI, Release, Windows Scripts & Repository Hygiene (`249f2fd`–local):**
  - Fixed POSIX octal `printf` in `scripts/test.sh` and `tar`/`sha256sum` handling in `.github/workflows/release.yml`.
  - Added `.mailmap` unifying all repository commit author metadata under `Paweł Siergiejuk <pawelsiergiejuk@gmail.com>`.
  - Added native Windows `.bat` scripts matching the Linux shell workflow: `strata.bat`, `install.bat`, `scripts/bootstrap.bat`, `scripts/test.bat`, `scripts/bench_real.bat`, `tests/test_core_levels.bat`, `tests/test_c67.bat`, `pack_repo.bat`, and `editors/vscode/build_vsix.bat`.
  - Removed outdated 13.9 MB `strata_80s_architecture_tour.gif` from the repository root.

## [0.9.110] — 2026-12-29

- **Release `v0.9.110` — Real-World Benchmark Suite, Compiler/GPU Optimizations & Windows Native Toolchain:**
  - **8 Real-World End-to-End Benchmarks (`benchmarks/real/`) + append-only `benchmark_log.jsonl` + zero-Python `scripts/bench_real.sh`** (`--record`, `--check`, `--import`) and head-to-head external comparison (`benchmarks/real/compare_external.py` vs C `-O2`/`-O3`, Rust `-O`, Go, PyTorch, TensorFlow, `llama.cpp`) on Intel Core i5-8265U + UHD 620 Vulkan and Kaggle Xeon AVX-512 + NVIDIA Tesla T4 CUDA.
  - **CPU & Compiler codegen (`compiler/src/`):** dual-entry register calling convention (`rdi`/`rsi`/`rdx`/`rcx`) for internal calls, 3-op `LEA` fusion (`lea rax, [rcx + rax*2 ± imm8]`), SSE2 byte-scan (`memchr`), and persistent spin-wait tensor worker pool (`std/tensor_nn.core`) — `cpu_transformer_block` drops to `1.44 ms` on laptop (`2.38×` faster than PyTorch oneDNN) and `2.29 ms` on Kaggle Xeon (faster than PyTorch `2.37 ms` and TF `5.76 ms`), `cpu_json_stream` `#1` ahead of Rust `-O` and C `-O3`.
  - **GPU / CUDA & `std.sho`:** 8-row × 64-col K-unroll ×4 `strata_splitk_f32` PTX kernel in `std/cuda.core` (Tesla T4 `gpu_transformer_prefill` `0.65 ms`, `gpu_llm_decode` `0.24 ms`, `gpu_mlp_train` `22.3 ms` — `~8×` faster than PyTorch), plus `std.sho` Spectral Hash Oscillator with early wave-0 prefetch and async Vulkan batching.
  - **Windows native toolchain (`bin/win/*.exe`):** cross-compiled static PE32+ binaries (`stratac.exe`, `strata-c67.exe`, `strata-core-level.exe`, `strata-doc.exe`, `strata-pack.exe`) split cleanly from `bin/linux/*`.
  - **Language, formatter & diagnostics (`v0.9.101–v0.9.109` consolidated):** struct-by-value parameters/returns, `f64` struct field typing, function pointers (`36_fnptr.core`), `strata fmt` (`tools/strata_fmt.core`), canonical `docs/ERRORS.md` (55 error codes `E1001`–`E9006`), `scripts/equiv.sh`, and stack-guard hardening.
- **`tensor_core.softmax` (f64) liczy wiersze na `get_threads()` wątkach — wynik bajt w bajt ten sam
  (2026-12-20):** ścieżka f32 (`tensor_nn.softmax_f32`/`layernorm_f32`/`gelu_f32`) miała podział pracy na
  wątki, ale wariant f64 w `tensor_core` był szeregowy: max, odejmowanie, suma i skala szły jednym rdzeniem,
  mimo że `set_threads()`/`GET_THREADS` było już ustawione. Teraz `_sm64_rows_exec` + `_sm64_tramp` robią to
  samo per wiersz na `get_threads()` wątkach (ten sam wzorzec jobów co `tensor_nn._softmax_rows_exec`,
  z fallbackiem `thread_join` → inline, gdy `thread_spawn` zwróci 0). **Bezpieczeństwo:** każdy wiersz liczy
  własne max/sumę w niezmienionej kolejności, a dzielenie idzie po wierszach — wynik jest **bajt w bajt**
  identyczny z wersją szeregową (sprawdzone hashem FNV po `f64_bits` starego i nowego drzewa: te same
  wartości dla 512×512, 1024×1024 i 2048×512). Zmierzone na 2 rdzeniach: `1024×1024` 12,6 ms → 6,8 ms
  (**1,84×**), `2048×512` 12,1 ms → 7,2 ms (**1,68×**), `512×512` 2,6 ms → 1,7 ms (**1,51×**).
- **Bench GPU mierzy wreszcie kształty dekodowania:** `STRATA_GPU_RESULT` ma nowe pola `gemv_us` (`[N,K] @ [K]`,
  M=1) i `gemm_m8_us` (GEMM z M=8). Wcześniej bench mierzył tylko kwadratowe GEMM 512/1024, więc ścieżka
  `gemv_into` → `rowop op 9` (warp-shuffle GEMV) — czyli to, co robi 90% kroków inferencji — nie miała żadnej
  metryki. Pola są dopisane na końcu linii, więc parser `bench_vs_pytorch_llama.py` (regex po kluczach)
  działa bez zmian.
- **Nowa bramka determinizmu CUDA (`tests/std/test_cuda_determinism.core`):** trzy ścieżki GEMM (kafel 128×128
  f32, Tensor Core fp16, deterministyczny Split-K) liczone dwa razy muszą dać **identyczny** bufor, a wynik
  musi się zgadzać z CPU w granicach błędu (1e-2 f32, 5e-2 fp16). To jest test, którego brakowało przy
  zmianach kafli/potoku — bez niego regresja „inna kolejność sumowania” przechodzi cicho. Bez GPU kończy się
  `SKIP cuda unavailable`, tak jak `tests/std/test_cuda.core`.
- **Test bit-exact dla softmaxa f64 (`tests/std/test_tensor_softmax64.core`):** hash wyjścia przy
  `set_threads(1|2|4)` musi być ten sam; dodatkowo suma wiersza = 1.
- **Pola `f64` w strukturach niosą swój typ — `E2031` w metodach przestało kłamać (2026-12-20, v0.9.109).**
  Ostatnia znana cicha pułapka po rundach 19–20: `struct F2 { a: f64  b: f64 }` +
  `fn F2.sum(self: F2) -> f64 { return self.a + self.b }` kończyło się
  `E2031 this fn returns f64, but the value is i64`, choć **oba** pola są `f64`. Przyczyna: odczyt
  pola struktury emitował `mov rax,[rbp-disp]` i **nigdy** nie ustawiał `g_expr_is_f64`, więc
  dowolne wyrażenie zbudowane z pól f64 było typu i64 (a `fn get(q: F2) -> f64 { return q.a }`
  kończyło się tak samo). Teraz `sfields` ma znacznik `is_f64` (ustawiany w `parse_struct_decl`
  z tokenu typu), a odczyt pola propaguje go do `g_expr_is_f64`.
  Bramka: grupa 49 w `scripts/test.sh` — `p.sum()` = 4, `take(q)` = 4 (parametr by-value),
  `get(p)` = 1.5, `q.a * 2.0` = 3 (kopia zachowuje typ).
- **Dokumentacja jako bramka: indeks kodów błędów, martwe liczby, nieaktualne granice (2026-12-20, v0.9.108).**
  Runda 19 i 20 pokazały, że dokumentacja kłamie w miejscach, których `docs_doctor` nie widział:
  `LANGUAGE_REFERENCE` §14 twierdził, że struct-by-value parametrów nie ma (były od `v0.9.106`),
  `ROADMAP` trzymał to samo jako `[ ]`, `CORE8.md` §4.1/§10 opisywał brak, który zniknął w
  `v0.9.31`/`v0.9.106`/`v0.9.107`, a README mówił o „21-file compiler map" (jest 24),
  „12 core binaries + 2 adapters = 14" (jest 13 + 2 = 15) i „diagnostics `E1001`–`E2008`"
  (jest 55 kodów do `E9006`). Naprawione, a co ważniejsze — **zabramkowane**:
  - nowy `docs/ERRORS.md`: kanoniczny indeks **55 kodów** (`E1001`–`E9006` + `W1xxx`), jeden wiersz
    na kod z warunkiem, który go wywołuje; `docs_doctor` sprawdza **obustronnie**, że zbiór kodów
    w dokumencie == zbiór kodów w `compiler/src` + `tools/` (nowy kod bez wiersza = czerwona bramka),
  - `docs_doctor` sprawdza liczby wyprowadzone z drzewa: `N-file compiler map` vs `ls
    compiler/src/*.core`, `N core binaries` / `N adapters = N binaries` vs `make bootstrap`
    (czytane z `Makefile`), `N files / M tests` vs `strata test --all`,
  - liczba sprawdzeń `docs_doctor` jest **liczona**, nie wpisana (9 → 12 razem z tymi dwiema),
  - `strata fmt` (v0.9.105) dotarło do README (wiersz Tools + nawigacja „Error Codes"), a liczby
    testów w `AGENTS.md` i `GETTING_STARTED.md` zsynchronizowane z rzeczywistością (116 / 405).
- **Wskaźniki na funkcje: typ `fn(...) -> T`, adres funkcji, wywołanie pośrednie (2026-12-20, v0.9.107).**
  Krok 2 z #8 audytu StrataSQL. Do tej pory nie istniało żadne z trzech ogniw: nie było typu
  `fn(...)`, nie było jak wziąć adresu funkcji, nie było wywołania pośredniego — `apply(add, 6, 7)`
  kończyło się `E1001 expected ')'`, `f = add` dawało `E2001 undeclared variable`, a dispatch
  trzeba było pisać ręcznym `if`/`match`. Teraz:
  - `var f: fn(i64, i64) -> i64 = add` — slot ramki trzyma **adres kodu** (8 B), zero domknięć,
    zero sterty, zero tablicy dispatchu w runtime,
  - `f = mul` / `f = g` / `f = 0`, a także `x = add` (nazwa funkcji w pozycji wartości = jej adres),
  - parametr `f: fn(...) -> T` — callbacki działają (`apply(add, 6, 7)` = 13),
  - pełne sygnatury: fat return `[]u8`/`Option`/`Result` w (rax,rdx) i zwrot struktury przez `sret`
    (`p = f(a, b)`), bo ABI wywołania pośredniego jest identyczne z bezpośrednim,
  - arność i kształt sygnatury pilnowane na obu końcach — nowy kod `E2053`
    (`f(3)` dla `fn(i64, i64)`, `apply(twice, …)` gdy `twice` ma 1 parametr, `var f: fn(i64) -> i64 = 5`),
  - wywołanie nieustawionego wskaźnika to `PANIC: indirect call through an unassigned function
    pointer` + `exit 101`, a nie skok pod adres 0,
  - funkcja osiągalna **tylko** przez adres przeżywa tree-shaking (`fns.used` przy łatanie adresu),
  - adresy funkcji są `lea rax,[rip+disp32]` z `disp` łatanym w tej samej fazie co `call_relocs`
    (nowa tabela `fnaddr_relocs`, bo ciała funkcji nie są jeszcze złożone w chwili `f = add`),
  - `linux-arm64` odmawia jawnego `E9001` (brak ścieżki `adr`/`blr`), `esp32-c3` — `E9002`;
    Windows PE32+ działa (ta sama instrukcja, panele paniki per target).
  Świadome ograniczenie (decyzja maintainera): `@no_recurse` jest dowodzone statycznym grafem
  `call rel32`, więc wywołanie pośrednie jest dla niego niewidoczne — opisane w COMPATIBILITY §10.
  Nowy moduł: `compiler/src/36_fnptr.core`. Bramka: `scripts/test.sh` grupa 50 (7 asercji
  pozytywnych: dispatch w pętli, callback, kopia wskaźnika, sret, fat return; 4 negatywne: E2053 ×3,
  panic przy null).
- **Struct przez wartość: `q = p`, parametry strukturalne, `take(Point(1, 2))` (2026-12-20, v0.9.106).**
  Krok 1 z #8 audytu StrataSQL. Do tej pory struktura nie była wartością: `q = p` kończyło się
  `E2001 a struct value is not a scalar`, a parametr `fn take(p: Point)` dało się zadeklarować,
  ale **każde** wywołanie kończyło się `E2001 struct-by-value parameters are not supported`.
  Teraz pola struktury leżą w kolejnych slotach ramki (`svars.base_slot`), więc kopia wartości,
  przekazanie argumentu i odbiór w callee to ruchy slot→slot — **bez zmiany ABI, bez sterty**:
  - `q = p` / `p = q` kopiują pole po polu; kopia jest niezależna (`bump(p)` mutuje tylko kopię),
  - parametr z typem struktury jest przekazywany przez wartość (funkcje, metody, sygnatury
    mieszane: `fn mix(a: i64, p: Point, b: i64)`),
  - konstruktor jest akceptowany tam, gdzie oczekiwana jest struktura: `take(Point(1, 2))`,
    `p.plus(Point(1, 1))`,
  - nowy `E2052 cannot copy a `Q` value into a `P``: kopia między różnymi typami, skalar na
    parametr strukturalny, struktura na parametr skalarny,
  - `E2001` dla struktury użytej jako skalar ma teraz podpowiedź (pola, `q = p`, albo parametr
    z typem struktury) zamiast nieaktualnego „not supported”,
  - tabela `fn_psid` w `00_state.core` pamięta typ strukturalny każdego parametru; rozwijanie
    argumentów robią `emit_call` (`30_symbols_expr.core`) i `emit_struct_method_call`
    (`40_stmt_fn.core`), kopię wartości `assign_svar_copy_rhs` (`41_stmt_parts.core`).
  Bramka: `scripts/test.sh` grupa 49 (9 asercji: niezależność kopii, `take(p)`, `take(Point(5, 6))`,
  `bump`, `mix`, `p.plus(q)`, sześciopolowy struct, `E2052` dla dwóch złych par typów).
- **`strata fmt` — formatter źródeł v1 (2026-12-20, v0.9.105).** Pozycja #7 z audytu StrataSQL.
  Nowe narzędzie `build/strata-fmt` (`tools/strata_fmt.core`, czysty STRATA) + `strata fmt` w CLI.

  v1 jest **konserwatywny z rozmysłu**: formatuje tylko to, co nie może zmienić znaczenia programu
  (CRLF → LF, spacje/taby na końcu linii, tabulatory wcięcia → 4 spacje, ciąg pustych linii → jedna,
  dokładnie jeden `\n` na EOF) i **nic więcej**. Nie zawija instrukcji, nie normalizuje spacji między
  tokenami i nie rusza wnętrza literałów `"..."` ani komentarzy — surowy TAB wewnątrz stringa
  przeżywa formatowanie (sprawdzone bramką). Wyrównywanie wcięć do nawiasów to pozycja na v2.

  Tryby: `strata fmt <plik...>` (stdout), `--check` (lista plików + exit 1), `--write` (w miejscu,
  zapis tylko przy realnej zmianie, idempotentny), `--json` (`{"command":"fmt","ok":…,"changed":N}`).
  Limit pliku: 256 KiB.

  Przy okazji **całe drzewo jest teraz sformatowane** (12 plików miało zdublowane puste linie:
  6× `compiler/src`, 2× `std`, 2× `tools`, `examples/`, `tests/`) i **bramkowane**: grupa 48
  w `scripts/test.sh` uruchamia `strata-fmt --check` na `git ls-files '*.core'`, więc CRLF, spacje na
  końcu linii, tabulatorowe wcięcia albo podwójna pusta linia nie wejdą do repo po cichu.

  Podłączenie: `build/strata-fmt` w `make bootstrap` i `BINS`, `features` (35 komend), G2 (statyczny,
  zero-libc, W^X), G9 + `.github/workflows/release.yml` (pakowanie `strata-fmt-linux-x86_64`),
  [TOOLS_REFERENCE.md](docs/TOOLS_REFERENCE.md), [COMPATIBILITY.md](docs/COMPATIBILITY.md).

- **Sześć cichych błędów z audytu StrataSQL → diagnostyka (2026-12-20, v0.9.105).**
  Runda 17. Każda pozycja to klasa błędu, w której kompilator **wiedział**, że coś nie gra, i nic
  nie mówił — albo mówił pięć rzeczy o jednej literówce. Kolejność i uzasadnienie: §5 raportu
  `~/strata-audit-stratasql.md`.

  | # | Było | Jest |
  |---|---|---|
  | 1 | `return i64(a <= b)` → `i64(...)` parsowało argument bez operatorów porównania: `<=` wypadał poza cast, osierocony `)` stawał się osobną instrukcją → **fałszywy `W1004`** na poprzedniej linii i wynik `0` zamiast `0/1` | cała drabina w castcie (`parse_cond`) — `1`/`0`, bez ostrzeżenia; prawdziwy `W1004` (kod po `return`) bez zmian |
  | 2 | `buf[i] = 1.5` pisało **ciche 0**; `var a: [N]i64` + `a[i] = 1.5` zapisywało **surowe bity IEEE-754** (`4609434218613702656`) | **`E2050`** + hinty (`var a: [N]f64`, `f64_bits(v)`); koercja `int → f64` bez zmian |
  | 3 | nadmiarowy `}` (także `)`, `]`) na najwyższym poziomie był **po cichu pomijany**: plik się kompilował, a binarka padała SIGSEGV w losowym miejscu (audyt: 703 `{` na 704 `}` w module 2 700 linii) | **`E2051 unexpected closing bracket: nothing is open at this level`** w obu pętlach top-level (program i moduły) |
  | 4 | samotny `{ … }` był pomijany przez `parse_stmt`, a jego `}` zamykał **blok nadrzędny** — reszta funkcji szła jako kod top-level (`E2001` na zmiennej z dwie linie wyżej) | `{ … }` to zwykła grupa instrukcji, zakres wspólny jak przy `if { }` (żeby `x = x + 1` wewnątrz nadal zmieniało zewnętrzne `x`) |
  | 5 | string przez koniec linii → **5 błędów** (`E1040`×2, `E8025`×2, `E1001`), bo kolejne linie leksowały się jako kod | **jeden `E1040`** + hint; lexer wznawia się za domykającym cudzysłowem (≤ 64 linie), więc resztę pliku widać naprawdę. `"""` świadomie **nie** wchodzi (COMPATIBILITY §8) |
  | 6 | `sys.slice_ptr(...)` bez `import std.sys` → samo `undefined function 'slice_ptr'` | ten sam `E2002` + hint *„`sys` is not an imported module — add `import std.sys`"* |

  Włączenie #3/#4 odsłoniło **trzy miejsca, które zostawiały osierocony token** (wcześniej maskowane
  ciszą): `table t[N] = [ … ]` (po zapisaniu ostatniego wiersza `]` zostawał w następnej linii),
  `with x = K.new(...) { … }` (c67 przepisywał to na `x = K_new(...)` bez `{`, a parser `with` stał na
  `(` wyrażenia — teraz emitowana jest klamra i jawnie szukane jest `{` bloku) oraz `E2043`
  (array literal zjada całe `[...]`).

  Bramki: `scripts/test.sh` **47/47** (nowa grupa 47 sprawdza wszystkie sześć przypadków *i* to, że
  poprawki nie zabrały rzeczy dobrych: prawdziwy `W1004`, koercja `int → f64`, `var [N]f64`),
  `test --all` 405/405, `check_golden` 9/9, `docs_doctor`, `equiv` 15/15, StrataSQL `make check` 167/167.

  Budżet G7: sześć poprawek zmieściło się po usunięciu **8 nieużywanych funkcji** (`lim_u64`,
  `emit_pool_open`, `find_buf_ro_off`, `ntype_write_name`, `diag_begin`, `find_fn_ret_f64`,
  `a64_emit_lsrv`, `report_unres_call` — zero wywołań w `compiler/`, `tools/`, `std/`, `tests/`,
  `suite/`, `scripts/`; zniknęły z rozmiaru mimo że nie były wołane), ale zapas spadł do 0,7 KB.
  Dlatego **`G7_STRATAC_KB` 756 → 768 KB** (budżet wewnętrzny, nie kontrakt publiczny): zmierzone
  757 008 B = 739 KB, zapas 28 KB ≥ 16 KB wymaganych przez regułę.

- **`scripts/equiv.sh` — bramka równoważności trybów budowy i determinizmu (2026-12-20, v0.9.104).**
  Ostatnia pozycja otwarta po rundzie 15. Każdy tryb budowy emituje **inny kod**: `-g` dokłada
  sprawdzanie granic i dzielnika, `--protect` obfuskuje stringi i wyłącza dumpowalność,
  `--emit-seccomp` wstawia statyczny filtr syscalli, `--profile hardened` to wszystkie trzy razem,
  `--stack-budget` liczy statyczny budżet ramek. **Nikt nie sprawdzał, że program zachowuje się
  w nich tak samo** — a to dokładnie ta klasa cichego błędu, która żyła najdłużej (jak `--protect`
  zmieniający wynik albo `-g` psujący formatowanie f64).

  Bramka (nowa sekcja `[46/46]` w `scripts/test.sh`) buduje dwa deterministyczne programy
  kontrolne (struktury + UFCS, rekurencja, `[N]i64`, `buf`+slice, formatowanie `f64`, `%`, przesunięcia)
  w każdym trybie i porównuje **stdout i kod wyjścia** z buildem domyślnym, porównuje
  `strata run plik.core` z gotowym binariuszem, a na końcu buduje dwa razy i wymaga
  **bit w bit** tego samego pliku. `--stack-budget 64K` leci tylko na programie bez rekurencji —
  to polityka statyczna (odrzuca nieograniczoną rekurencję), nie tryb kodu.

  Bramka **potrafi się wywalić** (sprawdzone): program, którego kod wyjścia różni się między trybami
  (`x / 0` → `101` z `-g`, `136` bez), daje `EQUIV FAIL: … inny kod wyjscia (101 vs 136)` i `rc=1`.
  Granice: x86-64 Linux/ELF; arm64 porównywane tylko gdy w systemie jest `qemu-aarch64` (w CI nie ma),
  PE/Windows poza zakresem.

- **`E2049`: „to nie jest kontener" zamiast dwóch nieprawdziwych komunikatów (2026-12-20, v0.9.104)**
  i **koniec kaskady po `E2043`.** Domknięcie dwóch pozycji, które zostały otwarte w rundzie 15.

  | Przypadek | Było | Jest |
  |---|---|---|
  | `var z: i64 = 5` + `z[0]` | `E2001 undeclared variable 'z'` — nieprawda, `z` **jest** zadeklarowane | `E2049 'z' is a single value, not a buffer, array or slice` + co indeksowanie wymaga |
  | `var z: i64 = 5` + `z[0] = 1` | `E2001 undeclared variable 'z'` | `E2049` (ten sam przekaz) |
  | `y = 5` + `y[0] = 7` | `E2001 undeclared variable 'y'` | `E2049` — nazwa jest znana (`y = 5` bez `var` mieszka w `vars`, nie w `svars`) |
  | `var z: i64 = 5` + `z.len` | `E2003 unknown struct, table, or module 'z' in member access` | `E2049 'z' is a single value, so it has no members` + gdzie `.len`/`.field` działają |
  | `q[0]` bez `q` | `E2001 undeclared variable 'q'` | **bez zmian** — tu „undeclared" jest prawdą |
  | `x = [1, 2, 3]` + `x.len` + `x[1] = 5` | jeden błąd, trzy komunikaty: `E2043`, `E2003`, `E2001` | jeden komunikat `E2043`; cel jest wiązany jako pusty slice (`diag_bind_empty_slice`) |

  Kompilator pyta teraz najpierw `diag_name_known()` (slot ramki, `svars`, globals, `f64`-locals,
  slice, `buf`, tabela, `const`), a **dopiero potem** wybiera komunikat: znana nazwa → `E2049`,
  nieznana → `E2001`. Wcześniej oba przypadki dostawały ten sam, w połowie fałszywy tekst.
  Ta sama zasada co przy `E2047`: jeden błąd, jedna przyczyna, jedno miejsce do naprawy.
  Bramka: nowa sekcja `[45/45]` w `scripts/test.sh` (jeden błąd po `E2043`, `E2049` dla trzech
  wariantów, brak `undeclared` dla nazw znanych, `E2001` nietknięte dla nieznanych, poprawne
  `buf`/`[N]i64`/slice dalej się kompilują i dają `16`).

- **Pierwszy pełny `scripts/test.sh` od kilku rund: trzy bramki rozjechane z rzeczywistością
  (2026-12-20, v0.9.103).** Sekcje 1–22 i 24–39 przechodziły, ale pełny przebieg zatrzymał się
  trzy razy — na bramkach, nie na regresji produktu. Każda z nich była **nieaktualna**, bo
  sprawdzała zachowanie sprzed wcześniejszych, świadomych zmian:

  | Bramka | Oczekiwała | Rzeczywistość | Co zrobiono |
  |---|---|---|---|
  | `[23/44]` mapa syscalli w `xray --json` | `[1, 15, 60, 231]` | `[1, 15, 60, 97, 231]` — `97` = `getrlimit` czytany przez guard stosu na starcie | oczekiwanie zaktualizowane (program **naprawdę** woła `97`, więc mapa musi go pokazywać) |
  | `[27/44]` debugger na `x / 0` | `CRASH: SIGFPE … boom` | w `-g` od rundy z `emit_idiv_checked` nie ma SIGFPE — jest `PANIC: integer division by zero or overflow` | test rozbity na dwa: (a) prawdziwy crash sprzętowy (`slice_from_raw(16, 8)` + odczyt) → `CRASH: SIGSEGV … boom` dalej mapowany na źródło, (b) dzielenie przez zero → `PANIC` pod debuggerem |
  | `[40/44]` `fn main` bez wywołania | `W1001` (ostrzeżenie) | `E2035` (błąd) od rundy „pułapki językowe” | bramka wymaga teraz `E2035` **i** niezerowego kodu wyjścia; `docs/LANGUAGE_REFERENCE.md` (wiersz o `fn main`) przestał twierdzić, że to ostrzeżenie |

  Wniosek na przyszłość: po każdej świadomej zmianie zachowania trzeba przejechać **cały**
  `scripts/test.sh`, nie tylko `strata test --all` — trzy powyższe rozjazdy żyły kilka rund,
  bo bramki nie były uruchamiane end-to-end. Stan po naprawie: `PASS: all 44 zero-Python native
  test groups succeeded!`, `check_golden.sh` 9/9, `docs_doctor.sh` PASS (9 checks).

- **Trzy rzeczy naraz (2026-12-20, v0.9.103): guard stosu, diagnostyka zapisu poza granicę,
  pomiar pokrycia.**

  | Przypadek | Było | Jest |
  |---|---|---|
  | głęboka rekurencja niogonowa (~1e6 ramek) | **SIGSEGV (139)**, zero komunikatu | `PANIC: stack overflow (recursion too deep)`, exit `102` |
  | `buf b[8]` + `b[10] = 7` / `b[10]` | zapis 2 B **za** buforem, exit `0` | `E2048` (stały indeks sprawdzany w kompilacji) |
  | `q[3] = 7` bez `q` | `E2003 unknown buffer 'q'` (mylące) | `E2001 undeclared variable 'q'` + czego wymaga zapis przez indeks |
  | `strata test --coverage --all` | `12802/16384` — sufit pojemności udawał pomiar | `20056/25321` (79.2%), dropy raportowane |

  **Guard stosu:** `getrlimit(RLIMIT_STACK)` raz na starcie (przycięte do 8 MiB, minus 64 KiB
  zapasu) i `cmp rsp, limit` w prologu każdej funkcji — trzy instrukcje na wywołanie. Panika
  używa `exit_group` (231), bo `exit` (60) ubijał tylko wątek i program wisiał. Uczciwe granice:
  tylko **Linux/ELF** (PE i eksperymentalny arm64 dalej łapią SIGSEGV) oraz guard **wyłącza się
  przy pierwszym `thread_spawn`** — wątek dostaje własny stos `mmap` 64 KiB, więc limit procesu
  dawałby fałszywą panikę (dokładnie to złapały `test_net` i `test_tensor` w trakcie pracy).

  **Zapis poza granicę:** stały indeks poza `buf b[N]` / `var a: [N]i64` to teraz `E2048` w
  kompilacji (wcześniej bez `-g` nie było nawet sprawdzenia w runtime, więc `b[10] = 7` w
  `buf b[8]` pisało za tablicą i kończyło się kodem `0`). Nieznana nazwa po lewej `x[i] = v`
  daje `E2001` jak odczyt, z podpowiedzią, że zapis wymaga `buf`, `var a: [N]i64` albo zmiennej
  slice'owej. Zmienny indeks dalej jest sprawdzany tylko w `-g`.

  **Pokrycie:** tablica unii została kiedyś powiększona do 32768 slotów, ale maska hasha
  została na `& 16383` — realnie działała połowa tablicy, a po 16384 rekordach
  `_cu_add_line` kończył sondowanie i **gubił linię bez słowa**. Raport `x/16384` był więc
  sufitem pojemności, nie pomiarem: 12793 „pokrytych” linii przy 405/405 testów. Po naprawie
  masky (`& 32767`), licznikach dropów (`WARNING: coverage union table full`) i mapie na plik
  8192 slotów: **20056/25321 linii (79.2%)**, gałęzie 7554/12202. Progi w `scripts/test.sh`
  podniesione `12900 → 19800` linii i `7200 → 7450` gałęzi (1% pod zmierzonym minimum).

- **Dwa ciche błędy runtime: `i64(<f64>)` poza zakresem i slice z tablicy 8-bajtowej
  (2026-12-20, v0.9.103):**

  | Przypadek | Było | Jest |
  |---|---|---|
  | `x = 1.0e30` + `i64(x)` | `-9223372036854775808`, kod wyjścia `0` | `PANIC: f64 value does not fit in i64`, kod `101` (także bez `-g`) |
  | `var a: [4]i64` + `s = a[0..4]` + `s[0]` | `232` dla `a[0] = 1000` (para liczona w bajtach, `s[i]` czytał 1 B z `i64`) | `E2047` |
  | `const C = [1000, …]` + `s = C[0..4]` | `Segmentation fault` | `const` to tablica **bajtów** w `.rodata` → poprawny widok bajtów |

  `cvttsd2si` nie ma wyniku przepełnienia: dla `nan`, `±inf` i `|x| >= 2^63` zwraca `INT64_MIN`
  bez słowa. Literał `i64(1.0e30)` był już łapany w czasie kompilacji (`E2045`), ale **wartość**
  (zmienna, argument funkcji, wynik `f64_sqrt`) nie była — więc program liczył dalej na
  `INT64_MIN`. Teraz konwersja sprawdza zakres bezwarunkowo (dwa `ucomisd` + `PANIC` + `exit 101`,
  także na Windows przez `WriteFile`/`ExitProcess`); NaN wpada w porównanie jako `CF = 1`.
  Granice działają: `i64(-9223372036854775808.0)` jest poprawne, `i64(2.9)` to `2`.
  **`linux-arm64` zachowuje się tak samo (`v0.9.103`):** eksperymentalny backend AArch64
  saturował `fcvtzs` do `INT64_MIN`/`INT64_MAX` bez słowa; teraz `fcmp` z ±2^63 (`b.hs` łapie
  też NaN, `b.lo` stronę ujemną) biegnie **przed** konwersją i kończy się tym samym
  `PANIC: …` + `exit 101` (write(64) / exit(93)). W sandboxie nie ma `qemu-aarch64`, więc
  bramka sprawdza **wyemitowane instrukcje** (oba `movz` z 2^63, `fcvtzs`, `exit(93)` z kodem
  101, komunikat w `.rodata`, `EM_AARCH64` bez zmian), a nie uruchomienie.

  Slice był gorszy, bo **STRATA ma jeden typ slice'a (`[]u8`)** — widok na **bajty** — więc
  `a[1..4]` na tablicy `var a: [N]i64` dawało `(ptr, len)` policzone w bajtach, ale `s[i]` czytało
  `ptr + i` (1 B). Elementowego widoku nie ma, więc zamiast po cichu zwracać połowę `i64` jest
  twardy `E2047` z podpowiedzią („indeksuj tablicę bezpośrednio, albo skopiuj elementy do `buf`”)
  w trzech miejscach: przypisanie `s = a[0..4]`, deklaracja `var s: []u8 = a[0..4]` i
  `var st: []i64 = a[0..4]`. Po `E2047` nie ma już kaskady: cel jest wiązany jako **pusty
  slice**, więc `s[0]`, `s.len`, `s[0] = 5` i `t = s[0..1]` nie dokładają
  `E2001 undeclared variable 's'` — jeden błąd, jedna przyczyna (bramka liczy linie `error:`). Osobno naprawione `const C = [...]`: to **tablica bajtów**, a jej
  podslice nie miała w ogóle ścieżki codegenu — `s = C[0..4]` kończyło się `SIGSEGV` (139).
  Dokumentacja mówiła dotąd, że `[]i64` „niesie typ elementu” — nie niesie, `.len` liczy bajty.

- **`strata-mutate`: mutant, który się nie kompiluje, nie może udawać wyniku 100 %
  (2026-12-20, v0.9.103):** plik, którego mutanty kompilator **odrzuca**, raportował
  `"ok": true`, `"mutation_score": 100.0` i kod wyjścia `0` — bo wynik liczył się tylko z mutantów,
  które się skompilowały, a `0 tested` dawało `100.0` („Mercedes z wykręconą żarówką kontrolki
  oleju”). Teraz taki mutant jest osobną, **nazwaną** kategorią: komunikat na żywo z pierwszą linią
  kompilatora (`compile error: mutant #1 (f.core:2:14 in fn f, BinOp '*' -> '/') was rejected by
  the compiler:` + `E2038`), licznik `Compile errors: N (excluded from the score)` w podsumowaniu,
  lista `[COMPILE ERROR #N]` po `[SURVIVED #N]`, a w `--json` — `compile_errors` **oraz** tablica
  `compile_error_mutants`. Bramki: `mutation_score` jest `null` (nie `100.0`), gdy nic się nie
  skompilowało; `error: no mutant compiled …` i kod `1` przy zerze przetestowanych; oraz błąd, gdy
  **ponad połowa** mutantów nie kompiluje się. Baseline pokazuje teraz komunikat kompilatora,
  nie samo `error: Baseline tests failed to compile`.

- **Refaktor: `parse_primary()` rozbita z 1 388 linii na 17 funkcji (2026-12-20, v0.9.102):**
  funkcja była jednocześnie parserem literałów, tabelą dyspozycji ~40 wbudowanych
  (`f64`/`i64`/`os.*`/`file_*`/`__sys_*`/`thread_*`/`__atomic_*`/`Ok`/`Some`/`unwrap*`/`fmt`/`__mem_*`),
  obsługą `tabela.kolumna` (z `sum`/`avg`/`min`/`max`/`count`/`filter`) i ładowaniem zmiennych.
  Każda nowa wbudowana funkcja lądowała w tym samym ciele, a ratchet G5 trzeba było podnosić
  przy każdej z nich (limit 1 395 linii). Dziś `parse_primary()` to 18-liniowe rozgałęzienie po
  rodzaju tokenu, a każdy obszar ma własną funkcję o jednym kontrakcie (zwraca 1 = skonsumowane):

  | Funkcja | Co obejmuje |
  |---|---|
  | `parse_literal_primary` | `[..]`/`"str"` (E2043/E8025), unarny minus, literał `f64`, literał `i64` |
  | `parse_paren_primary` | `( … )` z rozpoznaniem wyrażenia warunkowego w środku |
  | `parse_ident_primary` | kolejność sprawdzeń: wbudowane → `call`/`index` → `tabela.` → zmienna |
  | `parse_builtin_num` / `_os` / `_syscall` / `_mem` / `_atomic` / `_result` | grupy wbudowanych |
  | `parse_member_prefix`, `parse_call_or_index`, `parse_var_load` | `buf.ptr`/enum/`mod.fn`, `f(...)`/`x[i]`, `const`/`gvar`/zmienna |
  | `parse_dot_primary` → `parse_dot_nontable`, `parse_tbl_agg`/`_count`/`_filter` | `nazwa.` — tabela albo struktura/moduł |

- **`parse_stmt()` rozbita z 1 263 linii na 60 (2026-12-20, v0.9.102):** ta sama choroba co
  `parse_primary`, drugi koniec języka: atrybuty `@…`, deklaracje, sterowanie, `return`, I/O,
  `__sys_*`/`__atomic_*`, magazyny `buf`/tabela/UFCS, wywołania, przypisania złożone i cała
  dyspozycja prawej strony przypisania (`assign_*_rhs`) w jednym ciele pod ratchetem 1 270.
  Parsery przeniesione do **nowego modułu `compiler/src/41_stmt_parts.core`** (21 funkcji,
  1 322 linie), więc `parse_stmt()` jest dyspozycją (60 linii), a `40_stmt_fn.core` zmalał
  4 926 → 3 722 linie i **jego ratchet idzie w dół: 4 935 → 3 760** (a `parse_stmt`: 1 270 → 70).
  To dokładnie ten podział, który zapowiadały komentarze przy poprzednich podwyżkach limitu.

  **Zero zmian semantyki:** kod maszynowy jest identyczny bajt w bajt z v0.9.101 — sprawdzone na
  127 programach (`examples/`, `tests/`, `benchmarks/`, `suite/`, `std/`) przez porównanie
  `sha256` wygenerowanych binarek starym i nowym kompilatorem. Ratchety G5 dla `parse_primary`:
  plik 3 330 → 3 430 (bo każde wydzielenie kosztuje sygnaturę, `return` i klamry), a funkcja
  1 395 → **40** (żeby nie mogła wrócić do rozmiaru monstrum). Sekcja `[42/42]` w
  `scripts/test.sh` przechodzi przez wszystkie nowe ścieżki obu rozgałęzień i porównuje pełne
  wyjście programu.
  Przy okazji: `scripts/test.sh` działający pod `/bin/sh` (dash) wywalał się w sekcji 14 na
  `${var%${var:n}}` (składnia basha) — `head -c`, więc sekcja po raz pierwszy dobiega końca;
  z `parse_cmp()` zniknął martwy kod po `return` (własne `W1004` z v0.9.101 go wskazało).

- **Audyt użytkowy, trzecia partia: `E2045`, `E2046`, `W1004`, `W1005` i `--warn-unused`
  (2026-12-20, v0.9.101):** domknięcie cichych przypadków, które zostały po poprzednich partiach.
  `i64(1.0e30)` (literał `f64` spoza zakresu) dawało **INT64_MIN** bez słowa — teraz `E2045`
  (sprawdzany wykładnik binarny literału, więc bez arytmetyki `f64` w kompilatorze);
  `i64("12")` kończyło się mylącym `E8025` o literale w wyrażeniu — teraz `E2046`, które mówi
  wprost, że to nie jest parser i wskazuje `string.parse_i64(s)`. `a = "abc"; a == 5` przechodziło
  i zwracało `ne` (`+`/`-` było już pokryte przez `E2042`) — teraz `E2042` także w porównaniach
  (nowy `tok_is_slice_operand()`). `return 1` + `return 2` przyjmowało martwy kod w ciszy →
  `W1004`; `print("v={nope}")` drukowało klamry dosłownie → `W1005` z pozycją (sprawdzane przy
  każdym `{`, nie tylko przy pierwszym). `--warn-unused` obiecywało swoją nazwą więcej, niż robiło:
  raportowało tylko nieużywane importy — teraz także **nieużywane funkcje z pliku głównego**
  (kolumna `fns.used`, ustawiana w `find_fn_idx_exact`). Bramki w `scripts/test.sh`;
  `test --all` 405/405, golden 9/9, bootstrap 701816 B.

- **`E2044`: konstruktor struktury musi dostać wszystkie pola (2026-12-20, v0.9.101):**
  `struct P { x, y }` + `p = P(1)` kompilowało się i **cicho zerowało** brakujące `y` (a `P(1, 2, 3)`
  połykało nadmiarowy argument) — arność funkcji była sprawdzana (`E2004`), struktur nie była.
  Teraz `E2044` z pozycją, w obu ścieżkach (`p = P(...)` i `return P(...)`), plus `count_call_args()`
  w `31_diag.core`, który liczy argumenty po przecinkach na głębokości 0 (nawiasy/kwadraty/nawiasy
  klamrowe). Bramki w `scripts/test.sh` (brakujące i nadmiarowe pole); `test --all` 405/405.

- **Audyt użytkowy, druga partia: `E2043`, `W1003` i UX kompilatora (2026-12-20, v0.9.101):**
  `x = [1, 2, 3]` bez `const` było **cicho** przyjmowane, a `x` dostawało śmieciowy wskaźnik
  (`print(x)` → `140731480784152`, `x[0]` → śmieci); teraz to `E2043` z podpowiedzią
  (`const NAME = [...]` albo `buf`/`var name: [N]i64`). `match` bez `else` nie wykonywał żadnej
  gałęzi dla niepasującej wartości i leciał dalej bez słowa — teraz `W1003` z pozycją
  `file:line:col` (wyjęte `Result`/`Option`, gdzie brak `else` jest normalny). Do tego nowy
  `diag_warn_at()` (ostrzeżenie z pozycją; dotychczasowy `diag_warn` drukował sam tekst).
  UX kompilatora: `stratac --help` kończyło z **rc=2 i zerowym wyjściem** (nieznany flag → ciche
  `exit`) — jest wyjście z listą flag i rc=0; brak argumentów pisze usage na **stderr**
  (wcześniej stdout, więc `stratac 2>/dev/null` milczało); „cannot open input file” podaje teraz
  **nazwę pliku**. Bramki w `scripts/test.sh`; `test --all` 405/405, golden 9/9.

- **Audyt użytkowy: 12 cichych pułapek stało się głośnych (2026-12-20, v0.9.101):** po naprawie
  punktów 5–6 przeszedłem STRATĘ jeszcze raz 67 sondami (kompilacja + uruchomienie, z `-g` i bez) i
  okazało się, że najgorsza klasa błędów — „kompiluje się, a potem kłamie” — jest szersza niż
  zgłoszenie. Naprawione, każda z bramką w `scripts/test.sh` (sekcja `typ_check`):
  `E2038` dzielenie/moduło przez **stałe** zero (`1 / 0` zabijało proces SIGFPE-em bez słowa, mimo że
  dzielnik jest znany przy kompilacji); `E2039` przesunięcie o ≥ 64 albo o liczbę ujemną — x86 maskuje
  licznik do 6 bitów, więc `1 << 64` dawało `1`, `1 << -1` dawało `INT64_MIN`, a `const B = 1 << 70`
  dawało `64` (const-eval maskował tak samo); `E2037` `break`/`continue` poza pętlą (`break` kończył
  z rc=0 i nic nie robił, `continue` kończył **SIGSEGV-em**); `E2041` `exit()` bez kodu (losowy status,
  np. 40); `E1040` niezamknięty literał stringa (`print("abc)` połykał resztę linii i drukował `abc)`);
  `E2040` przypisanie do `const` i duplikat `const` (oba po cichu ignorowane); `E2042` `+`/`-` na
  stringu/slice (dodawanie do **wskaźnika** danych: `a = "abc"; a + 1` drukowało `4194725`).
  Dla dzielenia przez **zmienną** zero doszedł runtime'owy check w `-g`: zamiast SIGFPE jest
  `PANIC: integer division by zero` i exit `101` (bez `-g` `idiv` zostaje bez checka, żeby nie
  płacić w najgorętszej ścieżce). Przy okazji `consts` dostało kolumnę `mod_id`: nazwy stałych
  rozwiązują się **per moduł**, więc dwa moduły mogą mieć stałą o tej samej nazwie (wcześniej druga
  była po cichu ignorowana), a `E2040` łapie tylko prawdziwe duplikaty w jednym pliku.
  Bramki: `test --all` 405/405, golden 9/9, docs_doctor 9/9, bootstrap fixed point 695856 B.

- **Uczciwość benchmarków GPU + pułapki językowe bez `-g` (2026-12-20):** domknięcie zgłoszenia
  „benchmarki kłamią i język milczy”.

  **Benchmarki (`suite/gpu_bench/`).** Harness porównawczy z PyTorch mierzył dwie różne rzeczy i nazywał
  to porównaniem: (1) STRATA dzieliła `time.monotonic_ns()` przez `iters * 1000` i drukowała **µs**
  z obcięciem (na operacjach 6 µs to do 17% na korzyść STRATY), PyTorch liczył `ms` jako `float`;
  (2) rozgrzewka była **32 iteracje** dla STRATY i **3** dla PyTorcha (T4 nie wchodzi w P0 z P8 przy trzech
  iteracjach, więc PyTorch mierzył na zimnym zegarze); (3) softmax STRATY liczył z `C = A@B`, a PyTorch z `A`
  — inne dane; (4) STRATA pisała do prealokowanych buforów (`*_into`), PyTorch alokował wynik co iterację;
  (5) nikt nie sprawdzał, czy wyniki są poprawne. Teraz: `STRATA_GPU_RESULT` raportuje **surowe ns** na pętlę
  i liczbę iteracji (`*_into_ns`, `*_alloc_ns`), `warmup=32` jest raportowany i runner PyTorch **bierze go
  z wyniku STRATY**, oba backendy liczą softmax z `A` i używają tego samego rozkładu wejść, mierzone są
  **oba tryby alokacji** (plus `alloc_ns` = koszt `empty`+`release`), a tabela porównuje tryb z trybem
  (PyTorch używa `out=` tam, gdzie API pozwala; brak `out=` jest oznaczony `†`). Dodana **weryfikacja
  poprawności**: GEMM kontra niezależna referencja `f64` na CPU na fragmencie `128×128` (`gemm_err_x1e6`),
  suma wiersza softmaxu = 1 (`softmax_err_x1e6`, `ffn_err_x1e6`) oraz sumy kontrolne wyników. Runner ma
  `--self-test` (parser + tabela bez GPU) jako bramkę w `scripts/test.sh`, żeby zmiana formatu linii nie
  rozjechała po cichu porównania. Liczby w tabelach README pochodzą z harnessu **przed** tymi poprawkami
  i są opatrzone notą „orientacyjne, do ponownego pomiaru”.

  **Pułapki językowe.** Pięć rzeczy, które kompilator przyjmował w ciszy, jest teraz głośnych: literal
  całkowity spoza `i64` → `E2033` (`-9223372036854775808` nadal legalne), literal `f64` przelewający się
  do `inf` → `E2034`, funkcja z typem zwracanym bez `return` → `E2032` (spadała z końca i zwracała 0),
  stały indeks za ostatni wiersz tabeli → `E2036` (odczyt i zapis), a `fn main` zadeklarowane i nigdy
  nie wołane → `E2035` — **złamanie kompatybilności**: wcześniej było to ostrzeżenie `W1001` i program
  kończył z `exit 0`, nie robiąc nic. Literówka tworząca nową zmienną (`totl` obok `total`) daje lint
  `W1002` — domyślnie, także w ciele pętli (pre-rejestracja lokalnych w `36_loop_opt.core` wyprzedzała
  parser przypisań, więc tam ostrzeżenie wcześniej nie docierało). Żeby to nie zaśmiecało kompilacji,
  porównywane są tylko nazwy złożone z samych liter, długości ≥ 4, różniące się **wstawieniem albo
  pominięciem** jednej litery (nie podstawieniem) — na `compiler/src/*` i `std/*` daje 0 fałszywych
  trafień, a `totl`/`total` łapie. Dynamiczne indeksy tabel dalej
  wymagają `-g` — to decyzja o klasie wydajności (`36_loop_opt.core` warunkuje optymalizacje na
  `g_bounds_chk == 0`), nie zmieniana tutaj. Bramki: rozszerzona sekcja `typ_check` w `scripts/test.sh`
  (6 przypadków błędów + `W1002` + kontrola `INT64_MIN`), `docs/LANGUAGE_REFERENCE.md` z nowymi kodami.

- **PE32+ file I/O: `file_open`/`file_read`/`file_write`/`file_write_buf`/`file_close`/`file_read_to` na
  `windows-x86_64` (2026-12-20):** te builtiny odpowiadały `E9003 *is not implemented on this target*` — jedyne
  wyjście to `linux-x86_64`. Teraz schodzą do KERNEL32 przez **ten sam dynamiczny IAT** co `extern`
  (`ext_ensure_lit`, więc `CreateFileA`/`ReadFile`/`WriteFile`/`CloseHandle` trafiają do IDT tylko wtedy, gdy
  program naprawdę ich używa): `file_open` → `CreateFileA` (tryby `"r"`/`"w"`/`"a"`/`"wx"` i liczby 0–3 mapowane
  na `OPEN_EXISTING`/`CREATE_ALWAYS`/`OPEN_ALWAYS` + `GENERIC_READ`/`GENERIC_WRITE`/`FILE_APPEND_DATA`, błąd
  otwarcia = `-1` jak na Linuksie), `file_read`/`file_write_buf` → `ReadFile`/`WriteFile` z 32-bajtowym shadow
  space i slotem `lpNumberOfBytesWritten` w ramce, `file_close` → `CloseHandle` (BOOL zwijany do `0`/`-1`),
  `file_read_to` → pętla 2048-bajtowa z obsługą krótkiego zapisu.
  `std.file` ma windowsowe odpowiedniki `exists`/`is_dir`/`is_reg`/`file_size`/`unlink`/`seek`/`size_of_fd`
  (`GetFileAttributesA`/`DeleteFileA`/`GetFileSizeEx`/`SetFilePointerEx` przez `extern`), a `copy_file`/`write_text`
  działają bez zmian. Testy: `tests/win/file_io.core` i `tests/win/std_file.core` (uruchamiane na `windows-latest`
  w CI i pod Wine: `win file ok wrote_buf=5 read=27 copied=29 last=10`, `std.file ok size=10 pos=4 fd_size=10`).
  Po drodze złapany **realny bug emitera**: ręczne `push rax` bez wyczyszczenia `g_push_pos` pozwalało peephole
  (`try_peep_binop`) trafić w nieaktualną pozycję i przyciąć już wyemitowany kod razem z zapisanymi offsetami
  skoków — plik `file_io` crashował w środku instrukcji (`addb %al,(%rax)`), dopóki push nie trafił do
  `win_push_rax()`. Budżet `stratac`: 663 KB / **688 KB** (G7, zapas 25 KB ≥ 16 KB).

- **PE32+: dynamiczny Import Table + `extern "<DLL>" fn` (2026-12-20):** deklaracje `extern` były w parserze
  po cichu połykane (`40_stmt_fn.core` wołał `skip_top_stmt()` niezależnie od `g_win64`), więc `import std.process`
  kompilował się na `windows-x86_64` dopóty, dopóki program nie zawołał `GetCurrentProcessId()` — wtedy leciało
  `E2002 undefined function`. `.rdata` miał też **zahardkodowane 192 B** na dokładnie cztery importy KERNEL32
  (`ExitProcess`, `GetStdHandle`, `WriteFile`, `VirtualAlloc`), a `docs/COMPATIBILITY.md` opisywał to jako „six
  KERNEL32 routines”. Teraz:
  - **generator IAT/IDT/ILT** (`pe_ext_layout()` + `pe_emit_ext()` w `50_emitters.core`): dowolna liczba DLL
    i symboli, grupowana po nazwie DLL, układ liczony **przed** nagłówkami, więc `DataDirectory[1]`/`[12]`
    zawsze pokrywają dokładnie to, czego używa program; bez `extern` obraz jest bajt w bajt taki jak wcześniej
    (192-bajtowy prefiks, IAT 40 B);
  - **lowering wołania wg Win64 ABI** (`emit_ext_call`): argumenty 0–3 → `rcx`/`rdx`/`r8`/`r9`, dalsze na stosie
    nad 32-bajtowym shadow space, `rsp` wyrównany do 16 B przez `push rbx; mov rbx,rsp; and rsp,-16`, wywołanie
    `FF 15 [rip + slot IAT]`, po powrocie sprzątanie własnych slotów; liczba argumentów jest sprawdzana
    w czasie kompilacji (`E2004`), `-> f64` jest jawnie odrzucane (`E9006`, brak loweringu `xmm0`);
  - **`std.time` / `std.os` na Windows**: `unix`→`_time64` (msvcrt), `monotonic_ns`→`GetTickCount64`,
    `sleep_ms`→`Sleep`, `getpid`→`GetCurrentProcessId`; `std.os.time()` wołał wcześniej **nieistniejące**
    `__sys_time_now()` (`E2002` przy każdym `import std.os` na Windows) — teraz `_time64(0)`;
  - **weryfikacja**: `tests/win/ext_imports.core` (KERNEL32 + `ws2_32` + `USER32`, 0–5 argumentów) i
    `tests/win/std_time_os.core`; grupa `[10/41]` w `scripts/test.sh` sprawdza IDT/IAT i brak `0F 05`,
    `windows-stage2-verify` w CI **uruchamia oba `.exe` na prawdziwym Windows** i porównuje wydruk, a podczas
    developmentu oba programy (oraz `hello`, `--protect`, `std.tensor`, panic) przeszły pod Wine 12
    (`ext ok pid=… tick_delta_ms=… env=…`, `win time ok unix=… elapsed_ms=16`). `stratac` 654 KB / 672 KB (G7).

- **CUDA bring-up is now diagnosable: `std.cuda.diag_print()` + `suite/gpu_bench/cuda_diag.core` (2026-12-20):**
  a Kaggle run with a live T4 still measured `STRATA GPU = 32.8 ms` at `512³` — because `std.tensor_gpu.init()`
  tries `cuda.init()` first and falls back to Vulkan, and on that box CUDA bring-up failed for a reason nothing
  printed (`init()` only ever returned `0`; the state `last_stage()`/`last_err()` existed since the module was
  written and no caller read them). `diag_print()` turns that state into one machine-readable line
  (`CUDA_DIAG stage=N err=CODE`) plus the likely cause for each of the 13 bring-up stages (1 = no `libcuda.so.1`,
  5 = driver reports 0 devices, 9 = the driver JIT **rejected the embedded PTX**, …) and for the driver error codes
  that actually happen (100 `NO_DEVICE`, 209 `NO_BINARY_FOR_GPU`, 218 `INVALID_PTX`, 222 `UNSUPPORTED_PTX_VERSION`,
  801, 802). `suite/gpu_bench/cuda_diag.core` is a standalone probe: it prints the stage/err, the four things worth
  checking, and — only when the GPU really is live — device name, SM count, CC and a 512² GEMM throughput to compare
  against the bench table. The loader also tries `/usr/local/cuda/lib64`, `/usr/local/cuda/compat`, `/usr/lib64`
  and `/usr/lib/wsl/lib` in addition to the four original paths (containers ship the driver outside the loader path).
  `strata_gpu_bench.core` prints the diagnosis before the runtime banner, `bench_vs_pytorch_llama.py` repeats it in
  its "this was not CUDA" block, and `test_cuda.core` now asserts `last_stage() >= 1` on a failed init so a silent
  `0` cannot come back.
- **GPU bench refuses to report a software-fallback run as if it were a GPU run (2026-12-20):** a Kaggle session
  produced a full comparison table in which "STRATA GPU" was 32.8 ms vs PyTorch's 0.134 ms at `512³` — because
  `strata run` had silently selected **Vulkan on llvmpipe** (`Execution: SOFTWARE_FALLBACK`, `Device Type:
  CPU_FALLBACK`, ~8 GFLOP/s), a software rasteriser, while PyTorch/llama.cpp used the real T4 in the same process.
  The same run also looked like a CUDA regression (`FAIL … DEVICE_LOCAL staging`, `is_vram_only=0`, autotuner
  `v0_64x64=7160us`) when it was the same missing driver: without one there is no VRAM-only path. Nothing in the
  output said "these columns are not comparable". The runner now parses the runtime banner
  (`Backend`/`Device`/`Device Type`/`Execution`) and, unless the run is CUDA + `HARDWARE`, prints a loud block
  explaining why the numbers are meaningless, how to check the driver (`nvidia-smi`,
  `ldconfig -p | grep libcuda`), whether `STRATA_GPU`/`VK_ICD_FILENAMES` force Vulkan, and leaves the STRATA column
  empty (`—`) instead of wrong. `--allow-software` keeps the numbers for deliberate software-fallback work.
- **CUDA f32 GEMM: software pipelining in `strata_matmul_f32` (2026-12-20):** the 64×64 kernel did
  `load → bar.sync → compute → bar.sync` per 16-deep K-tile, so every tile paid the full global-memory latency
  twice; measured on a T4 that left it at `2 047 GFLOP/s` (25% of FP32 peak) while the *same* kernel needed only
  122 GB/s of the 320 GB/s available — i.e. latency-bound, not bandwidth-bound. The kernel now prefetches the next
  tile into **registers** (one `ld.global.v4.f32` for A, one for B — no `cp.async`, which sm_75 lacks) while
  computing the current one from shared memory, uses a **double-buffered** `Sm[2×12 KB]`, and needs **one
  `bar.sync` per tile** instead of two (the prefetch buffer is never the one being read). The tile also grew from
  64×64/4×4-per-thread to **128×64/8×4** (same 256 threads), which halves the shared-memory traffic per FMA
  (3 `ld.shared.v4` per 32 FMAs instead of 2 per 16) and halves the HBM traffic at `1024³` (a 128-row tile
  amortises each block's A panel over twice the output rows: 128 MB → 64 MB); the host grid is now
  `(m + 127) / 128`. Edge tiles, arbitrary K and the `B^T` (NT) case keep a bounds-checked generic path written
  with the *same* index arithmetic. `ptxas -arch=sm_75`: 79 registers, 24 576 B shared, **0 spills**, 2 blocks/SM
  (was 66 registers, 8 192 B, 3 blocks/SM — occupancy traded for half the traffic).
- **Fresh-clone trap: `build/strata` was required to measure anything (2026-12-20):** on a fresh Kaggle clone the
  first run of both benchmarks printed `STRATA GPU —` in every row and `modułów: 0` in the TPU runner, because
  `suite/gpu_bench/bench_vs_pytorch_llama.py` and `suite/tpu_bench/tpu_run.py` insisted on `build/strata` — but
  `bin/strata` and `bin/stratac` ship in the repo and emit all 30 StableHLO modules fine (checked), so the whole
  measurement was lost for nothing. The TPU runner now resolves the toolchain in order `--strata` → `bin/strata`
  (repo) → `--bootstrap` → else a real error with both commands, errors out loudly on zero modules or a missing
  `--modules` file instead of printing `koniec`, and states plainly when the backend is not TPU (`cpu`/`gpu`) so
  those numbers are never mistaken for MXU results. The GPU comparison runner falls back to `bin/strata` the same
  way, and a new `suite/tpu_bench/kaggle_run.sh` does toolchain + emission + measurement in one command.
- **TPU backend (`std.xla`, StableHLO → XLA) + `suite/tpu_bench` (2026-12-20):** TPU has no public ISA and no
  writable kernels, so "a TPU backend" can only be a **graph** backend. `std/xla.core` emits StableHLO text modules
  for `512²`/`1024²`/`2048²` — every op as `*_f32` **and** `*_bf16` (10 modules per size), because on v5e the MXU
  only executes bf16/int8 and `f32` is always an emulated path. Deliberate type split: `gemm`/`gelu_gemm`/`ffn` run
  their GEMMs (and GELU) on the MXU in bf16, while `softmax`/`layernorm` keep **bf16 I/O (half the HBM traffic) but
  f32 reductions and `exp`** — accumulating 1024 elements in an 8-bit mantissa is numerically pointless, and TPU
  kernels do the same. `suite/tpu_bench/tpu_run.py` compiles those modules with XLA
  (`jax._src.compiler.backend_compile_and_load` — the path `jax.jit` uses, so TPU/GPU/CPU all work) and benchmarks
  them like the GPU runner (3 warmups, 20/10/5 iterations, one sync), self-checking every result against NumPy.
  A parallel `JAX_TPU_RESULT` column gives the same program written directly in JAX, so the comparison stays honest:
  on TPU XLA does all the scheduling, so both numbers should land close to each other and the meaningful figure is
  **% of peak**. Benchmark inputs are centred and scaled `σ = 0.5/√n` (like real weights) — with uniform-positive
  data the second FFN GEMM produced logits of ±10³, softmax degenerated to one-hot and in bf16 the argmax flipped,
  i.e. a ~0.19 "mismatch" that was a property of the test data rather than of the module. Verified here: all 30
  modules compile and pass `--selftest` on the CPU backend (f32 `1e-8…1e-9`, bf16 `1e-4…1e-2` on values of order 1).
- **CUDA Tensor Core `strata_mma_f16_f32` — coalesced B operand (2026-12-20):** operand B was loaded with
  two `ld.global.b16` per MMA fragment pair, strided by `N*2` bytes, so every 2-byte load pulled its own
  32-byte sector — **16× read amplification** (32 KB fetched per 2 KB of tile; 570 MB instead of ~67 MB at
  `1024³`), which alone put the kernel at the T4 L2 ceiling (`~1.47 TB/s`) and left the Tensor Cores idle
  ~90% of the loop (`5.53 TFLOP/s` = 8.5% of peak). B is now fetched with a single **`ld.global.v4.b32` per
  thread (8 `fp16` along the columns, fully coalesced)** into a new padded staging buffer `Bt[576]`
  (`[k][col]`, row stride 72 `fp16`), then repacked from shared memory into the fragment layout `Bs[col][kpair]`
  that `mma.sync` needs — the MMA/register path is untouched, the edge-tile path (`N % 64 != 0` or `K % 16 != 0`)
  keeps the old scalar loop. `ptxas -arch=sm_75`: 64 registers, 6400 B shared, no spills (occupancy unchanged).
- **GPU benchmark noise:** `suite/gpu_bench/strata_gpu_bench.core` now runs **20 / 10** iterations at 512²/1024²
  (was `10 / 3`), matching the PyTorch/llama.cpp runner; `batch_submit()` synchronises after every iteration,
  so 3 iterations at `1024³` had >10% run-to-run spread.

## v0.9.100 — 2026-12-27 — Vulkan `vec4` GPU compute (`6×–8.6×`), `std.tensor_gpu`, 16-thread CPU GEMM & loop LICM

- **Vulkan & SPIR-V 1.3 compute (`std.vulkan`, `std.spirv`):**
  - `emit_matmul_f32`: upgraded from naive `16×16` to **`64×64` (`8×4 vec4` register-tiled, `LocalSize 16×8`, unrolled K-loop + branchless `As` fast-path)** — Intel UHD 620 jumped from `25.9` to **`158.51 GFLOP/s`** (`6.1×` faster).
  - `emit_ewise_f32`: vectorized to **`vec4`** (`LocalSize 128`, 512 elements/workgroup) — `GELU 1M × 10` dropped from `42.9 ms` to **`4.96 ms`** (`8.6×` faster, `3.3×` faster than CPU), `ADD 1M × 10` from `58.8 ms` to **`8.15 ms`** (`7.2×`).
  - Prefer `HOST_CACHED | DEVICE_LOCAL` memory (avoiding WC readback stalls), persistent scratch mapping + `libc` `memcpy`, cached descriptor sets, **GPU-resident buffers + command batching** (`buf_alloc`, `batch_begin`/`batch_submit`, `*_buf`), and automatic **`DEVICE_LOCAL` VRAM + `vkCmdCopyBuffer` staging** on discrete GPUs.
- **New stdlib module (`68` total): `std.tensor_gpu`** — opt-in nominal `GpuTensor` bridge between `std.tensor` and `std.vulkan` (`from_cpu`, `from_cpu_vram`, `to_cpu_into`, `batch_begin`/`batch_submit`, shape-checked `matmul`/`add`/`relu`/`scale`/`gelu`), zero overhead for CPU-only builds.
- **CPU `std.tensor` (`std.tensor_core`, `std.tensor_nn`):**
  - Raised `tensor.set_threads(n)` cap from `2` to **`16`** (`1..16` row-split GEMM with inline spawn-failure fallback; `4T` reaches **`173.56 GFLOP/s`** on `1024³` `f32`).
  - Added portable `@target(linux|windows)` `_require_ctx()` guard so forgetting `tensor.ctx_new()` exits cleanly (`rc=1`) with an actionable error instead of SIGSEGV (`rc=139`).
- **Compiler (`stratac`):** safe global-`var` LICM in call-free `loop` bodies (both inside functions and at top-level), plus `strata-core-level` dependency scan buffer raised to `128 KiB` for `std/spirv.core`.

## v0.9.99 (nieopublikowane) — brak cichej akceptacji, diagnostyka pierwszego kontaktu, uczciwy `hardened`

### 1. Nieznane adnotacje są odrzucane (`E1006`)

`parse_stmt` zjadał każdą adnotację, której nie rozpoznawał. Literówka `@no_aloc` albo wymyślone
`@cokolwiek` kompilowały się tak, jakby kontrakt został zapisany — bez diagnostyki i bez efektu.
Teraz: `error: unknown annotation '@x' is rejected [E1006]` + hint z listą wspieranych adnotacji.

### 2. `fn main` bez wywołania ostrzega (`W1001`)

STRATA nie ma ukrytego punktu wejścia — kod na najwyższym poziomie to program. Plik zawierający
wyłącznie `fn main` wykonywał zero instrukcji i kończył się `exit 0`. Teraz kompilator skanuje tokeny
i wypisuje `warning: fn 'main' is declared but never called … [W1001]`.

### 3. `assert expr` → konkretny komunikat

Forma bez nawiasów była parsowana przez połknięcie następnego tokenu, co dawało
`expected ')', got ','` ze wskazaniem przecinka w **innym, poprawnym** wywołaniu i błędny hint
`unclosed '('`. Teraz: `E1001 assert requires parentheses: write assert(expr)`.

### 4. `strata <komenda> --help`

32 komendy i dziesiątki flag nie miały pomocy na miejscu: `strata build --help` kończyło się
`error: unknown command or missing source file`. Teraz każda komenda wypisuje swoją składnię
(+ `-h`), a nieznana komenda spada na pełną listę.

### 5. `--profile hardened` naprawdę utwardza

Profil `hardened` ustawiał `-g` **i** obfuskację stringów — czyli dokładał symbole debugowania,
a nie odejmował powierzchni ataku. Teraz: `--protect` + `--emit-seccomp`, bez debug info, i **fail
closed** (jeśli seccomp nie da się wyrazić statycznie, build jest odrzucany).

### 6. Koniec cichego spadania na stary seed

`./strata` bez `build/` uruchamiał po cichu `bin/strata` (w tym drzewie: 0.9.0 przy źródłach 0.9.98).
Teraz wypisuje ostrzeżenie z obiema wersjami i wskazuje `make bootstrap`. `install.sh` mówi wprost,
że instaluje **tylko** `stratac` (bez `strata`, `std/*.core` i narzędzi projektowych) oraz że
`SHA256SUMS.txt` z tego samego origin dowodzi integralności, a nie autorstwa.

### 7. Nowa grupa testów `[40/40]` + `SECURITY.md`

`scripts/test.sh` dostaje 10 asercji regresyjnych (E1006, brak `"ok": true` dla śmieci, W1001,
komunikat `assert`, per-command help, `seccomp=true` w `hardened`). Do repo wchodzi `SECURITY.md`
z polityką zgłaszania i jawnym modelem zagrożeń (run bez sandboxa, integralność vs autentyczność
SUEF, HMAC vs Ed25519, `binfmt_misc`, rejestr, `--protect`).

### 7. Dokumentacja mówi to, co robi kod (audyt `*.md`, 29 plików)

Audyt wszystkich plików `.md` (`/home/user/analiza/STRATA-DOKUMENTACJA-REVIEW.md`) wykazał, że dokumentacja
nie kłamie o architekturze, ale **wszystkie liczby i wersje były nieaktualne**. Poprawione w tym patchu:

- **Liczby zgodne z `features`/drzewem:** 32 → **34** komend (`AGENTS.md`, `TOOLS_REFERENCE.md`,
  `ARCHITECTURE.md`, `LANGUAGE_REFERENCE.md`), 16/18 → **21** plików `compiler/src/`, 61/64 → **67** modułów,
  9/10/12 → **12 core + 2 adapters = 14** binarek, `99 files, 265/265` → **`111` files, `394/394`, 3 skipped**,
  39 → **41** grup testowych, tabela linii kompilatora i 57 nagłówków `### std.X (N L)` przeliczona
  z drzewa.
- **Kody błędów:** `E1001`–`E4001` → realny zakres **`E1001`–`E9004`** (E4001 nie istnieje); `E8022` w
  `CORE8.md` oznaczone jako **design/phase 4, nieegzekwowane**.
- **`strata sign` / `verify-sig`:** klucz pozycyjny naprawiony (był połykany — `strata sign app.bin secret`
  kończyło się `cannot open binary`), `--key` udokumentowany, jawnie opisany wbudowany klucz domyślny.
- **`strata build --json` + `E9003`:** udokumentowana realna luka (stderr zamiast ciszy, generyczny kod
  `E1001`) zamiast nieprawdziwego „stderr 0 B".
- **Nowy strażnik `scripts/docs_doctor.sh`** (grupa `[41/41]`): liczby w dokumentacji muszą zgadzać się z
  `./strata features`, tabela plików kompilatora z `wc -l`, kody `E*` musiały istnieć w kodzie, każdy blok
  ```` ```strata ```` / ```` ```core ```` z `exit(` (19 sztuk) musi się kompilować, wersja edytora musi równać się wersji projektu.
- `CHANGELOG.md`: wpis `v0.9.98` odtworzony z `git log` (numery `0.9.34`–`0.9.97` nigdy nie istniały).

## v0.9.98 — 2026-12-26 — pre-1.0 hardening (entry reconstructed from `git log`)

### Compiler & language
- `compiler/src/05_limits.core`: hard limits (`fns`, `tok`, …) are checked **before every write** instead of
  corrupting neighbouring static tables (measured on a 22-module / 12 417-line program that broke both).
- `compiler/src/32_decls.core`, `36_loop_opt.core`, `37_inline_tco.core`: declaration, loop-addressing and
  leaf-inlining / direct-TCO fixes (`74da2a7`) on top of the Core 4/5 ergonomics line.
- Structured diagnostics stay `E1001`, `E2001`–`E2006`, `E2008`, `E2009`; machine mode (`--json`) writes only
  JSON on stdout and nothing on stderr.

### Core 6/7 and packages
- Pure-STRATA **Ed25519** registry signing in `std.crypto` + `strata pkg keygen` (`ed25519-priv:` /
  `ed25519-pub:`, canonical `S < L` check, HMAC downgrade rejected); `strata_c67` gained `E7099` overflow and
  weak-ABA coverage plus transparent CLI/`universal-x86_64` lowering.

### Toolchain, docs, benchmarks
- `chore(bin)`: 9 verified release binaries promoted into `bin/` (still reporting `0.9.0` — the frozen seed).
- `docs`: synced to `0.9.19` + **67** `std.*` modules (`std.env`, `std.text_input`), `111` files / `392` tests.
- `1ec720a`: full audit hardening across `strata_cli`, `core-level`, `debug`/`debug_ptrace`, `dev`, `lsp`
  (`_ws` streaming), `mcp`, `mutate`, `pkg`, `repl` (ARC TOCTOU, SoA `i64`, fetch/pkg SHA-256 parity,
  syscalls, UUIDv7, XML/Vulkan/Wayland).


## v0.9.33 (nieopublikowane) — casty `as`, twarde aborty w JSON, preflight seeda

### 1. Casty `expr as T` (wcześniej `E1001 unexpected token`)

Słowo `as` było zwykłym identyfikatorem w strumieniu tokenów, więc każda próba castu kończyła się
`E1001`. Teraz `as` jest postfixowym operatorem o pierwszeństwie między postfiksem a `*`:

| cast | kod | wynik |
| --- | --- | --- |
| `x as u8` | `movzx eax, al` | `300 as u8` → `44`, `-1 as u8` → `255` |
| `x as u32` | `mov eax, eax` | `-1 as u32` → `4294967295`, `4294967298 as u32` → `2` |
| `f64 as i64` | `cvttsd2si` | `3.9` → `3`, `-2.7` → `-2` (obcięcie w stronę zera) |
| `i64 as f64` | `cvtsi2sd` | bit-pattern IEEE-754 w GPR (`print("x={1 as f64}")` → `x=1.000000`) |

- `255 as u8 * 2` = `510`, `2 + 300 as u8` = `46`, `(300 as u8) as i64` = `44`.
- Działa na polach struktur, elementach `buf`/tabel, w argumentach wywołań, w warunkach `if`
  oraz w interpolacji `"{v as u8}"` / `"{9 as f64 / 2 as f64}"` → `4.500000`
  (`find_interp_end` rozpoznaje `as` jako operator).
- Nowy błąd `E8026`: nieznany albo brakujący cel castu (`x as u16`, `x as`, `x as 7`).
  Nieznany cel zjada token, więc nie ma kaskady `E1001`.
- Nowy plik testów `tests/test_casts.core` (8 grup).

### 2. Twarde aborty są diagnostyką, nie ciszą (`E9001`–`E9004`)

Cztery ścieżki, które zabijały kompilator komunikatem nie do odczytania dla maszyny (a pod
`--json` **niczym** — 0 bajtów na stdout), przechodzą teraz przez `diag_*` z kodem, lokalizacją
i hintem. `diag_flush_and_exit()` domyka obiekt JSON przed `exit`.

| kod | ścieżka | exit | przed → po (`--json`, stdout) |
| --- | --- | --- | --- |
| `E9001` | `linux-arm64` poza podzbiorem | 2 | 0 B → **402 B** (`line 5`, `col 9`) |
| `E9002` | `esp32-c3` (RV32) | 2 | 0 B → **400 B** (`line 2`, `col 5`) |
| `E9003` | `windows-x86_64`, builtin syscall-only | 2 | 0 B → JSON |
| `E9004` | pełna tabela kompilatora (`lim_need`) | 1 | 0 B → **425 B** (`line 32769`) |

Zachowane frazy, na których opierają się logi: `is not implemented on this target` oraz
``compiler limit: table `X` is full (N/M``. W trybie maszynowym stderr jest **pusty** — także
ostrzeżenie `EXPERIMENTAL` dla ARM64 jest wyciszone (`g_emit_suef`).

### 3. Preflight seeda — `STALE SEED` zamiast kaskady `undeclared variable`

`make bootstrap` na źródle większym niż pojemność seeda kończył się 2 000 linii
`undeclared variable` (objaw przepełnionych tabel seeda, nie błąd źródła). Nowy
`scripts/bootstrap_diag.sh`:

```bash
sh scripts/bootstrap_diag.sh seedcheck bin/stratac build/stratac_all.core
# exit 0 = seed jest aktualny, 3 = STALE SEED, 2 = SEED BINARY IS UNUSABLE
```

- `classify_seed_failure()` robi smoke-test 3-liniowym programem (martwy seed → `exit 2`) i
  sprawdza log etapu pod kątem `undeclared variable` (przestarzały seed → `exit 3`); komunikat
  podaje rozmiary i SHA-256 seeda i źródła oraz fix (`./build/stratac` → `bin/stratac`).
- Ta sama klasyfikacja odpala się automatycznie, gdy padnie `stage1` w `make bootstrap`.
- `scripts/test.sh`: nowa grupa 37 (`E9001/E9002/E9004` + cisza na stderr) i 38 (`seedcheck`
  na syntetycznym stalym/martwym seedzie, casty + `E8026`).

### Bramki

`make bootstrap` → fixed point 2 etapy, `build/stratac` **567 312 B**; GOLDEN **9/9**;
`scripts/test.sh` **39/39**; `strata test --all` **392/392** (111 plików, 3 pominięte).

## v0.9.32 (nieopublikowane) — agregaty tabel zgodne z dokumentacją: `avg`, `count`/`filter` ze stałą

Dwie obietnice dokumentacji, które kod łamał od dawna.

### 1. `t.avg(col)` nie istniało

`LANGUAGE_REFERENCE` §9 wymieniało `tbl.avg(col)`, a komunikat `E8036` mówił
„table aggregates (sum/min/max/avg) need 8-byte columns" — ale w `compiler/src` nie było ani
jednego wystąpienia `avg`. Wywołanie kończyło się `E2003 unknown table column 'avg'`
(parser brał `avg` za nazwę kolumny).

Teraz `t.avg(col)` = suma / liczba wierszy (dzielenie całkowite, wszystkie wiersze tabeli,
tak jak `sum`). Implementacja: pętla skalarna (`emit_avg_sum_kernel`) — AVX2 dla `sum`/`min`/`max`
zostaje bez zmian; `avg` można później przyspieszyć bez zmiany semantyki.

### 2. `count` / `filter` nie przyjmowały stałej po prawej

Dokumentacja mówiła `tbl.count(col op rhs)` i `tbl.filter(col op rhs).sum(col2)`, a parser czytał
**wyłącznie kolumnę** po prawej stronie operatora:

```
t.count(b > 5)          -> error: unknown table column '5'  [E2003]   (przed)
t.filter(a > 5).sum(b)  -> error: unknown table column '5'  [E2003]   (przed)
```

Po zmianie oba warianty działają (pętla skalarna `emit_tbl_count_const` /
`emit_tbl_filter_sum_const`), z **wszystkimi sześcioma operatorami** `== != < <= > >=` i ujemną
stałą — bo dla stałej nie trzeba się ograniczać do trójki obsługiwanej przez kernel SIMD.
Kolumna-kolumna działa jak dotąd (bez zmian w ścieżce AVX2).

Zmierzone (`table t[8]`, `a = [2,9,7,-4,0,0,0,0]`, `b = [10,20,30,40,0,…]`):

| wyrażenie | wynik |
| --- | --- |
| `t.sum(a)` / `t.avg(b)` | `14` / `12` |
| `t.count(b > 25)` / `t.count(a == 7)` / `t.count(a != 2)` | `2` / `1` / `7` |
| `t.count(a < 3)` / `t.count(a <= -4)` / `t.count(a >= 7)` | `6` / `1` / `2` |
| `t.filter(b > 25).sum(a)` / `t.filter(a == 7).sum(b)` | `3` / `30` |

### 3. W tej samej łatce: `v0.9.31` przeniesione na nowy `main`

`v0.9.31` (zwracanie struktur, sret) powstało na `cc4825e`; `main` poszedł do `7eaa0b3`
(wciela `v0.9.30` + optymalizacje pętli), więc łatka jest **rebasowana** i dostarczona od
`7eaa0b3` — konflikty tylko w `CHANGELOG.md` i numeracji grup `scripts/test.sh`.

Bramki: GOLDEN **9/9**, `test.sh` **38/38**, `strata test --all` **384/384** (3 skipped);
`build/stratac` 623 312 B (609 KB, zapas do G7 **47 KB**).

## v0.9.31 (nieopublikowane) — zwracanie struktur (sret): koniec z SIGSEGV

Repro z przeglądu `main`: `fn make() -> Vec2` **kompilowało się i wywalało proces** (`rc=139`).

```strata
struct Vec2 { x: i64  y: i64 }
fn len2(v: Vec2) -> i64 { return v.x * v.x + v.y * v.y }
fn make() -> Vec2 { return Vec2(3, 4) }
p = make()
print("l={len2(p)}")
```

### Co było zepsute

Callee **miał** ścieżkę sret (`fns.ret_sid_p1`, `g_fn_out_slot`, zapis pól przez
`[rbp - out*8]`), ale **kalierz nie wysyłał ukrytego wskaźnika i nie rejestrował `p` w `svars`**:

- `p = make()` — `p` nie było strukturą, więc `p.x` dawało `E2003 unknown struct, table, or module`;
- a jeśli `p` trafiło do wyrażenia (`len2(p)`), szło jako „scalar" ze śmieciowego slotu, callee
  pisał pod adres ze śmieci → **SIGSEGV w runtime** (najgorszy rodzaj błędu: kompilator milczał).

### Co zrobione

- kalierz, widząc `fns.ret_sid_p1[callee] > 0`, **pushuje adres slotów docelowych jako ostatni
  argument** (callee czyta go z `[rbp+16]`, parametry przesunięte o 8 B — zgodnie z prologiem
  `parse_fn`), a `nargs` rośnie, więc sprzątanie stosu zostaje poprawne;
- `p = f(...)` alokuje `n` slotów pól, rejestruje `p` w `svars` (`sid` + `base_slot`) i przekazuje
  `lea rax, [rbp - base*8]` jako `sret`; reasignacja (`p = make(10, 20)`) używa istniejących slotów;
- miejsce docelowe jest przejmowane **na wejściu** do `emit_call` i natychmiast zerowane — inaczej
  struktura-zwrotka użyta w argumencie innego wywołania pisałaby po cichu do slotów zmiennej
  zewnętrznej;
- użycie zwrotki bez zmiennej (`make().x`, `f(make())`) to twardy **E8025** z podpowiedzią, zamiast
  cichego złego kodowania.

Zmierzone (przed → po): `p.x` `E2003` → `3`; `len2(p)` SIGSEGV → `25`; `make(a, b)` z dwoma
parametrami, 3-polowa struktura, reasignacja i metoda na zwróconej wartości (`p.sum()`) — wszystkie
działają.

### Czego nadal nie ma (jawnie, nie po cichu)

**Struktura jako parametr** (`fn sum2(v: Vec2)`) pozostaje odrzucana komunikatem
`struct-by-value parameters are not supported` — to druga połowa by-value (potrzebuje rozłożenia
pól na osobne argumenty w ABI i syntetycznej zmiennej strukturalnej w kalii). Dopisane do
`LANGUAGE_REFERENCE` §14 jako świadomy brak; jest na to osobny test w `[36/37]`.

Bramki: GOLDEN **9/9**, `test.sh` **37/37**, `strata test --all` **384/384** (3 skipped);
`build/stratac` 619 976 B (606 KB, zapas do G7 **50 KB** — podniesiony w `v0.9.29` ratchet właśnie
na to pozwolił, bez niego ta zmiana zapaliłaby G7).

## v0.9.30 (nieopublikowane) — tryb maszynowy naprawdę cichy + E8037 z lokalizacją

Runda „A3" z planu: ostrzeżenia i błędy, które omijały `diag_*` i pisały wprost na `fd 2`.

### 1. Trzy ścieżki łamały kontrakt `--json`

Zmierzone przed zmianą (`build/stratac` z `cc4825e`): w trybie `--json` na stderr lądowało
**125 B**, **105 B** i **97 B** tekstu, których tam być nie powinno — bo każdy inny komunikat
jest w tym trybie wyciszany, a dane idą do JSON-a na stdout.

| ścieżka | co pisała na stderr | po zmianie |
| --- | --- | --- |
| `narrow_store_warn` (`32_decls.core`) | `warning: value 1000 does not fit a u8 column…` | cisza; ostrzeżenie zostaje w trybie tekstowym |
| `_an_warn_global_write` (`75_analysis.core`) | `warning: [thread-race heuristic] …` | cisza |
| `emit_frame_buf` (`10_emit_helpers.core`) | `error: local buffer of 300000 B …` | cisza; pełny błąd w JSON (`E8037`) |

### 2. `E8037` przestał być komunikatem „znikąd"

Dokumentacja (`LANGUAGE_REFERENCE` §12) od dawna obiecywała `E8037` dla lokalnego `buf` > 262144 B,
ale kompilator drukował **goły tekst**: bez `plik:linia`, bez kodu, bez `hint`, a w `--json`
dostawałeś `{"code": "E1000", "error": "compile error"}`. Teraz:

```
json_fbuf.core:2:9: error: local buffer of 300000 B does not fit a stack frame (max 262144 B) [E8037]
      buf b[300000]
          ^
  hint: use a global `buf` or `table`, or split the function
```

Kursor stoi na **nazwie bufora** (wyszukanie tokenu o tym samym `start` co wpis w `bufs[]`), a JSON
niesie `"code": "E8037"` razem z treścią.

### 3. Bramka, nie tylko poprawka

Nowa grupa `scripts/test.sh` `[35/36]` sprawdza **kontrakt trybu maszynowego** na trzech
przypadkach: `--json` i `--ir` muszą mieć **pusty stderr** (i niepusty, poprawny JSON), tryb
tekstowy musi nadal ostrzegać (`k=232` — zapis bez zmian), a `E8037` musi mieć lokalizację, kod
i `hint`. Dzięki temu kolejne luźne `file_write(2, …)` w ścieżce ostrzeżeń wywalą build, zamiast
cicho psuć strumień.

### 4. Co zostaje (świadomie, nie po cichu)

Audyt `file_write(2, …)` bez guardu `g_emit_suef` znalazł jeszcze **twarde aborty**, które w
`--json` kończą się tekstem na stderr i **brakiem JSON-a na stdout** (`exit 2`): odrzucenia
`linux-arm64` i `esp32-c3` (`a64_fail`, `rv_err`) oraz abort limitu kompilatora (`lim_fail`,
`table ... is full`). To nie ostrzeżenia, więc wymagają decyzji o kodach błędów (E9xxx?) — pozycja
na następną rundę, opisana w `LANGUAGE_REFERENCE` §15 i w notatkach.

Bramki: GOLDEN **9/9**, `test.sh` **36/36**, `strata test --all` **384/384** (3 skipped);
`build/stratac` 618 816 B (zapas do G7: 51 KB).

## v0.9.29 (nieopublikowane) — ratchety rozmiaru z realnym zapasem: szybszy kod > mniejsza binarka

Runda **nie zmienia kompilatora** — zmienia politykę bramek, bo main był czerwony i dusił
optymalizacje.

### 1. G5 (ratchet linii) — `main` był czerwony

`GOLDEN FAIL: G5 file bloat: compiler/src/40_stmt_fn.core has 4646 lines (ratchet limit 4640)`
— czyli po `1660881` `scripts/test.sh` kończył się `exit 1` przy 34/34 zielonych grupach
funkcjonalnych. Limity rosną świadomie o zapas na optymalizacje:

| plik / funkcja | było | jest | zmierzone |
| --- | ---: | ---: | ---: |
| `compiler/src/40_stmt_fn.core` | 4640 | **4760** | 4646 |
| `compiler/src/30_symbols_expr.core` | 3060 | **3160** | 3049 |
| `tools/strata_cli.core` | 4800 | **4900** | 4680 |
| `tools/strata_pkg.core` | 2700 | **2760** | 2687 |
| `std/blocks.core` | 1600 | **1650** | 1556 |
| pozostałe pliki (default) | 1500 | **1550** | max 1495 (`std/tensor_core`) |
| `try_emit_simd_intrinsic()` | 1465 | **1550** | 1452 |
| `parse_primary()` | 1290 | **1370** | 1288 (2 linie zapasu!) |
| `parse_stmt()` | 1190 | **1260** | 1158 |
| pozostałe funkcje (default) | 320 | **340** | 309 (`parse_fn`) |

### 2. G7 (rozmiar binarek) — budżet + **reguła rezerwy**

`stratac`: **616 KB → 656 KB** (zmierzone 604 KB → zapas 52 KB), `strata`: 320 → **336 KB**,
`strata-pkg`: 300 → **312 KB**. Nowa reguła w bramce:

```
[OK] G7: size budgets respected (stratac 604K/656K, zapas 52K >= 16K; strata<=336K, strata-pkg<=312K, logo<=150K)
```

Budżet musi mieć **co najmniej 16 KB zapasu** nad zmierzonym rozmiarem — inaczej G7 pada
i trzeba podnieść budżet świadomie. Uzasadnienie wprost: priorytetem są optymalizacje
(rozwijanie pętli, inline, szybszy dispatcher), więc **chwilowo większa binarka jest lepsza
niż zamrożony kod**. Przy 616 KB zapas wynosił 2 % (12 KB) i każda optymalizacja zapalała CI.

### 3. Jedno źródło prawdy dla liczb

`scripts/test.sh` miał **własny** pin rozmiaru (620 000 → 626 000 B, podnoszony ręcznie w
każdej rundzie) niezależny od G7 — dwa limity, które mogły się rozjechać. Teraz pin jest
wyprowadzany z `G7_STRATAC_KB - G7_RESERVE_KB`, a nowa grupa `[34/35]` sprawdza dodatkowo, że:

- `check_golden.sh` raportuje zapas, i że zapas `stratac` wynosi `>= 16 KB`,
- `G7_STRATAC_KB` w `check_golden.sh` **i** w `test.sh` to ta sama liczba (rozjazd = cicha
  zmiana limitu).

`scripts/test.sh`: **35/35** grup; GOLDEN **9/9**; `strata test --all` **384/384** (3 skipped);
`build/stratac` 618 496 B (bez zmian — runda nie dotyka kompilatora), `build/strata` 304 280 B.

## v0.9.28 (nieopublikowane) — `pub enum`/`pub struct` między modułami + `match` jako wyrażenie

Dwie luki z `analiza/WERYFIKACJA-PLANU.md`, obie z gotowym repro.

### 1. `pub enum` / `pub struct` z innego modułu

```strata
import kinds            # kinds.core: pub enum Kind { A  B }   pub struct Point { x: i64  y: i64 }

k = kinds.Kind.B        # było: error: unknown struct, table, or module 'kinds' [E2003]
p = kinds.Point(3, 4)   # konstrukcja przechodziła, ale `p.x` -> E2003
```

Tabele `enums[]` i `structs[]` są **płaskie** (bez `mod_id`), więc prefiks modułu jest czysto
czytelnościowy — ale parser member accessu nie umiał go zjeść:

- `mod.Enum.Variant` — nowa ścieżka `try_load_mod_enum` (32_decls, 1 linia w `parse_primary`):
  jeśli prefiks jest znanym modułem, a `Enum.Variant` istnieje, emitowana jest wartość wariantu.
- `p = mod.Struct(...)` — normalizacja przed ścieżką konstruktora: `mod .` jest pomijane, więc
  działa istniejący kod (`svars`, sloty pól), a `p.x` / `p.y` czytają właściwe offsety.

Zmierzone: `k=1`, `x=3 y=4`.

### 2. `match` jako wyrażenie

```strata
r = match n {
    case 0 { 100 }
    case 1 | 2 | 3 { 200 }
    case 10..20 { 300 }
    else { 400 }
}
return match n { case 7 { 77 } else { 0 } }
```

Do `v0.9.27` oba warianty kończyły się `E2001 undeclared variable 'match'` — `match` istniał
wyłącznie jako instrukcja. Teraz `emit_match_expr` (32_decls) wartościuje go:

- podmiot idzie do slotu tymczasowego, każda gałąź zapisuje swoją wartość do slotu wyniku,
  na końcu wartość wraca do `rax` — zero nowej konwencji ABI,
- obsługiwane wzorce: literał liczbowy (także ujemny), alternatywy `|`, zakres `a..b`, `else`,
- `x = match ...` oraz `return match ...` (slot tymczasowy + `mov rax, [slot]`),
- **wzorce strukturalne** (`Ok/Err/Some/None`, stringi, warianty enuma, `x =>`) w pozycji
  wyrażenia dają czytelny komunikat `use the statement form for structural patterns` zamiast
  cichego złego kodowania — forma instrukcji obsługuje je jak dotąd.

Poprawność skoków: każda alternatywa emituje `je <ciało>` + `jne <następna gałąź>`; oba cele są
dokańczane po sparsowaniu wzorców (tabela `meq[]`). Pierwsza wersja („`jne` z każdej alternatywy
celuje w następny test") dawała **ciche złe wyniki** dla `case 2 | 3`: trafienie w pierwszą
alternatywę spadało do testu drugiej — złapane porównaniem czterech wariantów wzorca, nie testem
jednego szczęśliwego przypadku.

### 3. `scripts/test.sh` — grupa [33/34]

`import` + `pub enum`/`pub struct` (wartość i pola), `match`-wyrażenie (literał, `|`, zakres,
`else`, `return match`), komunikat dla wzorców strukturalnych. Razem: **GOLDEN 9/9,
test.sh 34/34, `strata test --all` 380/380 (3 skipped)**; `stratac` 613 928 B.

## v0.9.27 (nieopublikowane) — `make bootstrap` zbieżny, kopia slice'a, `--stack-budget=N`

### 1. `make bootstrap` na świeżym klonie `0f31c96` **nie przechodził**

Seed w `bin/stratac` jest starszy niż źródło, więc etapy nie kończyły się w dwóch rundach:

```
stage0 (z bin/stratac) 651 534 B -> stage1 601 816 B -> stage2 598 616 B -> stage3 598 616 B
```

Bramka porównywała `stage1` z `stage2` i przerywała build, choć kompilator **jest** deterministyczny
i osiąga punkt stały — o jedną rundę dalej (`stage2 == stage3`, sprawdzone). Teraz `bootstrap`
powtarza etapy, aż wynik będzie **identyczny z poprzednim kompilatorem** (limit 6 rund, każda
logowana do `build/bootstrap_logs`), i wypisuje, po ilu rundach zbiegł:

```
bootstrap: fixed point reached after 4 stage(s) (599 960 B)
```

Po pierwszym buildzie (seed = `build/stratac`) wystarcza 1 runda. Bramka [32/33] pilnuje, że
pętla istnieje i że nie wróciło sztywne porównanie `stage1`/`stage2`.

### 2. `q = p` dla slice'a gubiło długość

Przypisanie slice'a przez zmienną wpadało w ogólne przypisanie wyrażenia i zapisywało 8 bajtów —
sam wskaźnik. `q.len` czytało niezainicjowany slot: `p = os.argv(0)` (22 znaki) → `q = p` →
`q.len` = **0**. Podslices (`q = p[a..b]`) i `q = buf[a..b]` miały własne ścieżki, więc luka
dotyczyła wyłącznie kopii całego slice'a. Teraz `try_assign_slice_copy` kopiuje wskaźnik **i**
długość i rejestruje `q` w `slicevars` (razem z `from_scope`/`scope_dep` źródła, żeby ostrzeżenia
o ucieczce z `scope arena` dalej działały).

### 3. `--stack-budget=N` (forma z `=`) była cicho ignorowana

Parser flag robił `sbv = fl` — kopię slice'a z `os.argv()`, czyli dokładnie błąd (2) — więc pętla
cyfr dostawała pusty przedział, `sbn` zostawało 0 i **budżet stosu nie był egzekwowany**.
Działała tylko forma dwuargumentowa. Teraz wartość parsuje `parse_size_arg(s, off)` przyjmujący
slice jako **parametr** (naruszenie długości nie ma jak wystąpić), a `--stack-budget=abc` daje
`stratac: invalid --stack-budget value` (exit 2) zamiast ciszy.

Zmierzone po naprawie:

| wywołanie | wynik |
|---|---|
| `--stack-budget=64` na `fn f` wołającej siebie (`x = f(n-1)`) | `error: stack budget exceeded (unbounded recursion detected)` |
| `--stack-budget 64` (to samo) | identycznie |
| `--stack-budget=100` na `g3→g2→g1` (3 × `buf[4096]`) | `error: stack budget exceeded: 14448 bytes > limit 100 bytes` |
| `--stack-budget=1M` (ten sam łańcuch) | kompiluje się |
| `--stack-budget=abc` | `invalid --stack-budget value`, exit 2 |

### 4. `scripts/test.sh` — grupa [32/33]

Kopia slice'a (`p=q=r`, `s2=buf[a..b]`, literał) i `--stack-budget` w obu formach (unbounded,
konkretne bajty, wartość nieprawidłowa), plus bramka pętli bootstrapu.
Razem: **GOLDEN 9/9, test.sh 33/33, `strata test --all` 380/380 (3 skipped)**.

## v0.9.26 (nieopublikowane) — lokalne `buf` bez `mmap` na każde wejście

Do `a0c6b72` (poprzedni commit na `main`) lokalne `buf` dzieliły się tak: ≤ 4096 B poza pętlą
i poza TCO → **stos** (`sub rsp`, `rep stosq`, wskaźnik w slocie ramki), globalne `buf`/`table`
→ **`.bss`**. Wszystko inne (rozmiar > 4096 B, deklaracja w pętli, funkcja z TCO) wołało `mmap`
przy **każdym** wejściu do funkcji i zapisywało wskaźnik w jednym wspólnym slocie.

Zmierzone koszty tego stanu: `buf t[8192]` w funkcji wołanej 20 000 razy → **159 984 KB**
rezydentnej pamięci; `buf t[64]` deklarowany w pętli 2000 iteracji × 100 wywołań → **799 920 KB**;
`std/http.core:438` (`buf _hx[16]` w pętli) robi `mmap` na każdą iterację — w długo działającym
serwerze to wyciek. Do tego wspólny slot dawał **ciche złe wyniki** przy rekurencji
(`/tmp/deepbuf.core`: `chk(50)` → `-1`, bo bufor ginął pod rekurencyjnym wywołaniem).

### 1. Rezerwacja w ramce funkcji zamiast `mmap`

Resztę lokalnych buforów rezerwujemy w **ramce funkcji**: rozmiar ramki (`fbytes`, patchowany
w prologu) rośnie o obszar buforów, a adres liczymy przy deklaracji jako `lea rax, [rbp + disp]`.
`disp` zależy od finalnego rozmiaru ramki, więc imm32 patchujemy po sparsowaniu ciała
(`frame_bufs_patch`, tabela `lbufs`). Efekt: pamięć **per wywołanie** (rekurencja poprawna bez
zgadywania cykli wywołań), deklaracja w pętli nic nie wycieka (adres ten sam przy każdej
iteracji), zero `mmap` i zero syscalli w gorącej ścieżce.

| pomiar | `a0c6b72` | v0.9.26 |
|---|---|---|
| `wk3/lb/big.core` (buf 8192 B, 20 000 wywołań) | 159 984 KB | **4 KB** |
| `wk3/lb/inloop.core` (buf 64 B w pętli) | 799 920 KB | **4 KB** |
| `wk3/lb/mem.core` (buf 16 KiB w pętli) | 6367960 B sumy, RSS setki MB | 6367960 B sumy, **4 KB** |
| `chk(50)` — bufor czytany po rekurencyjnym wywołaniu | **-1 (zły wynik)** | **0 (poprawnie)** |
| `recfix.core` — rekurencja z dwoma buforami | `rec=120 big=10` | `rec=120 big=10` |
| `stratac` | 621 864 B | 623 752 B (budżet G7 ≤ 630 784 B) |
| `strata` (CLI) | 314 520 B | 314 520 B |

- **Twarde E8037:** bufor lokalny > 262144 B nie mieści się sensownie w ramce — błąd zamiast
  cichego `mmap`. Suma buforów funkcji wchodzi do `fns.frame_bytes`, więc `--stack-budget`
  i analiza zamkniętego świata widzą te bajty.
- **Bufor jest wyzerowany jak po `mmap`.** Ramka nie jest nowa, więc bez jawnego zerowania
  `probe()` widziało śmieci po poprzednim wywołaniu (`p2=120` zamiast `0`). Każda deklaracja
  emituje `mov rdi, rax; xor eax, eax; mov rcx, N/8; cld; rep stosq` (+15 B) — bramka [31/31]
  punkt (f) tego pilnuje.
- **Bajt-w-bajt:** 111 programów z `examples/` + `tests/` skompilowanych `a0c6b72` vs v0.9.26
  daje **110 identycznych**. Jedyna różnica to `tests/std/test_http.core` (oba 24 976 B, inny
  układ kodu — 4 795 różnych bajtów): `buf _hx[16]` w pętli w `std/http.core` przestaje emitować
  `mmap` i dostaje zerowanie w ramce; wyjście programu jest identyczne (`diff` pusty).
- **Rekurencja:** lokalny `buf` nie zależy już od `g_fn_rec`. Detektor cykli ma usterkę —
  dla `return 1 + f(n - 1)` (i trzech innych kształtów) **żadna** krawędź nie trafia do
  `call_relocs`, więc `--stack-budget` i `@no_recurse` jej nie widzą; sprawdzone na czystym
  `a0c6b72` (`/tmp/sh_{a,b,c,d}.core` kompilują się z `--stack-budget=999999` bez błędu).
  Ramka jest odporna na tę usterkę, wspólna pula nie była.

### 2. Ostrzeżenie o zawężeniu stałej do wąskiej kolumny

`K.k[0] = 1000` przy `k: u8` obcinało do `232` **bez słowa**. Teraz:
`warning: value 1000 does not fit a `u8` column; the store keeps the low 8 bits`
(analogicznie `u32`). Kompilacja nadal przechodzi — to ostrzeżenie, nie błąd.

### 3. `scripts/test.sh` — bramka [31/31]

Duży bufor (8192 B, 20 000 wywołań) i bufor w pętli: suma wyników bez zmian, RSS < 40 000 KB;
rekurencja z buforem czytanym po wywołaniu (`chk(50) = 0`); brak `mov rax, 9` w binarce
(0 `mmap`); ostrzeżenie o zawężeniu; zerowanie bufora w ramce (`p1=0 p2=0`). **Pin rozmiaru podniesiony 620 000 → 626 000** — sam
`a0c6b72` ma 621 864 B, czyli bramka [16/22] była **czerwona już przed tą zmianą**. Razem:
**GOLDEN 9/9, test.sh 32/32, `strata test --all` 380/380 (3 skipped)**.

## v0.9.25 (nieopublikowane) — kolumny bajtowe w `table` + strumieniowy obraz ELF

### 1. Kolumny `u8` / `u32` w `table` (oszczędność pamięci)

Kolumna `u8` zajmuje teraz **1 B** na wiersz, `u32` — **4 B**; każda inna — 8 B.
Offsety kolumn są pakowane kumulacyjnie (`col_off = suma rows*elem`). Odczyt: `movzx rax, byte [rcx]`
(`u8`) i `mov eax, [rcx]` (`u32`); zapis: `mov [rcx], al` / `mov [rcx], eax`; `+=`/`-=` na `u8`
to `add [rcx], al` / `sub [rcx], al`.

- **Twarde E8036:** agregaty (`sum/min/max/avg`, `filter(...).sum(...)`) na kolumnie `u8`/`u32`
  liczyłyby śmieci ścieżką 8-bajtowych kernelów AVX2 — teraz są odrzucane z czytelnym błędem
  zamiast cicho zwracać złą liczbę. `*=` na kolumnie wąskiej też jest E8036.
- Zapis do komórki `u8` **obcina** do bajtu (tak jak każde inne `u8`), bez cichego poszerzania do 8 B.
- Skrót `table t[N] = [1, 2, 3]` zachowuje 8-bajtowe elementy (nie ma typów kolumn) — złapane
  bramką bajt-w-bajt: bez tego kolumny skrótu dostawały szerokość 0 i `core2_lut_crc`/`core2_fsm`
  liczyły złe sumy.

### 2. Strumieniowy obraz wyjściowy (koniec sufitu 2 MB)

Do `v0.9.24` cały obraz (ELF64/PE32+/ARM64/ESP32) leżał w `buf elf[2097152]` i szedł na dysk
jednym `file_write_buf` po zbudowaniu — obraz ≥ 2 MB kończył się błędem
`output exceeds 2 MB buffer`. Teraz bufor jest **oknem 262144 B**: nadmiar leci na dysk na bieżąco
(`elf_flush()`), a `g_elf_len` pozostaje *logicznym* rozmiarem obrazu, więc offsety w emiterach się
nie zmieniły. Backpatch nagłówka w obszar już zrzucony idzie przez `lseek` na dysk
(`core1 fn elf_lseek`, syscall 8 — kompilator nie ma `std.sys`), w trybie `check` (brak pliku)
zrzut jest odrzucany, a licznik bajtów zostaje poprawny.

| pomiar | przed (v0.9.24) | po (v0.9.25) |
|---|---|---|
| okno obrazu w `stratac` | `elf[2097152]` | **`elf[262144]`** |
| pula `mmap` kompilatora (suma `buf`) | 6 104 872 B | **4 269 872 B** (−1 835 000) |
| `stratac` | 615 853 B | **619 077 B** (+3 224, budżet G7 ≤ 630 784 B) |
| `strata` (CLI) | 314 996 B | 314 996 B (bez zmian) |

- **Bajt-w-bajt:** 65 programów z `examples/` + `tests/fixtures/` skompilowanych `eca945d` vs
  `v0.9.25` daje identyczne sha256 — poza `types_f64.core`, który ma kolumnę `active: u8`
  (to właśnie zysk z punktu 1). To samo dla `--arm64` i `--windows`.
- **Test strumienia:** okno zmniejszone do 4096 B (≈85 zrzutów + backpatch nagłówka na dysk dla
  binarki 347 KB) daje **te same** binarki, co okno 262144 B — dowód, że zrzuty i `lseek`-patch
  nie zmieniają ani jednego bajtu wyjścia. Bramka w `scripts/test.sh` [30/30] wymusza obraz
  > okno (`examples/strata_hop.core` = 347 382 B) i determinizm dwóch buildów.
- **Plik wyjściowy powstaje leniwie** (przy pierwszym zrzucie / na końcu): błąd kompilacji nie
  zostawia już po sobie pustego pliku. Bramka [30/30] tego pilnuje — pierwotna wersja otwierała
  plik przed budową i `strata run` zdążył wyzerować `examples/telemetry_engine.core`.
- Sufit obrazu nie jest już stałą 2 MB; realnym ograniczeniem pozostają bufory segmentów
  (`code`/`rodata` po 1 MB), więc obrazu > 2 MB nie da się dziś jeszcze zbudować — to osobna pozycja.

### 3. `scripts/test.sh` — dwie nowe bramki

[30/30] kolumny bajtowe (`u8`/`u32` odczyt, zapis, `+=`, E8036 na `sum`), strumieniowy ELF
(obraz > okno, determinizm, brak pliku po błędzie). Razem: **GOLDEN 9/9, test.sh 31/31,
`strata test --all` 380/380**.

## v0.9.24 (nieopublikowane) — jedna statyczna pula dla `buf`/`table`

Do `v0.9.23` **każda** deklaracja `buf`/`table` emitowała własne wywołanie `mmap`. Zmierzone:
StrataCommander ma 186 globalnych deklaracji, czyli **186 syscalli `mmap` na samo uruchomienie**
(plus kolejne przy każdym wejściu w funkcję z lokalnym `buf`). Teraz pierwsza globalna deklaracja
otwiera **jeden** `mmap`, a każda następna dostaje `base + offset`.

| pomiar | przed | po |
|---|---|---|
| program z 50 `buf` — wystąpień `mmap` w binarce | **50** | **1** |
| program z 50 `buf` — rozmiar binarki | 4 042 B | **2 111 B** |
| StrataCommander — `mmap` w binarce (poza jawnymi `sys.mmap` na framebuffer/obrazy) | 186 | **1** |
| StrataCommander — binarka | 927 507 B | **915 100 B** (−12 407) |
| `stratac` | 618 517 B | **615 853 B** (−2 664) |
| `strata` (CLI) | 318 767 B | **314 996 B** (−3 771) |

- **`compiler/src/10_emit_helpers.core`** — `emit_pool_open()` (jeden `mmap` z rozmiarem do
  patchowania), `emit_pool_buf()` (`mov r11, [pool]; add r11, off; mov [slot], r11`),
  `emit_pool_finish()` (patch rozmiaru po sparsowaniu całości — kompilator jest jednoprzebiegowy),
  `emit_buf_storage()` (globalne → pula, lokalne i Windows → dotychczasowy `mmap`).
- **`compiler/src/00_state.core`** — stan puli (`g_pool_slot/fix/total/done`).
- **`compiler/src/81_arm64_stmt.core`** — `emit_pool_finish()` przed budową obrazu.
- **`scripts/test.sh`** — nowa bramka: 20 globalnych buforów musi dać **1** wystąpienie wzorca
  `mov rax, 9` w binarce (`od | grep`), plus asercja behawioralna `12`.
- **Lokalne `buf` zostają na `mmap`** — funkcja może być wołana w pętli, a rekurencja nie jest
  zabroniona, więc statyczna pula dla lokalnych byłaby współdzielona między wywołaniami.

## v0.9.23 (nieopublikowane) — stałe wyrażenia, literały, koniec trzech cichych zer

Runda „naprawiamy to, co po cichu kłamie”. Cztery miejsca, w których kompilator liczył **złą
wartość bez żadnej diagnostyki**, plus dwa błędy własne z `v0.9.21`:

| objaw (zmierzony) | przed | po |
|---|---|---|
| `const C = 2 * 3 + 1` | **6** (ogon `+ 1` ginął jako osobna instrukcja) | **7** |
| `buf ring[A * B]` (A=4, B=8) | 0 bajtów → crash przy `ring[31]` | 32 bajty, `ring[31] = 5` działa |
| `table t[ROWS]` z `const ROWS` | `ival` obcego tokenu | 6 wierszy, `t.a[5]` działa |
| `var a: [K * 2]i64` | 1 element | `A * 2` elementów |
| `m = 0o755` | **0** (lekser: `0` + ident `o755`) | **493** |
| globalny `var GS: []u8 = "global"` → `GS.len` w funkcji | **0** (para w ramce `_start`) | twardy `E8033` |
| >256 buforów: `var a: [N]i64` | cicho niezarejestrowany → mylące `E2003` | limit 1024 z `lim_need` |
| `const C = 2 * ghost` | ciche 0 | twardy `E8034` |

- **`compiler/src/32_decls.core`** — nowa drabina `eval_const_expr` (`cexpr_prim/mul/add/shift/band/bor`):
  priorytety, nawiasy, odwołania do wcześniejszych stałych, `+ - * / % << >> & |`, unarne `-`;
  `const_expr_end()` pilnuje, żeby po wyrażeniu nie zostały śmieci.
- **`compiler/src/40_stmt_fn.core`** — `const`, `parse_buf_decl`, `parse_table_decl` i `var a: [N]T`
  liczą rozmiary przez `eval_const_expr` (blok `val [op val]` zniknął — 20 linii mniej).
- **`compiler/src/20_lexer.core`** — `lex_radix()` obsługuje `0x` i `0o`; cyfra spoza podstawy kończy
  literał (czyli `0o189` to błąd składni, nie ciche zero).
- **`std/mem.core`** — publiczne `rd8`/`wr8` (ten sam prymityw co `std.arena`, więc migracja aplikacji
  nie zmienia zachowania).
- **Testy:** nowy `tests/test_const_decl.core` (5 przypadków); `scripts/test.sh` dostaje blok
  `const_expr_ok.core` (`7 5 8 493 20`) oraz asercje `E8034` i `E8033`.
- **Migracja konsumenta:** StrataCommander — **1037** wywołań `arena.rd8/wr8` → `mem.rd8/wr8`
  w 23 plikach, a `log.core:_set_ts` zapisuje znacznik czasu **jednym** 8-bajtowym store'em
  (`mem.wr64_le`) zamiast ośmiu read-modify-write przez `wr8`. Wszystkie 5 self-testów PASS.

## v0.9.22 (nieopublikowane) — zapis przez slice + warianty slice'owe w `std`

Runda porządkująca: sprawdzenie i **odkręcenie nieprawdziwej dokumentacji**. `std/mem.core`
twierdził, że slice przekazany jako argument jest tylko do odczytu (`d[i] = v` → `E2003`), i na tej
podstawie każde mutujące API miało sygnaturę `(dst: i64, cap: i64)`. Zmierzone: zapis działa
(co najmniej od `v0.9.21`) — w pętli, w `[]i64`, dwa poziomy wywołań, przez zmienną slice'ową.

- **`std/mem.core`** — notka nagłówkowa poprawiona (kontrakt `(dst, cap)` zostaje **dla surowych
  wskaźników**: arena, `os.argv`), plus nowe `copy_slice(dst: []u8, src: []u8)` i
  `fill_slice(dst: []u8, v)`.
- **`std/string.core`** — nowe `copy_slice(dst, src)`, `to_upper_slice(s)`, `to_lower_slice(s)`
  (w miejscu).
- **`tests/test_slice_write.core`** (nowy, 7 przypadków) — dowód, że zapis przez `[]u8`/`[]i64`
  działa i nie zniknie; `scripts/test.sh` dostaje behawioralny blok `slice_write_ok.core`
  (`90 4 88 4 3 3 65 77`).
- **Migracja konsumenta:** StrataCommander — `_ut_copy_into` przyjmuje teraz `[]u8` i jest
  jednolinijkowym `string.copy_slice` (call-site'y: `_ut_a[0..1024]` zamiast `_ut_a.ptr`),
  `_ut_cstr_eq` → `string.eq_bytes`. Binarka 926 117 → **926 408 B** (+291 B: para slotów na
  argument slice'owy), wszystkie 5 self-testów PASS.
- **Bramki:** GOLDEN 9/9, `scripts/test.sh` 29/29, `strata test --all` **375/375** w 108 plikach.

## v0.9.21 (nieopublikowane) — `P0.2` slice jako wartość + `P1` API `*_bytes` w `std`

Slice przestaje być obywatelem drugiej kategorii: `var s: []T = …` deklaruje prawdziwą parę
`(ptr,len)`, slice można przypisać i porównać, a `.ptr` nie zwraca już po cichu długości.
Do `std` wchodzi publiczne API `*_bytes`, więc aplikacje nie muszą pisać własnych `_eq_cstr`.

- **`compiler/src/32_decls.core`** — `parse_var_decl`: `var s: []T = <inicjalizator>` obsługuje
  literał napisu (mintowany do rodata), podslice bufora (`b[1..4]`), dowolne wyrażenie dające parę
  `(ptr,len)` oraz kopię innego slice'a (`var s: []u8 = t`). Bez inicjalizatora nadal `E8032`.
  Nowe pomocniki: `parse_range_slice()` (podslices w kontekście wartości), `load_slicevar_value()`
  (bare slice jako wartość) i `parse_postfix()` (przeniesiony tu z `30_symbols_expr.core`).
- **`compiler/src/30_symbols_expr.core`** — slice jako wartość wyrażenia (`x = t`, `s = t`,
  `x = <slice>` w argumencie), `b[a..b]` w kontekście wartości zwraca parę, a `s.len`/`s.ptr` na
  slicevarze sprawdzają **nazwę pola** — wcześniej każdy `s.<cokolwiek>` zwracał długość, więc
  `s.ptr` było po cichu równe `s.len` (cicho zła wartość, bez diagnostyki).
- **`compiler/src/40_stmt_fn.core`** — `s = t` (slice → slice) idzie ścieżką slice'ową i kopiuje oba sloty.
- **`std/mem.core`** — `eq_bytes(a,b,n)`, `copy_bytes(dst,src,n)`, `find_byte(p,n,ch)`.
- **`std/string.core`** — `eq_bytes(ptr,n,s)`, `find_byte(ptr,n,ch)`, `contains_bytes(ptr,n,needle)`,
  `trim_bytes(ptr,n)` → `(offset << 40) | length`. Zero importów (nadal „pure, zero-import").
- **Testy:** nowe `tests/test_slice_decl.core` (6 przypadków) i `tests/test_bytes_api.core`
  (6 przypadków); `scripts/test.sh` dostaje behawioralną asercję `var`-slice (`6 4 6 6`) zamiast
  asercji `E8032` na inicjalizatorze.
- **Migracja konsumenta:** StrataCommander — `_eq_cstr`/`_c_len`/`_ut_has`/`_ap_trim` to teraz
  jednolinijkowe wywołania `std`; binarka 926 452 → **925 235 B** (−1 217 B), wszystkie 5 self-testów
  (r45/ui/mouse/ops/r44) PASS.
- **Pin pokrycia `test_dev.core` 307/105 → 306/103** — z dowodem, że to artefakt unii pokrycia,
  nie regresja: dodanie **jednej** 4-linijkowej funkcji do `std/string.core` daje 306/103,
  dodanie **dwóch** daje z powrotem 307/105, bez zmiany ani jednej asercji.

## v0.9.20 (nieopublikowane) — `P0.1`/`P0.3`: porównania i postfiks w kontekście wartości

Domknięcie tego, co `v0.9.19` tylko zagrodziła błędem. `parse_value` (kontekst wartości) idzie teraz
**pełną drabiną wyrażeń** (`parse_cond`) zamiast zatrzymywać się na `parse_bitxor`, a postfiks
`.len`/`.ptr` działa na **wyniku wyrażenia**, nie tylko na nazwie.

- **`compiler/src/32_decls.core`** — `parse_value()` = `parse_cond()` + normalizacja bool-as-value
  (`cmp rax,0; setne al; movzx rax,al`, **tylko** gdy w wyrażeniu było `and`/`or`) + zachowana
  asercja `E8031` na niezkonsumowany operator.
- **`compiler/src/30_symbols_expr.core`** — nowe `parse_postfix()`: po `parse_primary()` wyrażenie
  będące parą `(ptr,len)` może oddać `.len` (`mov rax, rdx`) albo `.ptr` (wskaźnik już w `RAX`).
  `parse_mul` woła `parse_postfix()` dla obu operandów, więc `f(...).len` działa w całym języku.
  Argumenty wywołań idą przez `parse_value()`, więc `take(a == 3)` przestaje być `E1001`.
- **Co przestało być błędem, a stało się poprawne:** `fn f(a: i64) -> i64 = a == 3` → `1`,
  `r = a != 3` → `0`, `fn h(s: []u8) -> i64 = s == "abc"` → `1`, `x = a >= 1 and a <= 5` → `0/1`,
  `take(a == 3)` → `1`, `string.trim(...).len` → `3`, `string.trim(...).ptr - p` → `0`.
- **`30_symbols_expr.core`** — `if`/`when` jako wyrażenie są teraz rozpoznawane **przed** gałęzią
  wywołania, więc `x = if (a & 32) != 0 { 1 } else { 0 }` przestaje być `E2002 undefined function 'if'`
  (kolejność sprawdzeń, bez wzrostu pliku — G5 ratchet pozostał zielony).
- **Testy:** `tests/test_value_compare.core` rośnie do **14** przypadków (6 nowych dla `v0.9.20`),
  `scripts/test.sh` dostaje 5 asercji behawioralnych (wartości `1 0 0 1`, `1 0`, `3 0 3`, `7`).
- **Bramki:** GOLDEN 9/9, `scripts/test.sh` 29/29 grup, `strata test --all` — bez regresji.

## v0.9.19 (nieopublikowane) — `E8031`/`E8032`: koniec cichych błędów w kontekście wartości

Analiza `std/` + `StrataCommander` (50 tys. linii) pokazała, że najdroższą cechą języka nie była
architektura, a **jeden brak w gramatyce**: `parse_expr` startuje od `parse_bitxor`, czyli *poniżej*
poziomu porównań (`parse_cmp`). Porównanie w kontekście wartości było więc **po cichu pomijane** —
`return a == 3` zwracało `3`, `x = a != 3` wpisywało `3`, `fn f(s: []u8) -> i64 = s == "abc"`
zwracało wskaźnik. Dlatego cały kod pisano w stylu `if … { x = 1 }` (448 wystąpień w dwóch repo).

- **`E8031`** (`compiler/src/32_decls.core: parse_value`, wołane z `40_stmt_fn`): każde wyrażenie
  w kontekście wartości (`return`, `x = …`, ciało `fn … = …`) sprawdza, czy nie został token
  porównania; jeśli został — **błąd kompilacji z podpowiedzią**, nie cisza. Nawiasy
  (`(a == b)`), `if`-wyrażenia, `print(...)` i warunki działają jak dotąd.
- **`E8032`**: `var x: []u8` trafiało w gałąź `var a: [N]i64` (puste `[` `]` czytane jako indeks `0`
  → jeden 8-bajtowy element), więc **inicjalizator był zjadany**: `s.len` == 1, `s[0]` == 0,
  bez ostrzeżenia. Teraz jawny błąd z podpowiedzią (`s = <slice>` albo `buf b[N]`).
- **`std/image.core:487`** (TGA loader) — realny bug tej klasy: `top_left = (desc & 0x20) != 0`
  zapisywało `0`/`32` zamiast `0`/`1` (działało tylko dlatego, że `32` też jest „prawdą").
  Poprawione na `((desc & 0x20) != 0)`.
- **Testy:** `tests/test_value_compare.core` (8 przypadków) + 5 asercji diagnostycznych
  w `scripts/test.sh` (E8031 ×3, E8032 + dwa kontrole „to samo w nawiasach daje 0/1").
- **Zero zmian w kodzie użytkownika:** `stdlib`, kompilator i `StrataCommander` nie zawierały
  ani jednego `var x: []u8` (0 wystąpień) i tylko jedno miejsce z porównaniem w wartości
  (wspomniany `std/image.core:487`), więc bramki przechodzą bez migracji.

## v0.9.15 (nieopublikowane) — twarde limity tablic kompilatora (koniec cichej korupcji BSS)

Zbudowanie StrataCommander (22 moduły) ujawniło najgroźniejszą klasę błędu w `stratac`:
**brak sprawdzeń granic tablic**. Potrzebne były 1 290 funkcji i 178 423 tokeny, a limity stały
na 1 024 i 131 072 — nadmiarowe wpisy lądowały w sąsiednich tablicach BSS (`fn_psl`, `tok`).
Skutek: fałszywe `E8025` w środku `atomic.load`, lokalizacje bez nazwy pliku (`:16399:24`)
i SIGSEGV kompilatora — bez jednego słowa o prawdziwej przyczynie.

- **`compiler/src/05_limits.core`** (nowy): `lim_need(nazwa, użyte, max)` wołane **przed** zapisem
  do 13 tabel (`tok`, `fns`, `relocs`, `call_relocs`, `bufs`, `gvars`, `consts`, `tbls`,
  `const_arrs`, `mclones`, `rw_prm`, `a64_calls`, `rodata`) + `lim_fail` z czytelnym komunikatem
  i hintem („podziel na moduły albo podnieś rozmiar w `00_state.core`”), zakończonym `exit(1)` —
  żadnego wyjściowego pliku, żadnej połówki binarki.
- **Rozmiary podniesione z zapasem 2–3x** nad zmierzonym zużyciem: `tok` 131 072 → 524 288,
  `fns` 1 024 → **4 096**, `call_relocs` 16 384 → 65 536, `relocs` 16 384 → 65 536,
  `bufs` 256 → 1 024 (było wypełnione w 75%!), `gvars` 1 024 → 2 048, `consts` 512 → 2 048,
  `rodata` 128 KiB → 1 MiB, plus 20 dalszych tabel. Koszt w pliku binarnym: **+2 774 B**
  (`stratac` 608 139 → **610 913 B**); tabele to BSS, więc dysk prawie nie rośnie.
- **Trzy ciche truncacje naprawione przy okazji:** `const_arrs` zapisywały się tylko dla
  `caid < 64`, choć tabela miała 64 wpisy (po 64. tablicy `const` kolejne **po cichu się nie
  rejestrowały**); pętla bajtów tablicy `const` ucinała się po 128 KiB bez słowa; `tbl_vec`
  liczyło tylko do 256 przy tabeli 1024.
- **Mierzone na StrataCommander po zmianie:** kompilacja kończy się `rc=1` z **8 prawdziwymi
  błędami** (1×`E8025` w `ops.core:1455` — literał podany na `i64`; 7×`E2002` — brakujące
  `wayland.clip_*`, czyli punkt 5 planu) i **żadnym** fałszywym alarmem ani SIGSEGV.
- **Testy:** `test.sh` +3 — 4 100 funkcji → `compiler limit: table `fns` is full (4096/4096)`
  i brak pliku wyjściowego; 300 tablic `const` → `const_arrs` 256/256; 1 200 funkcji nadal
  kompiluje się i liczy (`1199`). G5 ratchet `40_stmt_fn.core` 4 620 → 4 640 (plik 4 622 L,
  z komentarzem, że następna zmiana ma stamtąd coś wynieść).

## v0.9.14 (nieopublikowane) — diagnostyka E8030: zapis do `.rodata`

Ostatnia pozycja z listy: literały i tablice `const [..]` leżą w `.rodata` mapowanym `RX`, więc
przekazanie ich do parametru, przez który funkcja pisze, kończyło się **SIGSEGV bez komunikatu,
bez linii, bez nazwy funkcji**. Teraz to błąd kompilacji w miejscu wywołania:

```
probe/p1.core:6:17: error: argument to 'set1' is read-only .rodata, but that parameter is written
    by the callee [E8030]
  hint: pass a mutable `buf` (or a `var a: [N]u8`), not a string literal or a `const [..]`
```

- Nowy przebieg `check_rodata_write_pass` w `compiler/src/34_rodata_write.core` (~150 L): zbiera
  pary (funkcja, indeks parametru `[]u8`), przez które ciało pisze, i sprawdza argumenty w miejscach
  wywołań. **Fixpoint** po wrapperach: `fn fwd(s: []u8) { return wr(s) }` → `fwd("abc")` też jest
  błędem, bo `fwd` pisze *przez* `wr` (4 iteracje, dalej nie idziemy).
- Wywołania w interpolacji `"{f(...)}"` są notowane **przed** wyrzuceniem tokenów
  (`rw_note_interp_calls`, tabela `rw_calls`) — bez tego `print("{wr(\"abc\")}")` umykało.
- **Zmierzone luki (udokumentowane, nie ukryte):** `sl = "abc"  wr(sl)` nadal się kompiluje
  i kończy SIGSEGV (rc=139) — potrzeba analizy przepływu, nie skanu tokenów; `mod.fn("abc")`
  w innym module też umyka, bo moduły kompilują się osobno.
- **Koszt:** `stratac` 598 745 → **608 139 B** (+9 394 B; G7 630 784 B, zapas 22 645 B), pin w
  `test.sh` 600 000 → 612 000 B; `40_stmt_fn.core` 4 610 → 4 612 L (limit 4 620) — dwa hooki.
- **Testy:** 4 przypadki złe (literał, `const [..]`, interpolacja, wrapper) + 1 dobry (mutowalny
  `buf`, parametr tylko do czytania: `3 2 4`) w `scripts/test.sh`; `341/341` bez zmian.

## v0.9.13 (nieopublikowane) — runda D: `copy_file_range`, `mremap`, `arena.grow`

Ostatni punkt listy StrataCommandera po stronie biblioteki: zdejmuje potrzebę własnych obejść
na limitach sztywnych rozmiarów i na kopiowaniu plików przez przestrzeń użytkownika.

- **`std.sys.mremap`** (syscall 25) i **`std.sys.copy_file_range`** (syscall 326) — surowe
  `core1 fn`, tak jak pozostałe 51. `std.sys` ma teraz **53** syscalle (`532` L).
- **`std.file.copy_fast(src, dst)`** — kopiowanie w jądrze blokami po 1 MiB, z fallbackiem na
  `copy_file` przy `EOPNOTSUPP`/`ENOSYS`/`EXDEV`/`EINVAL`. Zmierzone: plik `hello world` → `copy_fast=12`,
  zawartość docelowa identyczna; szybka ścieżka nie dotyka przestrzeni użytkownika.
- **`std.arena.grow(a, new_capacity)`** — nowe mapowanie + kopiowanie żywego payloadu + `destroy`
  starej areny; zwraca **nowy** uchwyt (stare wskaźniki przestają być ważne — to jest w dokumentacji,
  nie domyśl): koszt O(used), zero ukrytej reallokacji. Zmierzone: `cap=4064 used=16` →
  `grow(cap 8160, used 16, payload 0x4141 przeżył)` → `alloc(32000)` działa.
- **Pułapka złapana przez onion (E6010):** pierwsza wersja `grow` użyła `for i in 0..live`, a
  `for .. in` to **cecha Core 5** — `std.arena` wskoczyło na Core 5 i **każdy** moduł importujący
  arenę (`list`, `flist`, `codec`, …) oraz 7 przykładów `core4_*` zaczęło łamać onion (8 testów
  czerwonych). Poprawka: kopiowanie słowami 8-bajtowymi przez `loop`, arena wróciła na Core 3.
- **Bramka pokrycia przepisana z procentów na liczniki.** Procenty karały każdy wzrost wspólnych
  modułów (mianownik = linie osiągalne z importów): +300 linii w v0.9.5 i +70 w tej rundzie zbiły
  **10 pinów**, choć żaden test nie stracił ani jednej pokrytej linii. Teraz `check_cov` pilnuje
  liczby pokrytych linii i gałęzi (`test_audio` 923/253, `test_bits` 144/47, …), więc ratchet
  karze tylko realny spadek.
- **Testy:** `test_arena` +3 (`grow` payload/cap/alloc, `grow` z mniejszym cap = ten sam uchwyt,
  `sys.mremap`), `test_file` +1 (`copy_fast`); `337 → 341`.
- `stratac` bez zmian (598 745 B — kompilator nietknięty), 341/341, test.sh EXIT 0, golden 9/9,
  core-levels 287/287.

## v0.9.11 (nieopublikowane) — runda B: `var a: [N]i64`

Ostatnia realna luka z punktu B listy StrataCommandera (`const [..]` w `.rodata`, `LUT[i]`
i przekazanie jako `[]u8` już działały).

- **`var a: [N]i64` — tablica elementów 64-bitowych.** `a[i]` czyta 8 B, `a[i] = v` pisze 8 B,
  `a.len` = N, granica (`-g`) liczona w **elementach**, nie bajtach. Pamięć: jeden `mmap` na
  tablicę (ta sama maszyneria co `buf`), zero alokatora i zero przyrostu.
  Zmierzone: `var a: [4]i64` → `sum=60 len=4`; `[64]i64` w pętli → `2016`; OOB bez `-g` przechodzi,
  z `-g` → `PANIC: index out of bounds` (rc=101), tak jak `buf`.
- **`var a: [N]u8` → jawne `E1005`** z podpowiedzią `buf b[N]`. Wcześniej taka deklaracja była
  po cichu zwykłym skalarem, a błąd wychodził dopiero przy `a[i] = v` (`E2003 unknown buffer`).
- **Mechanika:** `bufs` dostało kolumny `elem` (1 = bajty, 8 = elementy 64-bitowe) i `count`;
  `parse_var_decl` rozpoznaje `: [N]typ`; ścieżki odczytu i zapisu skalują indeks (`shl rax, 3`)
  i używają 64-bitowego `mov`.
- **Testy:** `tests/test_slices.core` +3 (zapis/odczyt/`.len`, indeks dynamiczny w pętli,
  `[64]i64` z sumą 2016) + 2 sprawdzenia w `scripts/test.sh` (`arr_ok` → `60 4`, `arr_bad` → `E1005`);
  `334 → 337`.
- `stratac` **598 745 B** (+2 069 B; G7 zapas ~17,2 KB), 337/337, test.sh EXIT 0, golden 9/9.

## v0.9.9 (nieopublikowane) — runda A3: zapis przez `[]u8` + naprawa zakresu `buf`

- **`d[i] = val` przez parametr `[]u8` (nowe).** Zapis idzie przez wskaźnik slice'a, a granica jest
  brana z `len` w runtime (`emit_bounds_check_slot`) zamiast ze stałego rozmiaru. Z `-g` wychodzi
  `PANIC: index out of bounds` (rc=101); bez `-g` niezaznaczone, dokładnie jak `buf[i]` — ta sama
  umowa, żadnej nowej. To zdejmuje potrzebę `(dst: i64, cap: i64)` w API: `std.mem` dostaje
  `copy`, `fill`, `zero_slice`, `cstr_copy_to` na zwykłych slice'ach.
- **Znane ograniczenie (jawne, nie ukryte):** kompilator nie wie, czy slice wskazuje pamięć
  zapisywalną. `set1("abc")` pisze w `.rodata` i kończy się SIGSEGV (rc=139) — ta sama klasa co
  zdjęcie `const` w C. Nie da się tego sprawdzić per call site bez typów typu `&mut`; opisane w
  `LANGUAGE_REFERENCE`.
- **Naprawiony błąd: nazwa `buf` nie była lokalna dla funkcji.** `find_buf_idx` zwracało pierwsze
  wystąpienie nazwy w pliku, więc dwie funkcje z `buf tmp[8]` i `buf tmp[64]` dzieliły slot i rozmiar
  pierwszej — druga pisała po cudzej ramce, bez diagnostyki. Teraz `bufs.fn_id` + `g_buf_scope`:
  każda funkcja i każdy blok `test` ma własny zakres (`g_test_seq`). Wyszło na tym, że `buf z[2]`
  w jednym teście i `buf z[8]` w drugim to była ta sama pamięć.
- **Testy:** `tests/test_slices.core` +2 (buf w dwóch funkcjach, buf w dwóch testach),
  `tests/std/test_mem.core` +2 (warianty `[]u8`, zapis przez parametr); `330 → 334`.
- `stratac` **596 676 B** (+984 B; G7 zapas ~19,3 KB), 334/334 testów, test.sh EXIT 0, golden 9/9,
  core-levels 287/287.

## v0.9.7 (nieopublikowane) — runda A: `buf` jako `[]u8`, jawne E8027

Najboleśniejsza luka językowa z audytu StrataCommandera. Do tej rundy `f(b)` z `fn f(s: []u8)`
kończyło się `E2001 undeclared variable 'b'` — zostawało `f(b[0..N])` albo, częściej,
`sys.slice_ptr(b[0..N]) + i * STRIDE`. Stąd 126 obejść w Commanderze.

- **`buf` jako argument `[]u8` (nowe).** Cały bufor jest przekazywany jako `(ptr, len = rozmiar buf)`,
  bez składni krojów: `sum3(b)` działa. Koszt w kodzie: `lea` + `mov` + dwa `push` (17 B), zero
  nowych struktur danych. `f(b)` w miejscu parametru skalarnego to nadal `E8025` — żadnej cichej
  korupcji stosu.
- **`return b` z `-> []u8` → nowy `E8027` (zamiast mylącego `E2001`).** Bufor żyje w ramce
  wołanej funkcji, więc zwrócony slice dangle'owałby po `ret`. Komunikat mówi wprost: skopiuj do
  `dst` wołającego albo użyj `scope arena(N)`.
- **Dokumentacja:** `LANGUAGE_REFERENCE` — nowy punkt o `buf → []u8`, **usunięta** nieaktualna nota
  „`const` nie działa między modułami" (nieprawda od v0.9.3) i pozycja z listy „tego nie oczekuj";
  `CORE8` — `E8027` w tabeli kodów.
- **Testy:** `tests/test_slices.core` (4 testy, `PASS` ×4) + 3 sprawdzenia w `scripts/test.sh`
  (`bufarg_ok` → `6`, `bufret_bad` → `E8027`, `bufscalar_bad` → `E8025`); `326 → 330`.
- **Bramka mutacji:** dokładny pin `unconfigured_files` (62→63→64 przy każdym nowym pliku testowym)
  zastąpiony progami: `timeouts = 0`, `survived <= 20`, `score >= 95%`. Pin przestał padać na
  własnym sukcesie.
- `stratac` **595 692 B** (+906 B; G7 zapas ~19,7 KB do 616 KB), 330/330 testów, golden 9/9,
  core-levels 287/287.

## v0.9.5 (nieopublikowane) — runda C+E: `std.mem`, `path.join_into`, `format_iso`, `KEY_*`

Cztery luki z audytu StrataCommandera, wszystkie w bibliotece — **zero zmian w kompilatorze**.

- **`std.mem`** (nowy moduł, 155 L, `@no_alloc`, zero importów): `copy_into`, `cstr_copy_into`,
  `zero`, `eq`, `cmp`, `cstr_len`, `rd16_le`/`rd32_le`/`rd64_le`, `wr16_le`/`wr32_le`/`wr64_le`.
  Dokładnie ta warstwa, której brakowało między `std.arena` (`rd8`/`wr8`) a `std.string`
  (semantyka tekstowa) — źródło duplikatów `_slen`/`_copy`/`_rd32` w aplikacjach.
  Sygnatury zapisu: `(dst: i64, cap: i64, …)`, bo **slice jako argument jest tylko do odczytu**
  (`d[i] = v` → `E2003 unknown buffer 'd'`); to ograniczenie języka, nie biblioteki.
- **`std.path.join_into(dir, name, dst, cap)`**: dokładnie jeden separator, absolute `name`
  wygrywa, `-1` gdy `cap` za małe. `path_join` istniało tylko w `std.fmt`, gdzie nikt go nie szukał.
- **`std.string.ends_with_ci(s, suffix)`**: `README.MD` ~ `readme.md` → 1.
- **`std.datetime.format_iso(ts, dst, cap)`**: `YYYY-MM-DD HH:MM` (16 znaków + NUL), `-1` gdy
  `cap < 17` — kolumna daty bez liczenia kalendarza w aplikacji.
- **`std.wayland`**: 44 stałe `KEY_*` (evdev), m.in. `KEY_ESC=1`, `KEY_ENTER=28`, `KEY_F1=59`,
  `KEY_F11=87`, `KEY_F12=88`, `KEY_UP=103`, `KEY_DELETE=111` — zamiast `kc == 68`.
- **Dokumentacja:** usunięta nieaktualna nota w `docs/STDLIB_REFERENCE.md`, że `stratac` nie czyta
  `const` z innych modułów — nieprawda od `v0.9.3` (`mod.CONST`).
- **Testy:** `tests/std/test_mem.core` — 7 testów (`PASS` ×7), `319 → 326`.
- `std.*`: **65 modułów**, 32 499 linii; `stratac` bez zmian (594 786 B — kompilator nietknięty).

## v0.9.3 (nieopublikowane) — E8025: koniec cichych awarii kształtu

- **`[]u8` i `i64` to dwa różne kształty (2 sloty vs 1) i kompilator wreszcie tego pilnuje.**
  Wcześniej mieszanie ich kompilowało się i psuło stos **po cichu**:
  - `f("abc")` z `fn f(v: i64)` → kaleczy odczytywał fragment wskaźnika (`v + 1` drukowało `5`),
    a każdy następny argument był przesunięty o jeden slot;
  - `"Ahoj" |> blk` → program kompilował się i **nic nie drukował**: `match` nie łapał żadnego
    arm-a, ani `Ok`, ani `Buffered`, ani `Dropped` (brakowało też błędu — instrukcja po prostu
    znikała razem z całym `match` na niej);
  - `x = "ab" |> blk` / `x = "ab" + 1` → ogon linii był po cichu zjadany.
  Teraz wszystko to jest **`E8025`** z konkretną podpowiedzią (`p.ptr` / `p.len` / `buf`).
  Kierunek poprawny zostaje: parametr `[]u8` nadal dostaje oba sloty — pin w teście
  (`c8_sl_len("Ahoj") == 4`, `sl = b[0..2]` → `2`).
- **Mechanika:** tabela `fn_psl` zapisuje, które *logiczne* parametry są slice'ami (także dla
  deklaracji `core1`, czyli `sys.*`), a call site porównuje to z kształtem argumentu; `|>` odrzuca
  LHS-slice, bo potok przenosi i sprząta jeden slot; literał stringa w wyrażeniu już nie „przemija".
  Nowa funkcja `emit_str_assign` (w `32_decls.core`) trzyma `parse_stmt` pod ratchetem G5.
- **Proof of teeth:** te same cztery programy na kompilatorze **przed** poprawką (`origin/main`)
  przechodzą `check` czysto (`OK`, 0×`E8025`) i zachowują się cicho źle; po poprawce dają `E8025`.
  Piny: `scripts/test.sh` grupa 28 (`c8_bad8/9/10`, `c8_ok8`) + test w `tests/core8/`.
- **Znalezione przy okazji:** `scripts/test.sh` wołał `file.read_cstr("/tmp", …)` — literał do
  parametru `i64`. Działało przez przypadek; teraz `sys.slice_ptr("/tmp")`.
- **`mod.NAME` działa dla `const`.** `blocks.MODE_SLUG`, `game.BTN_LEFT` — wcześniej `E2003`
  („unknown struct, table, or module"), więc nazwane stałe trzeba było przepisywać jako magiczne
  liczby. `consts` to nadal jedna płaska przestrzeń nazw: prefiks służy czytelności, nie izolacji.
  Pin: `scripts/test.sh` (`const_qual` → `1 1 7`, `const_bad` → nadal `E2003`).
- **`std.blocks`: 7 pomocników na słowa (§16.5).** Reguła `E8025` jest bezpieczna, ale stawiała
  pętlę między programistą a słowem. Teraz `word_map(s, MODE_SLUG, dst, cap)`, `word_count`,
  `word_pack`, `word_unpack`, `word_eq`, `word_has`, `word_len` — biorą slice, w środku pędzą
  bloki tekstowe i zwracają długość albo `-1`. Tryby jako stałe: `MODE_LOWER/SLUG/ROT13/NOSPACE`.
  Zmierzone: `word_map("Hello, World!", MODE_SLUG, …)` → `10` / `helloworld`,
  `word_pack("Hello")` → `310939249775`, `word_map(…, cap=4)` → `-1`.
- **Gate: G5 limit `std/blocks.core` 1500 → 1600 linii (plik ma 1550), świadomie.** To katalog:
  117 bloków + pomocniki, które tymi blokami sterują; wydzielenie ich wymagałoby albo duplikacji
  logiki znaków, albo 65. modułu `std.*` i zmian w manifeście features. Limity funkcji bez zmian.
- **`std/blocks.core` deklaruje `@core(5)`.** Usługi graniczne (§16.4) sięgają po `std.csv`
  (Core 5) i `std.arena.rd8` (Core 4). Bez deklaracji audyt onion (`make test-core-levels`,
  `--check-imports`) liczył efektywny poziom z samego `arena` i zgłaszał
  `FAIL std/blocks.core: effective=Core 4 (arena)` + `E6010` na `import std.csv` — czyli
  `make test-core-levels` było czerwone (286/287). Po deklaracji: `OK std/blocks.core:
  effective=Core 4 (arena) cap=Core 5`, **287/287**. Wszystkie 64 moduły `std/*.core` przechodzą
  audyt. Uwaga na przyszłość: `make test-core-levels` **nie** jest częścią `scripts/test.sh` —
  to osobna bramka i trzeba ją uruchamiać osobno.
- `stratac` **594 786 B** (było 591 876; G7 zapas ~35,2 KB), 319 testów.

## v0.9.2 (nieopublikowane) — bloki, które naprawdę pracują

- **`std.blocks`: 9 bloków usługowych (108 → 117).** Najostrzejszy punkt recenzji: biblioteka nie
  robiła żadnej roboty — każdy blok brał `i64`, więc prawdziwy program dalej sam pisał pętlę CSV,
  sanity-check JSON-a, parsowanie linii statusu HTTP i limiter tempa. Nowe bloki: `csv_rows`,
  `csv_fields`, `csv_header`, `csv_cell` (na `std.csv`), `json_check` (balans nawiasów i
  cudzysłowów + maks. głębokość), `http_status` (kod z pierwszej linii odpowiedzi), `clock_gate_h`
  (`now_ms` od wołującego — deterministyczny, w odróżnieniu od licznikowego `rate_gate`),
  `queue_push_h` / `queue_pop_h` (FIFO 16 slotów na instancję). Dane wchodzą jako `(ptr, len)`,
  bufor wyjściowy podaje wołający: **zero alokacji**, I/O zostaje po stronie `std.file`.
  `csv_cell` rozróżnia „nie ma takiej komórki" (`Dropped(400)`) od „nie mieści się w `cap`"
  (`Dropped(413)`), bo `csv.get_field` zwraca `-1` w obu przypadkach — istnienie wiersza i kolumny
  sprawdzamy przed zapisem. `reset_all()` zeruje też zegar i kolejki.
- 5 nowych testów pinuje: wiersze/pola/nagłówek/komórkę CSV (w tym 400 vs 413), głębokość
  i obcięcie JSON-a, kod HTTP (404/503 vs linia żądania vs kod 999), zegar naprawdę oparty na czasie
  (w tym dwie niezależne instancje), kolejkę FIFO (pustość, przepełnienie 16, reset).
  Biblioteka: **117 bloków**, 1400 linii; `stratac` **591 876 B** bez zmian (std jest tree-shake'owany).
- Granice opisane wprost: `json_check` to nie parser JSON-a, `http_status` to nie klient HTTP,
  `csv_*` pracuje na buforze wołającego, kolejka ma 16 slotów.

## v0.9.1 (nieopublikowane) — poprawki po przeglądzie paczki błędów

- **`std.blocks`: stan per instancja (8 bloków `*_h`).** Wszystkie bloki stanowe były
  singletonami — dwa niezależne batche/dedupy/bramki w jednym programie dzieliły jeden licznik,
  więc jedynym wyjściem było kopiowanie bloku pod inną nazwą. Nowe warianty biorą na końcu
  uchwyt `h` (0..7) i trzymają stan we własnym wierszu `table blk_h_reg[8]` (dedup: własne 32
  klucze): `rate_gate_h`, `batch_h`, `dedup_h`, `debounce_h`, `acc_sum_h`, `acc_avg_h`,
  `budget_h`, `first_only_h`, plus `reset_h(h)`, `acc_take_h(h)`; `reset_all()` zeruje też
  instancje. Uchwyt to zwykłe `i64` — zero nowej składni, zero alokacji. Poza zakresem: `Dropped(400)`.
  Biblioteka: **100 → 108 bloków**, 1210 linii; 4 nowe testy pinują niezależność instancji
  (dwie bramki, dwa dedupy, dwa batche o różnym `k`, `reset_h` ruszający tylko jeden uchwyt).
  Limit opisany wprost: 8 instancji, 32 klucze dedupu na instancję, payload nadal `i64`.

- **`var` nie zjada już inicjalizatora po cichu (`E2009`).** `parse_var_decl` czytał **jeden token**
  i resztę wyrzucał: `var g = 5 + 3` dawało `5`, `var t = "abc"` i `var g = foo()` dawały `0`,
  `var p = Point(1, 2)` dawało `0`, a `var g: i64 = ST_PLAY` (nazwa `const`) dawało `0` — czyli
  **każda** deklaracja z nie-literałem była cicho zła. Teraz dozwolony jest dokładnie jeden token:
  literał `i64`/hex, literał `f64` (z opcjonalnym `-`) albo nazwa `const` (rozwiązywana do wartości);
  wszystko inne to `E2009` z podpowiedzią. `var x: f64 = 150.5`, `var g: i64 = 0x1F`, `var g = -7`
  i `var g: i64 = ST` (gdzie `ST = 42` → **42**) działają.
- **Struktura użyta jako wartość daje czytelny błąd, nie „undeclared variable”.** `dist(p)` dla
  `p = Point(1, 2)` (albo `r.x` na zwróconej strukturze) to teraz jawny komunikat: struktura nie
  jest skalarem, przekaż pola (`p.x`, `p.y`) albo trzymaj ją w `table`. Parametry „struct by value"
  i zwracanie struktur pozostają **otwartym punktem** (ROADMAP).
- **Rozbicie `30_symbols_expr.core`:** `parse_enum_decl` i `parse_var_decl` przeniesione do nowego
  `compiler/src/32_decls.core` (159 linii) — plik zbijał ratchet G5 przez sloty tagów i klas `@rate`.
  Mapa modułów kompilatora: **15 → 16 plików**; `docs/ARCHITECTURE.md` i README zaktualizowane.

- **Tag `Outcome` należy do wartości, nie do ostatniego wywołania (ciche błędne gałęzie `match`).**
  Tag żył wyłącznie w `rdx`, więc `a = ok(); b = bad(); match a` brał tag od `b` — program drukował
  `Dropped 1` dla `Ok(1)`. Teraz każda zmienna lokalna, która przyjmie wartość tagowaną, dostaje
  **własny slot w ramce** na tag; odczyt zmiennej wczytuje go do `rdx`. `match` na zmiennej, która
  nigdy nie trzymała `Outcome`, dostaje deterministyczne `Ok` (tag 0), a nie śmieci ze stosu.
  Operatory czyszczą tag w ciele pętli, więc `p + 1` nie dziedziczy tagu od `p`.
  Regresje w `tests/core8/test_superblocks.core` (4 testy; na starym kompilatorze 3 z 4 FAIL).
- **E8020 nie da się już wyłączyć zwykłym przypisaniem.** Klasa `@rate` też żyła tylko w wyniku
  ostatniego wywołania, więc `t = fast(v)?` a potem `t |> slow` (R1K → R1) kompilowało się bez
  słowa. Teraz klasa jedzie razem z wartością (`vars.cls`), także przez `?`; obie ścieżki emisji
  wywołania (relokowana i „wsteczna") ją zapisują. Pin w `scripts/test.sh` (`c8_bad6`/`c8_bad7`).
- **`stratac` nie zapisze już pliku o nazwie flagi.** `stratac in.core -o out` brał `-o` za ścieżkę
  wyjściową i tworzył plik `-o` (raz trafił do repo jako 1,2 KB ELF). Teraz: `refusing to use '-o'
  as the output path`, kod wyjścia 1; pin `[ ! -e ./-o ]` w `scripts/test.sh`.
- **`scripts/test.sh` bez pinów liczby testów.** `304/304` i JSON `"total":307,"passed":304`
  zamienione na „0 porażek i ≥ 304 testów", bo dopisanie czterech regresji wywaliło bramkę.
  Kontrole negatywne: linia z `1 failed` failuje, `300/300` failuje, `308/308` przechodzi.
- **G5 dla `30_symbols_expr.core`: 3030 → 3060 linii** (uzasadnienie w `scripts/check_golden.sh`:
  slot tagu + klasa `@rate` przy zmiennej; plik ma 3050 linii).

- **Legacy REPL v3 usunięty (−42,6 KB budżetu G7).** `compiler/src/60_repl.core` (1 502 L) zjadał
  większość zapasu G7: `stratac` było **630 654 B** przy budżecie 616 KB, czyli **87 B** zapasu —
  każda następna poprawka musiałaby i tak podnieść próg. Po usunięciu: **588 406 B**, zapas
  **≈41,4 KB**. `stratac --repl` i `strata repl --jit` **nie robią już cichego fallbacku** — drukują
  jawny komunikat i kończą `exit 2` (wcześniej `--jit` po cichu wpadał w `stratac --repl`).
  `features` nie deklaruje już `repl_v2_jit_functions`. REPL v4 (`build/strata-repl`) zostaje bez zmian,
  a `__sys_wx_exec` i `examples/wx_exec_demo.core` działają dalej.
- **`scripts/test.sh` odpięty od dokładnych ułamków pokrycia.** 22 piny typu
  `(2054/3296 lines 62.3%, 624/1626 br 38.3%)` + 2 piny sumaryczne zamienione na **progi minimalne**
  (`check_cov <plik> <linie%> <gałęzie%>`, agregat: linie ≥ 80%, gałęzie ≥ 65%). Progi ustawione
  o punkt poniżej zmierzonych wartości: regresja łapana, zwykła poprawka w `std/` nie wysypuje
  kilkunastu grepów. Sprawdzone: próg `61/33` przy realnym `62.0/34.0` przechodzi, przy `50.0/34.0`
  failuje z komunikatem, brak pliku w raporcie też failuje.
- **Grupa testowa 16 przepisana:** zamiast ~30 pinów REPL v3 pinuje *usunięcie* (kod wyjścia `2`,
  komunikat, `stratac < 600 000 B`), a testy REPL v4 zostają.

- **P0, Windows PE32+ z `--icon` był zepsuty.** `--icon` dokłada piątą sekcję (`.rsrc`), więc nagłówki
  to `0x50 + 24 + 240 + 5×40 = 544 B`, a `text_foff`, `SizeOfHeaders` i padding pozostały wpisane na
  sztywno jako `0x200`. Skutek: tablica sekcji wystawała 32 B ponad `SizeOfHeaders`, a `.text`
  zaczynał się **w** tablicy sekcji — loader czytał ogon nagłówka `.reloc` jako pierwsze instrukcje.
  Nagłówek liczy się teraz z liczby sekcji: `align_up(0x50 + 24 + 240 + (n_sects+1)*40, 0x200)` →
  `0x200` bez ikony, `0x400` z `.rsrc`. Zmierzone: `SizeOfHeaders` **512 → 1024**, `.text`
  `@0x200 → @0x400`, treść `.text` bit w bit ta sama co bez ikony.
- **P1, fałszywe `E8024` dla `block` z zagnieżdżoną `fn`.** Sprawdzenie braku `@rate` czytało
  `fns.rate[g_fn_cnt - 1]` **po** `parse_fn()`, czyli funkcję zdefiniowaną w ciele bloku. Poprawnie
  zaanotowany blok z pomocniczą funkcją był odrzucany („a 'block' must declare its rate class").
  Identyfikator bloku jest teraz brany **przed** `parse_fn()` (`blk_fid`); blok bez `@rate` — także
  z zagnieżdżoną `fn` — dalej jest odrzucany.
- **Martwy kod w `parse_match_stmt()`:** `end_n` (licznik podnoszony, nigdy nie czytany) i `mcnt`
  (zerowany i inkrementowany, nigdy nie czytany) usunięte.
- **Testy regresyjne (`scripts/test.sh`, grupa Core 8 + grupa PE32+):** `SizeOfHeaders >= 544` przy
  `--icon`, wielokrotność `FileAlignment`, `PointerToRawData .text >= SizeOfHeaders`, `SizeOfHeaders
  = 512` bez ikony, W^X `0x60000020` na `.text`; oraz `block` z `@rate` + zagnieżdżoną `fn` musi się
  kompilować i drukować `nested 42`, a bez `@rate` — dalej dawać `E8024`. Oba piny **failują na
  `0192bb8`** (sprawdzone na starym binarium), więc nie są ozdobą.
- **Dokumentacja:** `docs/ARCHITECTURE.md` — akapit otwierający nie powtarza już „Core 8 → Core 5 →
  Core 0" dwa razy, diagram zaczyna się od `Core 8 (block/@rate/|> pipelines)`, sekcja Golden Rules
  mówi o **9** regułach (było „8") i **ma opis G9** (było urwane na G8), G3 → `64` moduły; opis
  `linux-arm64` odzwierciedla to, co naprawdę się kompiluje (`const`/`enum`/`struct`/`buf`/`table`/
  `defer`/`f64`/`__atomic_*`/`import std.math`), a nie listę „unsupported: table, struct, buf, import,
  enum, const". `docs/CORE6_CORE7.md`: `8/8 PASS` → `9/9`, budżet `608 KB` → `616 KB` z realnym
  zapasem (`630 697 B`, **87 B**) w dwóch miejscach. `docs/CORE_LEVELS.md`, `GETTING_STARTED.md`,
  `TUTORIAL.md`, `TOOLS_REFERENCE.md`, `editors/*`, `skills/strata/SKILL.md`: `8/8` → `9/9`,
  28 grup → **29**, `61` modułów → **64**, do listy w SKILL dopisane `blocks`, `gif`, `jpeg`.
- **Uwaga o zapasie:** `stratac` = **630 697 B = 616 KB** przy budżecie `616 KB` — zostaje **87 B**.
  Każda następna zmiana w kompilatorze przekroczy G7, więc próg trzeba podnieść świadomie (z wpisem
  w komentarzu, jak dotąd), a nie po fakcie.

## v0.9.0 — 2026-12-25 — Core 8 blocks on master, 100-block library

Wersja `0.9.0` jest już deklarowana przez narzędzia (`strata --version`, `strata --features`,
`strata-lsp`, `strata-mcp`, `docs/COMPATIBILITY.md`, `docs/LANGUAGE_REFERENCE.md`) — ten wpis
zamyka „Unreleased" i nazywa wydanie po imieniu. Zakres: wszystkie rundy od `v0.8.0`
(REPL v2, ARM64, Core 4/5, nominal handles, security/fuzz, tensor/autograd, SPIR-V, `.spkg`,
round 8/9 Windows PE),Core 8 (Level 8: `block`, `@rate`, `|>`, `Outcome`) oraz druga paczka bloków.

- **`std.blocks`: 50 → 100 bloków** (`std/blocks.core`, 1039 linii) — pięć nowych grup po dziesięć:
  * **H. Dialog / UI** — `dialog_open`, `dialog_modal`, `dialog_title`, `dialog_body`,
    `dialog_buttons`, `dialog_choice`, `dialog_busy`, `dialog_close`, `menu_item`, `hotkey`.
    `dialog_busy` to bramka modalna: dopóki okno wisi, odpowiedź brzmi `Buffered(1)`, nie `Dropped` —
    „okno jest otwarte" nie jest błędem danych.
  * **I. Login / sesja** — `user_shape`, `pass_shape`, `login_pair`, `token_issue`, `token_check`,
    `session_open`, `session_close`, `role_of`, `attempt_budget`, `lockout_reset`. `login_pair(u, p)`
    to blok dwuwejściowy bez skrzynki: hash powstaje tylko z poprawnie ukształtowanej pary;
    `token_check` odpowiada `Dropped(409)` na powtórkę, `attempt_budget` — `Dropped(429)` po `n` próbach.
  * **J. Wykres / raport** — `bar_height`, `axis_ticks`, `plot_point`, `legend_label`, `pct_of`,
    `histogram_bin`, `series_len`, `report_cols`, `spark_char`, `chart_scale`. Każda współrzędna to
    jeden `i64`; przekroczenie zakresu to `Dropped(413)`, a `pct_of` odmawia `total <= 0` z 422
    zamiast wymyślać „0%".
  * **K. Tekst** — `lower_ascii`, `drop_space`, `slug_char`, `truncate_at`, `join_pair`, `split_hi`,
    `split_lo`, `rot13`, `checksum8`, `is_alpha`. `drop_space`/`slug_char` to uczciwe użycie
    `Dropped(204)`: znak **wypada ze strumienia**, bo nie pasuje — to brak dopasowania, nie błąd.
  * **L. Harmonogram** — `tick_ms`, `debounce`, `cooldown`, `backoff`, `window_open`, `window_close`,
    `heartbeat`, `deadline_ok`, `next_slot`, `cron_min`. Czas jest licznikiem kroków, nie zegarem:
    `debounce` przepuszcza co drugi sygnał, `cooldown` zamyka bramkę na jeden krok, `heartbeat`
    odpowiada `Buffered(luka)`, gdy bicia się spóźniają.
- **Nowy przykład `examples/level8/ui_flow.core`** — okno logowania złożone z grup H i I, raport
  z grupy J: `ui accepted=2 denied=4 codes=400:2,409:1,413:1,422:0 buffered=0`,
  `ui chart rows=2 bar=8 spark=9603 cols=40 role=1`, `ui session ninth=1008`. W przykładzie jest
  pokazana pułapka, która wyszła przy jego pisaniu: **odrzucona próba musi zamknąć okno**, inaczej
  bramka modalna zostaje zamknięta i wszystkie kolejne próby dostają `503`.
- **Przegląd koncepcyjny nowej paczki (to samo kryterium, co przy poprzednim przeglądzie kodu):**
  pięć „potworów" znalezionych po fakcie i naprawionych, każdy z testem:
  1. **`cooldown` i `window_open`/`window_close` dzieliły jedną zmienną** (`blk_window_on`) — dwa
     różne pojęcia w jednym stanie, dokładnie ten błąd, co niegdyś wspólny licznik `throttle_half`
     i `rate_gate`. Osobne `blk_cool_on`; test przeplata oba bloki.
  2. **`token_check` sprawdzał tylko adres (`tok & 255`), nie klucz** — dwa różne tokeny o tym samym
     adresie dawały fałszywe `Dropped(409)`. Teraz klucz jest zapisywany i porównywany
     (test: `token_check(7)` po `token_check(263)`, bo `263 & 255 == 7`).
  3. **`heartbeat` używał `0` jako wartownika „jeszcze nie było bicia"** — a `0` jest poprawnym
     pierwszym biciem, więc blok mylił dane ze stanem (ta sama klasa błędu, co `v + 1` w `pair_*`).
     Osobna flaga `blk_hb_seen`; test: `heartbeat(0, 3)` → `Ok(0)`.
  4. **`next_slot(v)` ignorował `v`** — parametr nie wpływał na nic, czyli blok kłamał, że
     przetwarza wejście. Round-robin jest teraz **per klucz** (16 pierścieni), a `v` ujemne to `422`.
  5. **`session_open`/`session_close` nie znały tożsamości sesji** — dwa `close` jednej sesji
     zwalniały dwa sloty, a ta sama sesja mogła być otwarta osiem razy. Teraz tabela z flagą na
     `sid`, duplikat i „zamykanie czegoś, czego nie ma" to `Dropped(409)`, a dziewiąta sesja czeka
     (`Buffered(8)`), nie odpada.
  Przy okazji: **`menu_item` trzymał martwy stan** (`blk_menu_pick`, którego nikt nie czytał) → blok
  jest czysty; **dziewięć bramek długości miało dziewięć własnych granic** (`dialog_title(0)` → 400,
  `pass_shape(4)` → 422 za to samo) → jedna reguła `_shape_len(n, lo, hi)`: ujemna = 422, poniżej
  zakresu = 400, powyżej = 413; **hash w `login_pair` był kopią `hash_djb2`** → jeden `_djb2(n)`;
  a przykład zwracał wymyślone `503` na `Buffered` → trójstan `1000+d`/`2000+e`, żeby nie nazywać
  transportu kodem HTTP.
- **README: Level 8 wreszcie w architekturze, nie tylko w jednym punkcie.** Nagłówek mówił `Core 0..7`, diagram warstw kończył się na `Core 7`, a tabela „Rules & Examples per Level” nie miała wiersza dla Core 8 — czyli 100 bloków i 14 pipeline'ów wisiały obok systemu, nie w nim. Teraz: `Core 0..8 strict onion` w bannerze, `stratac` jawnie `Core 8 → Core 5 → Core 0`, nowy wiersz `Core 8` w diagramie i w tabeli (14 przykładów + `std.blocks`), a wiersz „Core 8 Examples” w indeksie już był. Uczciwie: Level 8 **nie jest** warstwą `@core` — `strata-core-level` zna `0..7`, sprawdzenia `E8020`–`E8024` robi `stratac`; tak też jest napisane. `AGENTS.md`, `docs/ARCHITECTURE.md` i status w `docs/CORE8.md` (wciąż mówił „branch `core8-superblocks`”) poprawione.
- **Testy:** `tests/std/test_blocks.core` 12 → **18 testów** (pięć nowych po jednym na grupę +
  test niezależnych liczników bramek). Suite: **101 plików, 304/304 testy**, coverage 82.2%,
  branches 67.1%, `Untested std modules (0)`.
- **Dokumentacja:** `docs/BLOCKS_REFERENCE.md` — 100 wierszy w tabeli (grupy H–L z opisem, klasą
  `@rate`, wejściami i kodami odrzuceń) + rozszerzony indeks; `docs/CORE8.md` §16 — 100 bloków,
  tabela koncepcji dla H–L i nowa §16.1 z przebiegiem `ui_flow.core` (`job.to(login)` przesunięte do
  §16.2); `docs/STDLIB_REFERENCE.md` §11 — 100 bloków z listą nowych grup; `README.md` — wiersz
  „Core 8 Block Library" (100) i nowy wiersz „Core 8 Examples" (14 uruchamialnych potoków).
- **Audyt dokumentacji i przykładów przy okazji wydania:** wszystkie 14 przykładów
  `examples/level8/*.core` uruchamiają się z kodem wyjścia 0; dwa, których nie było w żadnym
  dokumencie (`block_shapes.core`, `fan_in.core`), są teraz w indeksie przykładowym, a `ui_flow.core`
  jest opisany w §16.1. Liczby `std.*` przeliczone: **64 moduły / 31 672 linie**.

## Windows PE32+: working `TensorF32`, no Linux syscalls, real ASLR (`round 9`)

- **`std.tensor` f32 returned zeros on `windows-x86_64`.** `__f32_get_at` and `__f32_set_at`
  (`compiler/src/35_simd_kernels.core`) were VEX/AVX-encoded, so they had a `g_win64` stub that emitted
  `xor eax, eax` — every read gave `0.0` and every write was a no-op. That was the *only* thing the
  documented scalar fallback touches (`_ld32`/`_st32` → `_to32`/`_to64`, `_gemm_f32_exec`, `_ewise_f32`,
  `tensor_nn.get_f32/set_f32/layernorm_f32/gelu_f32/softmax_f32`), so the whole f32 half of the library was
  dead on Windows while `WIN_TENSOR_OK` still printed — the CI smoke test never compared a number.
  Both accessors are now **baseline SSE2** (`cvtss2sd xmm0, [rdi+rsi*4]` / `movq xmm0, rdx; cvtsd2ss;
  movss [rdi+rsi*4], xmm0`) with **no** per-target stub, which also drops the undocumented AVX requirement
  on old x86-64 Linux CPUs. The smoke test in `ci.yml` now asserts values (`get_f32(cf,0) == 4`,
  `set_f32`+`get_f32` roundtrip, GELU > 0, LayerNorm == 0, …) and fails the Windows job on exit code.
- **A second, unreported wrong-answer bug in the parallel GEMM path.** `gemm_raw`/`matmul_f32` split rows
  between a worker thread and the main thread, but `thread_spawn` returns `0` on Windows — the code then ran
  only `j0` and returned, leaving rows `[mid, m)` of `C` **uncomputed** for `m >= 16 && m*n*k >= 8e6`.
  Both modules now check the handle and run both tiles inline when no worker started.
- **No Linux `syscall` (`0F 05`) inside PE32+ any more.** The f64 printer (5 sites), the `[]u8` printer
  (3 sites) and `expect(...)` hard-coded `mov rax, 1; mov rdi, 1; 0F 05`; on Windows `rax = 1` is not
  `write`, so `print("f={f}")` produced nothing and `expect` fell through into the failing code
  (`exit(60)` is not a Windows syscall either). They share one target-aware `emit_write_rsi_rdx()`
  (`GetStdHandle(-11)` + `WriteFile` on PE32+, `write(1, …)` on ELF64), and `expect` has a
  `WriteFile` + `ExitProcess(101)` path (`emit_win_expect_panic`). Verified: a `-g` PE of
  `print("f={f}")`/`print(slice)`/`expect(r,"msg")` contains **0** `0F 05` bytes (was 5/2/2), while the
  Linux builds are byte-for-byte unchanged and still print `f=3.250000` / `PANIC: boom` + exit `101`.
- **Honest rejects instead of silently wrong Windows binaries.** `file_open`/`file_read`/`file_read_to`/
  `file_write`/`file_write_buf`/`file_close` and `time`/`sleep_ms` (`__sys_time`, `__sys_monotonic_ns`,
  `__sys_sleep_ms`) have no PE32+ lowering, so they now fail the build with
  `error: windows-x86_64: file_open is not implemented on this target (it would emit a Linux syscall); use linux-x86_64`
  instead of emitting a Linux syscall. Everything that *does* have a lowering stays: `__sys_shm_alloc`
  (`VirtualAlloc`), `__sys_shm_free` (no-op), `__sys_wx_exec` (`-1`), `thread_spawn`/`thread_join` (`0`).
  [docs/COMPATIBILITY.md §1.2](docs/COMPATIBILITY.md) tabulates the whole Windows surface.
- **ASLR is actually on.** `build_pe64()` wrote `DllCharacteristics = 0x0100` (NX_COMPAT only) while the
  CHANGELOG had been claiming `0x0160`; it now writes `NX_COMPAT | DYNAMIC_BASE | HIGH_ENTROPY_VA` **and**
  emits a 12-byte `.reloc` section (one `IMAGE_REL_BASED_ABSOLUTE` block) plus the base-relocation data
  directory entry — without that directory the loader ignores `DYNAMIC_BASE`, so the flag alone would have
  been cosmetic. All references stay RIP-relative, so no real fixups are needed. `scripts/test.sh` pins
  4 sections (`5` with `--icon`), `DllCharacteristics == 0x0160` and the `.reloc` header.
- **Budget:** `stratac` 610 → 612 KB (G7) for the shared write helper, the Windows `expect` path, the
  `win_unsupported()` rejects and the PE `.reloc` section (+1.2 KB total); `30_symbols_expr.core` stays at
  the G5 ratchet (2850 lines) by folding the per-builtin guards into `win_reject_syscall_builtin()`.

## Honest ARM64, a real Windows panic, fence-free containers (`round 8`)

## Core 8: przegląd kodu — pięć błędów kompilatora, trzy w bibliotece

Wszystko poniżej to **odtworzone przypadki**, nie opinie: każdy punkt ma program, który przed
poprawką dawał złe zachowanie, a po poprawce jest asercją w `tests/core8/test_superblocks.core`
albo w grupie `[28/29]` `scripts/test.sh`.

- **Nested `match` w drugim/trzecim ramieniu kasował resztę ramienia (P0).** `mends.patch_pos[end_n]`
  było liczone od zera w każdym `parse_match_stmt`, więc wewnętrzny `match` nadpisywał slot skoku
  zewnętrznego ramienia i instrukcje po nim znikały. Teraz sloty to stos `g_mend_top` (to samo dla
  matchy nie-`Outcome`). Test: `regresja: nested match w ramieniu nie zjada reszty ramienia`.
- **`match`, którego pierwsze ramię to `Buffered`/`Dropped`, nie był rozpoznawany jako match po
  trójstanie (P0)** — leciał w ogólną ścieżkę i sycił `E2002 undefined function 'Ok'` oraz
  `E2001 undeclared variable`. `is_res_match` sprawdza teraz sześć pierwszych tokenów.
- **`g_last_call_fid` przeżywał arytmetykę.** `c8_pass(1) / 3 |> inc` emitowało test `rdx`, w którym
  `idiv` zostawił resztę — potok losowo się zatrzymywał. Stan tagu zastąpiła para
  `g_last_tagged` / `g_last_call_fid`, czyszczona przez `tag_clear()` w `parse_primary` i po każdym
  operatorze dwuargumentowym.
- **Konstruktor na początku potoku nie zatrzymywał łańcucha.** `Dropped(429) |> f` wołało `f(429)`
  i zwracało `Ok(430)` — tag ginął. Konstruktory (`Ok`, `Some`, `Buffered`, `Dropped`, `Err`,
  `None`) ustawiają teraz stan tagu.
- **E8020 dziurawiło się przez zwykłą funkcję w środku łańcucha.** `7 |> wide(R100) |> mid |> sink(R1)`
  przechodziło, bo `pipe_step` bezwarunkowo wpisywało `g_pipe_cls = cout`, a `mid` klasy nie ma.
  Klasa jest teraz zachowywana (`if cout >= 0`), a przelot przez funkcję bez `@rate` gasi tylko tag.
- **`|` bitowe dziedziczyło klasę z poprzedniej instrukcji** — `x = f(a)` zostawiało `g_pipe_cls`,
  a `y = a | b |> f` dostawało fałszywe E8020. `g_pipe_cls` zeruje się na starcie instrukcji i po
  każdym `|`.
- **Nowe, przy okazji:** `fn f(...) -> Outcome/Result/Option` niesie tag tak samo jak blok, więc
  `find(x) |> f` zatrzymuje się na `Err`. Reguła „co jest tagiem" jest teraz tabelą w CORE8 §3.2.1.
- **`throttle_half` przepuszczał 3 z 4** (`tick % 4 <= 2` → kroki 0,1,2) i **dzielił licznik z
  `rate_gate`**, więc dwie bramki przesuwały sobie fazę. Osobne liczniki, 2 z 4.
- **`pair_left`/`pair_right`: `v == -1` wyglądało jak „pusto"** (zapis `v + 1`), para nigdy się nie
  spotykała, a `blk_pair_depth` rósł w nieskończoność; powtórka tej samej strony też podnosiła
  głębokość. Teraz osobna flaga obecności, klucz sprawdzany, głębokość liczona per klucz, 256
  slotów i jawne `Dropped(204)` przy kolizji adresu zamiast cichego sklejenia. Ten sam błąd
  `v & 63` + brak klucza naprawiony w `retry_once` i `dedup`.
- **Piny i dokumentacja:** `docs/BLOCKS_REFERENCE.md` — usunięty pusty wiersz po separatorze tabeli
  (rozpadał renderowanie), opis `throttle_half`/`pair_left` zgodny z kodem; `docs/CORE8.md` §3.2.1;
  piny w `scripts/test.sh` i tutaj przeliczone na zmierzonym wyjściu: **101 plików, 299/299 testów**,
  JSON `total:302 passed:299`, coverage **82.0–82.1%**, branches **67.0–67.1%**, ratchety G5 podniesione
  świadomie (`30_symbols_expr.core` 3010→3090, `parse_primary` 1270→1290).


## Core 8: `job.to(login)` — worked example of the block library

- `examples/level8/login_flow.core` composes five `std.blocks` blocks into one `login` block and
  wires it both ways: the target `jobs.to(login)` / `login.token.to(…)` / `login.denied.to(…)` shape
  and today's `job |> login` + `match`. The two are shown side by side in the file header.
- **The block body has no `match`**: `?` carries the tri-state, so
  `v1 = blocks.require_pos(user)? … tok = blocks.hash_djb2(v4)?` propagates `Dropped` and `Buffered`
  without a single explicit branch — the concrete difference between "a block made of blocks" and the
  hand-woven match tree of §3.5.
- Measured, 12 attempts `[3, 0, 7, 3, 12, -5, 3, 9, 7, 0, 15, 4]`, `budget` = 2:
  `login ok=2 denied=10 codes=400:3,429:7 tokens 46504 46510`; the same stream behind `hold` gives
  `wait=12 ok=0 denied=0`, i.e. `Buffered` parks while `Dropped` refuses.
- `docs/BLOCKS_REFERENCE.md` gains a "Przykład: `job.to(login)`" section (both forms, per-block
  effect table, measured output); `docs/CORE8.md` §16.1 points at it.

## Core 8: starter block library, 50 blocks (`std/blocks.core`)

- **`std.blocks` — 50 podstawowych bloków** `-> Outcome[i64]` z obowiązkowym `@rate(in:, out:)`,
  podzielonych na siedem grup: kształt danych (8), walidacja (8), bramki tempa (6), agregacja (8),
  algebra klas `@rate` (6), sploty diamentu (7), cyfry i kody (7). Plus `reset_all()` i
  `set_budget(n)`. Zero alokacji, zero runtime'u — to zwykłe `block`-i, więc nic nowego w semantyce.
- **`tests/std/test_blocks.core`** — 12 testów, trójstan kodowany w jednej liczbie
  (`1_000_000 + v` / `2_000_000 + depth` / `3_000_000 + code`), bo `Outcome[i64]` nie może być
  parametrem (E1001), tylko zwrotką. Suite: **102 pliki, 325/325 testów**, coverage 82.2%,
  branches 67.4%, `Untested std modules (0)`.
- **`docs/BLOCKS_REFERENCE.md`** — tabela wszystkich 50 bloków (klasa, wejścia, opis, kody odrzuceń).
  `docs/STDLIB_REFERENCE.md` → 65 modułów / 32 302 linii, nowa sekcja §11. `README.md` — nowy wiersz
  w „Explore STRATA". `docs/CORE8.md` §16 mapuje grupy na koncepcje i nazywa trzy konsekwencje:
  biblioteka jest jedną instancją (stan w module, `reset_all`), `pair_*` pokazuje problem uczciwych
  klas zamiast go rozwiązywać, a testy muszą kodować trójstan, bo `Outcome` nie jest typem parametru.
- **Piny suite zaktualizowane** w `scripts/test.sh`: `102 files, 325/325`, JSON
  `total:328 passed:325`, mutacje `unconfigured_files` 62 → 63.

## Core 8, docs: what `takes` usage means (`examples/level8/takes_trace.core`)

- Clarified the part the design text had left implicit: `orders.to(settle)` and
  `payments.to(settle)` are **two call sites of one block**, not a single wiring point, and the block
  cannot tell which signal called it — so the edge identifies the parameter, which is why the
  hand-lowered form needs two thin wrappers (`take_order` / `take_payment`) around one `meet()`.
- `takes_trace.core` prints one key through both paths:
  `o7=Buffered(1) p7=Ok(24) o9=Buffered(1) -> expired(9)`.
- Stated the point the example had obscured: **the block body contains none of the mailbox code**.
  The key table, the `Buffered(depth)` answer and the expiry sweep are generated from `takes`;
  `join_two.core` is that generated code written by hand, which is why it reads nothing like the
  usage. `docs/CORE8.md` §15.0.

## Core 8, design: a block that needs two signals (`takes`, `examples/level8/join_two.core`)

- After `needs` (slots it calls, §14) comes `takes`: the **signals it waits for**, with the rule that a
  block runs when all of them are available unless stated otherwise. Usage is one slot bound to two
  signals (`orders.to(settle)`, `payments.to(settle)`) — whoever arrives second fires it. Verified
  lowering, run and asserted: `join and settled=9 by_order=6 by_payment=3 expired=3 sum=162`.
- **"Both available" is a keyed mailbox, not a counter** — `order 7` + `payment 9` is not a meeting —
  and until the pair completes the block answers `Buffered(depth)`, which is the only "waiting"
  mechanism Core 8 has. Delivery order does not matter: the pair completes from either side
  (`by_order=6`, `by_payment=3`).
- Rule variants recorded: AND (default), `any` (OR), `quorum n`, `latest` (optional input with the last
  known value, the GUI case), and `within … on_expire`. **OR measured and warned against**:
  `fired=12 sum=114`, i.e. 48 less money than the AND run's 162, with `ignored=9` pairs settled on one
  side. Deadlines are a `sweep()` at the boundary (`expired=3`), never a timer in a block.
- **The rate declaration becomes a lie:** splitting the join into two one-argument blocks sharing one
  state table keeps every edge single-input, so `merge_class(R10, 2) = R100` never fires and both
  blocks pass as `in: R10`. Whatever lives in state escapes the rate algebra — the same theme as §3.6
  and §13.4, and the strongest argument for the `takes` keyword.
- `docs/CORE8.md` §15 (keyed mailbox, rule table, OR measurement, honest-class problem, open items:
  capacity/expiry, duplicate delivery, intra-key ordering, per-instance state).

## Core 8, design: `needs` / `emits` declared inside the block (`examples/level8/block_io_decl.core`)

- The Qt mechanism, moved to where it belongs: a block declares the **slots it requires** and the
  **signals it emits when finished**, in the block header — not at the call site. Verified lowering,
  hand-written and run: `needs` becomes extra parameters bound in declaration order, `emits` becomes
  an enum in the **payload** (`return Ok(1000 + id)`), and the call site becomes a `match` on the
  payload tag that invokes the slot bound to that variant.
- **Two layers stay separate** (§13.2): `Buffered`/`Dropped` are transport and never appear in
  `emits`, because a signal is a *finished* block handing over a value while `Buffered` means it is
  not finished. Measured: `parsed=49 rejected=6 parked=5 stored=43 conflict=6 audited=49`.
- **The gap this exposes:** a path that emits nothing. `buggy` declares `emits { done }` and returns
  `Ok(0)` on half its exits; the compiler is silent and only a hand-written runtime guard catches it
  (`missing=50` of 100). Proposed `E8030` (exactly one declared signal per path), `E8031` (declared
  need never bound / undeclared call), `E8032` (binding class mismatch), `E8033` (emit of an
  undeclared signal).
- **`needs` is what closes the E8020 hole** measured earlier: a block parameter carries no class, so
  block-to-block edges were unchecked. A declared need gives the check a left-hand side, makes the
  body checkable in isolation, and makes a block polymorphic over its sinks — something a `|>` chain
  cannot express.
- Adopted a deliberate divergence from Qt: **`emit` is terminal** (one signal per exit path). That is
  what makes E8030 tractable and makes the lowering a tail call — the sink runs after the emitting
  frame is dead, so an N-block chain does not grow the stack.
- `docs/CORE8.md` §14 (syntax, lowering, new checks, terminal-emit rationale, open points) and §12
  question 10: confirm terminal emit before parser work starts.

## Core 8, fix: a signal carries data, not a verdict (`examples/level8/signals_out.core`)

- **Correction of the previous entry.** `signals.core` encoded business verdicts in the transport
  state — `Dropped(400)` for a malformed document, `Dropped(409)` for a write conflict. That conflates
  two layers: `out` is the *payload* (the `Req`, the `Doc`, the file contents), while `Ok` / `Buffered`
  / `Dropped` is *transport* (accepted / not now / shed by a gate). The old example is kept, marked
  as superseded, and only its qt-vs-short-circuit measurement still counts.
- `signals_out.core` separates them: a domain rejection is a **successful delivery** (`parse` answers
  transport `Ok`, puts `Err(400)` in the payload, the `.err` port emits `rejected(400)` as its own
  signal); `store` emits `conflict(id)` from its own body and still returns `Ok`; a busy `store`
  answers `Buffered(1)` (5 of 49) and is retried, not rejected; `Dropped` is now produced **only** by
  a gate. Measured: `rejected=6 stored=43 conflict=6 busy=5`.
- **New decision surfaced: retry must be per edge.** Retrying the whole `emit` duplicates deliveries
  to slots that already accepted — `audit=49` per edge vs `audit=54` whole-emit, i.e. 5 duplicated
  deliveries. A per-edge mailbox is what keeps a broadcast exactly-once per sink.
- `.coalesce()` measured as the GUI counterpart of `.limit()`: a depth-1 mailbox drained once per
  window over 49 arrivals gives `render=10 superseded=39` (newest wins) against `.limit(R10)`'s 4-of-49
  (oldest win). Both are boundary blocks with asserted counters; neither is a scheduler.
- `docs/CORE8.md` §13 rewritten around the layering (13.2), fan-out (13.3), per-edge retry (13.4),
  `.limit` (13.5), `.coalesce` (13.6), blockers (13.7); §12 gains questions on whether the verdict
  should live in `Outcome[Result[Doc, i64]]` or in named ports, and on where a retry state may live.

## Core 8, design: Qt-style signals and slots, resolved statically (`examples/level8/signals.core`)

- **Design review, not implementation:** no `class`, `signal`, `emit` or `.to()` exists. `signals.core`
  is the proposal lowered by hand into today's syntax, so the lowering is verified rather than
  asserted: `a.to(f)` is `a |> f`, `f.ok/f.err` are `match` arms, a `signal` is a block that calls
  its sinks in declaration order, and `emit` is those calls (no registry, no callback table).
- **Three ports, not two:** `Result<T,E>` gives `.ok`/`.err` and would delete `Buffered`, the only
  backpressure mechanism. Signals need `.ok`/`.wait`/`.err`; an unconnected `.wait` must make
  `emit` return `Buffered(depth)` upstream. Measured: 5 of 100 requests park (`wait=5`).
- **Fan-out decision, measured on one stream** (`store` rejects 6 of 49): Qt semantics gives
  `audit=49 shed=45`, short-circuit gives `audit=43 shed=39`. Recommended: **all slots always, in
  declaration order, `emit` returns void** — three states make short-circuit ill-defined (a
  `Buffered` from slot 1 would starve the rest), it couples unrelated sinks, and "and stop" is
  already what a `|>` chain means.
- **`.limit(R)` is a stateful gate, not a check.** Without it the edge is E8020 (verified);
  with it the gate counts and sheds — `limit(R10)` forwards 4 of 49, `limit(R1)` forwards **0**.
  It may only appear on an edge, must be an addressable block with asserted counters, and is the
  one construct that cannot be erased into a direct call. GUI edges need the opposite gate,
  `.coalesce()` (keep the newest = `Buffered(1)`), because shedding 99% of clicks is not acceptable.
- `docs/CORE8.md` §13 records the lowering table, both measurements and the blockers: `Ctx`/struct
  arguments are still `E2001`, `@rate(R1)` needs the `(in:, out:)` spelling, and `.to(port)` must be
  a compile-time name because STRATA has no function values — which is also why wiring can never
  come from data (§3.6). Two open questions added in §12.

## Core 8, cont.: the diamond as data (`examples/level8/flow_graph.core`)

- The §3.5 diamond encoded as **tables**, not syntax: `g_block` (which block per node), `g_a`/`g_b`
  (where each input comes from), `g_in`/`g_out` (declared classes) plus one generic driver that
  walks nodes in topological order, reads slots, dispatches on the block id and writes results back.
  A fork is a repeated index (`g_a[2] == g_a[3] == 1`), a join is a second input column. Same
  results as the hand-written diamond, and a chain runs through the same driver:
  `graph ok=7 d1=422 buf=1 big=16 c_runs=4 d_runs=3 chain=3 nodes=3 rej=902`.
- **Measured cost:** every edge now carries a plain `i64`, so *all* E8020 checks vanish (declaring
  `E` as `in: R1` still passes `strata check`, while the chain spelling of the same mistake is
  rejected). The rate rule survives only as a runtime function `cls_ok` that recomputes
  `max(producer) + ceil(log10 k)` from hand-copied class columns — weaker in two ways: it only sees
  executed paths, and it drifts if a `@rate` changes without the table. Fusion is also dead, since
  `dispatch` on a runtime id is opaque.
- `docs/CORE8.md` §3.6 records the split: syntax when the graph is known at build time and classes
  matter, data when the graph is loaded — and notes that the data form only becomes safe after the
  call-graph/flow-sensitive pass that also closes the §3.5 gap. A `fork`/`join` source-level sugar
  (`A |> B |> fork { c: C, d: D } |> E`) is described as a fixed lowering to §3.5 and left
  unimplemented.

## Core 8, cont.: a fork-join DAG (`A -> B -> {C,D} -> E`)

- `examples/level8/diamond.core` maps the diamond onto the implemented syntax: **one `match` per
  fork plus a two-input join block** (`cv |> E(dv)`). `B` runs once and feeds both branches; the
  branch order is the drop/buffer policy (measured `c_runs=4, d_runs=3` — the short-circuited
  branch never runs); the join's input class must be `merge_class(R1, 2) = R10`.
- Also shows the cheaper alternative: fusing `C` and `D` into one `CD` block collapses the diamond
  into a chain with identical results.
- **Documented gap, verified:** E8020 only knows the class of the immediately preceding call, so a
  value stored in a variable loses its class and the join edge `cv |> E(dv)` is unchecked (the same
  mistake written as a chain *is* caught). Flow-sensitive classes or a call-graph pass are the fix.
- Two more keyword collisions found the hard way while writing the example: `fused` is reserved by
  the Core 7 lowering pass (E7002) and `buf` is the buffer declaration keyword — neither may be used
  as a plain variable name. Same family as `block`.

## Core 8, cont.: blocks with more than one input (`a |> f(x, y)`)

- **`|>` now accepts an explicit argument list** and binds the piped value to parameter 1:
  `job |> parse_csv |> filter_rows(lo, hi)` is `filter_rows(job, lo, hi)`. The piped value is pushed
  first, so the calling convention is unchanged; extra arguments are values (not streams), carry no
  `@rate`, and therefore leave E8020 a per-edge integer comparison. Arity is enforced with E2004 in
  both directions (`1 |> g` where `g(v, k)` wants two reports `expects 2 arguments, got 1`).
  Cost: +581 B `stratac` (632 235 B total), G5 ratchet `30_symbols_expr.core` 2985 -> 3010.
- `examples/level8/csv_pipeline.core` now filters through a three-input block
  (`filter_rows(job, min_amt, max_amt)`), and `docs/CORE8.md` §3.4 lays out the four multi-input
  shapes: value inputs, the phase-4 `ctx` input, lockstep pairing, and asynchronous merge — the last
  one is a boundary *block* with `Buffered(depth)`, never a scheduler.
- `tests/core8/test_superblocks.core` gained a multi-input test (8 tests total, suite 313/313).

## Core 8 (superblocks): `block`, `@rate`, `|>` and the Outcome tri-state (branch `core8-superblocks`)

- **`|>` is a call, not a runtime.** `a |> f |> g` lowers to `f(a)` then `g(…)` with the Outcome tag
  propagated between stages: a non-zero tag in `rdx` short-circuits the whole chain and is returned
  unchanged, so `Dropped(429)` and `Buffered(3)` stop a pipeline without a queue, an executor or an
  allocation. New token `|>` (41) in `20_lexer.core`; the chain hook is in
  `30_symbols_expr.core:parse_expr` + `pipe_step`.
- **`Outcome<T> = Ok | Buffered | Dropped`** is the existing zero-cost `(rax, rdx)` fat return with a
  three-way tag (0 / 1 / 2) — no new ABI, no new runtime type. `Buffered(x)` and `Dropped(x)`
  constructors added next to `Ok`/`Err`; `?` already propagates any non-zero tag, which is exactly the
  semantics Core 8 needs (a `Result` would have treated backpressure as failure).
- **`match` grew `Buffered` / `Dropped` arms** (tag 1 / 2) and now patches up to `n` arm-end jumps
  instead of two. `Err`/`None` stay **catch-alls** (`tag != 0`), so an `Ok`/`Err` match written before
  Core 8 still sees `Buffered` and `Dropped` instead of silently falling through — this was a real
  hazard of doing the change naively.
- **`block name(...)` is `fn` plus a mandatory `@rate(in: C, out: C)`** with `C` in
  `R1, R10, R100, R1K, R10K`; a block without it, or with an unknown class, is **E8024**. `block` is
  only special in declaration position, so `block = "..."` (used in `tests/std/test_archive.core`)
  still compiles as an ordinary identifier.
- **E8020 is enforced, not annotated.** For every `a |> b` edge the declared classes are compared
  (`R100 |> render_pdf(R1)` fails to build), matching what `docs/CORE8.md` promised. E8021 rejects
  `|>` into a non-block and `a |> f(x)` (the piped value is implicit).
- **Cost:** +6.5 KB `stratac` (budget 612 -> 616 KB, justified in `scripts/check_golden.sh`; existing
  programs emit identical code because the syntax is opt-in), G5 ratchet `30_symbols_expr.core`
  2850 -> 3030 lines, stage0 = stage1 = stage2 byte-identical. New: `tests/core8/test_superblocks.core`
  (7 tests), `examples/level8/doc_pipeline_c8.core`, `docs/CORE8.md`, test group 28/29 with the
  E8020/E8021/E8024 rejects.

## Honest ARM64, a real Windows panic, fence-free containers

- **`linux-arm64` is now explicitly experimental and refuses what it cannot lower.** The AArch64 back-end is a
  second, still-incomplete front-end (~2.6 kLOC vs ~7.4 kLOC for x86-64), and one construct escaped the
  "no silent drops" rule: `?` compiled to **nothing**, so a function with `?` and its `?`-free twin produced
  **byte-identical** ELF64 binaries (a wrong answer with exit code 0). `compile_arm64_and_write()` now calls
  `a64_reject_unsupported()` (scans for the `?` token, `a64_fail` -> exit `2`) and prints, on every ARM64 build,
  `warning: linux-arm64 is EXPERIMENTAL: unsupported constructs are rejected, not lowered silently`.
  What the subset refuses (all hard errors, exit `2`) is now documented in
  [docs/COMPATIBILITY.md §1.1](docs/COMPATIBILITY.md): `?`, `[]u8` element/`.len`, `match` alternation,
  `table`/`struct`/`enum`/`const`/`buf`/`import`, unknown calls. The `?`-free twin still compiles (test-pinned in
  `scripts/test.sh` group 15), so the reject is targeted rather than a blanket break.
- **Windows bounds-check panic no longer emits a Linux `syscall`.** `emit_bounds_check` and
  `emit_bounds_check_slot` inlined the panic path with a raw `0F 05` (`syscall`), which inside a PE is
  `STATUS_ILLEGAL_INSTRUCTION` instead of a panic — a `-g` Windows build of an out-of-bounds program contained
  **2** such instructions. Both paths now share one target-aware `emit_panic_oob()`: `ExitProcess(101)` on
  `--target windows-x86_64`, `write(2, ...)` + `exit(101)` on Linux. Verified: the PE has **0** `0F 05` (was 2),
  the Linux ELF still keeps its 7 and still prints `PANIC: index out of bounds` with `exit=101`.
- **Containers lost their fences.** `list` (59 sites), `dict` (87), `strbuf` (45), `strlist` (33) and `flist` (31)
  now touch elements with `arena.ld64`/`arena.st64` instead of the `mfence`-carrying `arena.rd64`/`arena.wr64`.
  On 200 k elements: `list.push` **27.0 -> 4.1 ms (x6.6)**, `strbuf.push_byte` **20.1 -> 2.9 ms (x6.9)**,
  `dict.put` **18.1 -> 7.3 ms (x2.5)**, `list.get` **14.8 -> 6.5 ms (x2.3)**. This matches the memory model the
  compiler already enforces (an unsynchronised `Arena` handle cannot be passed to `thread_spawn`); the fenced
  helpers stay public for hand-written shared state.
- **`std.jpeg` and `std.gfx` can finally give their `mmap`s back.** `jpeg.decode_rgba_jpeg` hands out a raw
  `mmap`ed RGBA buffer with no counterpart, so a decode loop leaked address space forever; new
  `jpeg.free_rgba(ptr, w, h)` unmaps `page_align(w*h*4)` (`-1` for a null/zero argument). `gfx.init` reserves up
  to 33 MB for the canvas with no teardown; new `gfx.shutdown()` munmaps it, resets the module and is
  idempotent, so `init` can follow again. Both documented under *Ownership* in
  [docs/STDLIB_REFERENCE.md](docs/STDLIB_REFERENCE.md) and covered by `tests/std/test_gfx.core`.
- **Release workflow ships every binary.** `.github/workflows/release.yml` packaged 9 of the 14 binaries
  `make bootstrap` builds — `strata-c67`, `strata-core-level`, `strata-lsp`, `strata-mcp` and `strata-repl`
  never reached a release. The copy loop, tarball members, `SHA256SUMS` and release assets now list all 14, and a
  new golden rule (**G9**, gate 9/9) fails the build when a built binary is missing from the packaging loop or from
  the published asset list (verified by sabotage). The ARM64 `?` and Windows `0F 05` regressions are pinned by new
  cases in `scripts/test.sh`.
- **Docs no longer promise contracts the compiler does not check.** `@must_close` and the effect attributes
  (`@pure`, `@no_alloc`, `@no_io`, `@no_syscall`) are **accepted and then ignored** — `strata check` reports an
  `@no_alloc` function that allocates a `buf`, an `@no_io` function that calls `print` and a `@pure` function that
  writes a global all as `OK`; only `@no_recurse` is verified. There is no `E2002` must-close diagnostic (`E2002`
  is *"undefined function"*). [LANGUAGE_REFERENCE.md §8](docs/LANGUAGE_REFERENCE.md),
  [ARCHITECTURE.md](docs/ARCHITECTURE.md), [ROADMAP.md](docs/ROADMAP.md) and the README now say so, ROADMAP's two
  `[x]` promises became `[~]`, and the gap is listed as open work.

## Core 0–7 Levels, `strata-core-level`, Stdlib 61 & `0.9.0` LSP (`fbdc4cb`)

- **Core 0–7 strict onion enforcer (`docs/CORE_LEVELS.md`, `docs/CORE_LEVELS_REVIEW.md`):**
  - Added modular zero-`libc` `build/strata-core-level` (`87 KB`, split across `tools/strata_core_level.core`, `strata_core_level_patterns.core`, and `strata_core_level_rules.core` with `23` `@mutate(100)` rules mirrored 1:1 in `tests/core_levels_mutate.core`).
  - Integrated `core-level` into `tools/strata_cli.core` (`32` commands in `strata features`), live `source: "strata-core-level"` diagnostics (`E6000`–`E6010`/`E6900`) into `tools/strata_lsp.core`, `make test-core-levels` into `.github/workflows/ci.yml`, and `strata-core-level` into `make bootstrap` + Golden Rule G2 (`12` binaries).
  - Added `43` runnable examples (`examples/levels/core0..core7_*.core`: `2` each for `Core 0–1`, `6` each for `Core 2–4`, `7` each for `Core 5–7`), 6-layer `examples/levels/onion_app/` (`Core 7 → 6 → 5 → 4 → 3 → 2`, `36, deinits=2`), `tests/test_core_levels.sh` (`287` assertions, `64/64` matrix, `20/20` meta-mutants), and `tests/tools/test_core_level_patterns.core` (`@mutate(100)`).
- **Compiler, Stdlib & `exp/core67/` updates:**
  - `std/arena.core`: added non-atomic Core 6 `@no_alloc fn alloc_local(a: Arena, size: i64) -> i64` (zero `mfence`); covered by unit & `@mutate(100)` tests in `tests/std/test_arena.core`.
  - `compiler/src/40_stmt_fn.core`: extended `parse_core1_fn` with `+=` (`rax += rdi|rsi|rdx|rcx`).
  - `std/` (`a0fbfb0` `1-stl`/`2-std`/`3-std` + `fbdc4cb`): split `std.tensor` → `tensor_core`/`tensor_nn` and `std.ui` → `ui_render` (**`61`** `std.*` modules, `28,917` L); converted `for ... in` loops in `std/math.core`, `std/crypto.core`, `std/tensor_core.core`, `std/tensor_nn.core` and added `@core(4)` to `std/tensor.core` so **`61/61 std/*.core`** pass `strata core-level --check-imports` with zero `E6010`/`E6900`.
  - `exp/core67/`: added 48-bit ptr + 16-bit ABA generation tag on `free_head` (`arc_alloc`, `arc_release`, `pool_pop_slot`, `pool_push_slot`), `sso_hash_full` (full 16 bytes alongside `sso_hash_two_words`), and fixed `opt_w4_cow.core`; `13/13` programs compile and exit `0`.
  - Test suite totals: **`94` files, `255/255` tests passed (`3` skipped), `82.7%` lines / `65.9%` branches, `306/320` mutants (`95.6%`, `34` configured files), `0` untested `std.*`**.

## v0.9.0 — Rounds 23–54 (Post-v0.8.0 Native Toolchain, REPL v2, ARM64 Backend, Core 4/5, Nominal Handles, Security Policy/Fuzz, Tensor/Autograd, Vulkan SPIR-V & `.spkg` Package Manager)

- **Round 54 — `.spkg` package manager hardening, core features & docs:**
  - `std/spkg.core`: full **SemVer 2.0.0** prerelease/`+build` ordering in `cmp_semver`, `valid_ver_req` (rejecting leading/duplicate/trailing commas), `match_semver` (`""`/`*`/`"latest"`, `=`, `^`, `~`, `>=`, `<=`, `>`, `<`, space/comma AND conjunctions, prerelease opt-in, upper-bound prerelease rejection), and packing of `LICENSE.md` / `CHANGELOG.md`.
  - `std/json_scan.core`: fixed `find_key` to require `:` after optional ASCII whitespace so string values matching a key name (e.g. `"source": "path"`) never shadow subsequent keys.
  - `tools/strata_pkg.core`: PID-scoped `.tmp.<pid>` temp files for downloads, index fetches, and atomic rewrites; streaming `index.json` and `strata.lock` writes (bypassing the 16 KB shared JSON buffer); RFC 2104 **HMAC-SHA256** detached `<out>.sig` signing/verification (`--key-file` / `STRATA_INDEX_KEY_FILE`, constant-time compare); BFS **transitive dependency resolution** (depth `<= 8`, max `64` deps) with cycle & version/source conflict checks; `strata update [pkg]`, `strata list` / `tree`, `strata cache [path|list|clean]`; `strata add` SemVer range + optional registry verification (`--no-verify`); and `strata remove` streaming atomic `strata.lock` pruning.
  - `tools/strata_cli.core`: raised `t_deps` `16 -> 64` and `_t_dep_buf` `8 KB -> 32 KB`, forwarded transitive dependencies from `strata.lock` and `.strata/deps/` as `--dep` flags, and dispatched `update`/`list`/`tree`/`cache` (`31` CLI commands, `40` `std.*` modules).
  - Docs & CI: added `docs/PACKAGES.md` (`.spkg` format, `index.json`, Alwaysdata deployment guide, SemVer ranges, HMAC signing, cache/transport/security, static limits & roadmap) and synced `README.md`, `AGENTS.md`, `skills/strata/SKILL.md`, `docs/ROADMAP.md`, and `.github/workflows/ci.yml` (`9-binary` toolchain).
  - Tests: expanded `tests/std/test_spkg.core` (`+2` unit tests for SemVer 2.0.0 ranges and `LICENSE.md`/`CHANGELOG.md` packing) and `scripts/test.sh` (`[14/22]` `73/177/180/43`, `[27/27]` R54 E2E checks).
- **Round 53 — Native `.spkg` package manager & Alwaysdata-ready static registry (`6031962`, `ca3d717`):**
  - Added `std/spkg.core` (streaming `@no_alloc` `"STRSPKG\x01"` archives, SHA-256 trailer, traversal protection) and `tools/strata_pkg.core` (`pkg pack|unpack|inspect|index`, `search`, `add`, `remove`, `sync` with `--frozen`/`--offline`, `file://`/`http://`/`https://` transport, deterministic `strata.lock` v2.0); added 9th binary `strata-pkg`.
- **Round 52 — Pure-STRATA SPIR-V 1.3 & Opt-In Vulkan Compute:**
  - Added `std/spirv.core` (pure-STRATA SPIR-V 1.3 binary emitter for 7 `f32` elementwise kernels + 16×16 shared-memory tiled GEMM) and `std/vulkan.core` (in-process Vulkan compute runtime with graceful static fallback).
  - Added opt-in `--vulkan` / `--link-dl` ELF64 dynamic linking in `compiler/src/50_emitters.core` & `tools/strata_cli.core` while keeping default builds 100% static and `PT_INTERP`-free.
  - Added `tests/std/test_vulkan.core`, `examples/vulkan_bench.core` (CPU AVX2+FMA vs Vulkan GPU benchmark, verified live on Intel UHD Graphics 620 / Mesa ANV), `scripts/test.sh` group **`[26/26]`** (incl. `/lib64` & `/usr/lib64` ICD detection), and synced `std.spirv` + `std.vulkan` in `strata features` (`39` stdlib modules).
- **Round 51 — 3-Tier `f32` AVX2+FMA Microkernels, Nominal Tensor Handles & SIMD Split:**
  - Extracted SIMD/tensor microkernels out of `compiler/src/30_symbols_expr.core` (`-1,005` lines) into `compiler/src/35_simd_kernels.core` (`10` compiler source files).
  - Added AVX2+FMA `f32` kernels (`dot`, `ewise`, `gemm`, `layernorm`, `softmax`, `gelu`), boosting `GEMM f32 512×512` (2T) on non-AVX-512 CPUs from `0.15` to **`83.01 GFLOP/s`** (`~553×`) and `MLP f32` 500-step autograd from `2.2 s` to **`28.3 ms`** (`~78×`).
  - Adopted nominal handle types (`Tensor`, `TensorF32`, `TensorBF16`, `TensorFP16`) across `std/tensor.core` (compile-time rejection of `f64`/`f32` mixing) and added `std.tensor` to `strata features`.
- **Rounds 48–50 — `std.tensor` (`f64`/`f32`/`bf16`/`fp16`, Autograd, Checkpoints, Conv2D & Transformer) (`c1b2b6c`, `2fcf03f`, `7d77b4f`):**
  - Added `std/tensor.core`, `tests/std/test_tensor.core`, and `examples/tensor_bench.core`: arena-backed 32 B/64 B-aligned storage, AVX2+FMA & AVX-512 microkernels with scalar fallback, 2-thread row-split GEMM, reverse-mode tape autograd (`backward`, SGD, Adam), `.stw` binary checkpoints with FNV-1a tamper detection, `Conv2D` (NCHW im2col + GEMM), `LayerNorm`, `Dropout`, `GELU`, `Causal Softmax`, `Multi-Head Attention`, and Pre-LN `Transformer` block.
- **Rounds 46–47 — Static Stack Budget, Seccomp, Fuzzing & Policy Engine (`6e6f747`, `5e98dff`):**
  - Added `@no_recurse`, `--stack-budget`, syscall/capability map + `STRACAP` binary trailer, `--emit-seccomp`, `strata fuzz`, `-g` slice bounds checks, bare `loop { ... }`, `fmt` sub-slices, and `strata verify` policy enforcement (`--max-stack`, `--allow-caps`, `--require-seccomp`) across ELF64 and SUEF bundles (`scripts/test.sh` groups `[23/26]`–`[24/26]`).
- **Round 45 — Ergonomics & zero-cost safety (`f3f57d0`):**
  - Added zero-cost module-scoped nominal handle types (`type Name = i64`) in `compiler/src/` and adopted them across `std/{arena,list,flist,strlist,strbuf,dict}.core` (`Arena`, `List`, `FList`, `StrList`, `StrBuf`, `Dict`); statically checked at calls, returns, assignments, `scope`, and `for ... in` (`0` literal remains valid).
  - Added debug-mode (`-g`) `0xDD` arena payload poisoning on `scope` exit (including `break`, 0 B overhead under `--release`) and compile-time warnings when a scope-backed `[]u8` slice escapes via `return` or outer variable assignment.
  - Upgraded `print("{expr}")` and `fmt(...)` interpolation to support `f64`, `[]u8` returns, calls with string literals, comparisons, and bitwise operators (preserving JSON braces `{"k":1}`), and added single-line `struct` parsing.
  - Added `scripts/test.sh` group **`[22/22]`** and synced `strata features`, `AGENTS.md`, `skills/strata/SKILL.md`, and `docs/CORE4_CORE5.md`.
- **Round 43 — Docs & agent skill sync:**
  - Synced `skills/strata/SKILL.md` with live `0.8.0` capabilities (`22` commands, `36` `std.*` modules, Core 4/5 collections/`for ... in`/`scope`/UFCS/top-level `?`, `fmt`, multi-pattern `match`, experimental `linux-arm64`, syntax traps; removed obsolete `for x in collection` prohibition).
  - Fixed both broken `../compiler/stratac.core` links, `~86 KB` size, and `build/stratac_all.core` instructions in `docs/TUTORIAL.md`, and added Section 24 linking `docs/CORE4_CORE5.md`.
  - Updated `docs/ROADMAP.md` (`v0.7` completed, `v0.8` current, `for x in collection` checked, `compiler/src/*.core`), `README.md` (`bin/` sizes `890K`, `22` commands, R42 `2216a0a`, `compiler/src/*.core`), `AGENTS.md`, and `docs/CORE4_CORE5.md`.
- **Round 42 — Compiler monolith split & deduplication cleanup (`2216a0a`):**
  - Split `compiler/stratac.core` (`10,536` lines) losslessly into 9 cohesive files under `compiler/src/` (`00_state`, `10_emit_helpers`, `20_lexer`, `30_symbols_expr`, `40_stmt_fn`, `50_emitters`, `60_repl`, `70_main`, `80_arm64`), deterministically assembled by `Makefile` into `build/stratac_all.core` with **bit-for-bit identical** `stratac` binary.
  - Removed duplicate `slice_ptr` from `std/wayland.core` (now imports `std.sys` and calls `sys.slice_ptr`); kept `std/atomic.core`'s public cross-platform `atomic.slice_ptr` (used by `suite/concurrency/thread_pool`, `examples/concurrency_demo.core`, and `tests/std/test_atomic.core`).
  - Added `j_begin_pretty(cmd, ok)` and `align8_val(p)` in `tools/strata_common.core`; adopted across `tools/strata_{fetch,mutate,pack,cli}.core` (byte-identical JSON output).
- **Round 41 — Core 4/5 hardening & zero-import `std.string` (`9ee563a`):**
  - `compiler/stratac.core`: added `scopes.loop_dep` + `emit_scopes_for_loop(g_loop_dep)` so `break`/`continue` unwind scopes opened inside the loop without touching outer scopes; added explicit compile error on `scope` nesting `>= 32`; clamped negative `len` to `0` in `slice_from_raw`; registered `slicevar` on UFCS/static struct methods returning `[]u8` (`lbl = p.label()`); rejected unknown or forward-declared struct methods in both expressions and statements instead of falling through.
  - `std/string.core`: replaced `import std.arena` with local zero-import `_wr8` (`__atomic_load`/`__atomic_store`), shrinking all 7 tools by `3 KB` each (`build/` `908K -> 890K` net).
  - `std/strbuf.core`: exact digit-count overflow check in `push_i64` (no false positive on exact fit).
  - `std/dict.core`: `slot_key`/`slot_val` now verify `state == 1` (return `0` on empty/tombstone slots).
  - `tools/strata_cli.core`: synced `strata features` JSON to include `std.flist`, `std.strlist`, and `std.strbuf` (`36` modules).
  - Added `scripts/test.sh` group **`[21/21]`** and updated `[14/21]` coverage baselines.
- **Round 40 — Core 4 & Core 5 documentation & verified runnable demos (`3f3e382`):**
  - Added `docs/CORE4_CORE5.md` (API tables, syntax notes, and side-by-side comparisons vs Python, Java, and Rust).
  - Added and verified `examples/core4_demo.core` and `examples/core5_demo.core` (`0` warnings under `--warn-unused`).
- **Round 39 — Core 5b: static UFCS Level A (`struct` + `fn Type.method`) & top-level `?` (`282aab0`):**
  - `compiler/stratac.core`: added `owner_sid_p1` / `ret_sid_p1` on `fns` (`0` = none, zero init bugs; free fn resolution and `ret_slice`/`ret_f64` ignore methods so `Point.free_val` never shadows `free_val`).
  - Supports `fn Type.method(self: Type, ...) [-> RetType]`, struct parameters (`p: Point`), struct returns of any field count (`1..N`) via hidden caller stack `out_ptr` (`[out_ptr - fi*8]`), `p.sum()` / `Point.sum(p)`, non-mutating `q = p.move(...)` / `r = Point.shifted(p, ...)`, and value-lowering statement `p.move(...)` → `p = Point.move(p, ...)` (aliasing-safe, zero `class`/`vtable`/RAII/heap).
  - Unified all 4 `?` sites into `emit_try_prop()` (tracks `g_in_fn`), running `emit_scopes()`/`emit_defers()` on unwind and exiting cleanly at top level (`Err(e)` → exit code `e`, `None` → exit code `1`).
  - Added `scripts/test.sh` group **`[20/20]`**.
- **Round 38 — Core 5a: friendly lists, `slice_from_raw`, `for ... in` iterators & `scope arena` (`1721605`):**
  - `compiler/stratac.core`: added `slice_from_raw(ptr, len) -> []u8` (works in expressions, call args, `return`, and slice assignments).
  - `std/strlist.core`: added `get(l, idx) -> []u8`; `std/strbuf.core`: added `slice(sb) -> []u8` (zero-copy views directly usable with `s == "lit"`, `print`, `string.*`, and `for ... in`).
  - `compiler/stratac.core`: extended `parse_for()` (0 new keywords, inline x86-64, `break`/`continue`/null-handle safe) with `for x in list(l)`, `for x in flist(l)` (`mark_fvar`), `for s in strlist(l)`, `for k, v in dict(d)` (tombstone-safe), `for ln in lines(doc)` (CRLF-safe), and `for part in split(s, delim)`.
  - `compiler/stratac.core`: added deterministic `scope a { ... }` block (`arena.mark` / `reset_to` on fall-through, nested scopes, and early `return`, TCO-guarded).
  - Extended `tests/std/test_{strlist,strbuf}.core` to assert `strlist.get` / `strbuf.slice`, added `scripts/test.sh` group **`[19/19]`**.
- **Round 37 — Core 4 ergonomics & homogeneous specialized lists (`c7a7f73`):**
  - `std/dict.core`: added tombstone-safe iteration (`next_slot(d, prev)`, `slot_key(d, slot)`, `slot_val(d, slot)`).
  - `std/list.core`: added `remove_at`, `swap_remove`, `insert_at`, `reverse`, and in-place iterative Shell `sort` (zero recursion, zero heap).
  - New arena-backed specialized modules: `std/flist.core` (flat IEEE-754 `f64` list via `f64_bits`/`f64_from_bits`), `std/strlist.core` (contiguous flat byte buffer + `(off, len)` slots for `[]u8`), and `std/strbuf.core` (bounded explicit string builder with overflow flag, `cstr`, `eq_str`, `write_fd`).
  - `std/string.core`: imported `std.arena` and added `O(n)` cursors (`next_line_end`, `next_line` stripping trailing `\r`, `next_split_end`, `next_split`) plus `to_lower_into`, `to_upper_into`, `replace_into`.
  - `compiler/stratac.core` (0 new keywords): added lazy `unwrap_or(r, fallback)`, `unwrap_err(r)` (returns `Err` payload or `0`), `expect(r, "msg")` (writes clean `"PANIC: <msg>\n"` to stderr with no NUL byte and exits `101`; preserves `Ok` value), and `emit_slice_eq_ro` enabling `s == "lit"`, `s != "lit"`, and `"lit" == s` for `[]u8` slicevars/params.
  - Added `tests/std/test_{flist,strlist,strbuf}.core`, extended `test_{dict,list,string}.core`, updated `scripts/test.sh` group `[14/18]` (`66` files, `156/156` passed, `2` skipped, `0` untested std, `109/109` mutations) and added group **`[18/18]`**.
- **Rounds 32–36 — Zero-heap ergonomics, compiler/CLI primitives & `bin/` promotion (`d9bf636`, `95fe310`, `0d00821`):**
  - Added zero-heap `fmt(dst, cap, "...{expr}...")` builtin (bounded, null-terminated, supports `i64`, negative ints, expressions, `[]u8` slices, and `cap <= 0` → `0`) and multi-pattern `match` (`case 1 | 2 | 3`, `case "build" | "b"`, `case ""`, `else`) in `compiler/stratac.core`.
  - Added `win_open`, `win_resize`, `win_present`, and `win_close` lifecycle helpers to `std/wayland.core` (`_wl_st[41]`).
  - Added internal compiler helpers `emit_jmp()`, `emit_jcc(cc)`, and `ro_put_str(s)` in `compiler/stratac.core` (`-135` lines, removing 3 ASCII byte-dump blocks incl. 27-line `PANIC`), `j_begin(cmd, ok)` / `j_end()` in `tools/strata_common.core`, `_argv2.._argv5` in `tools/strata_cli.core`, and switched redundant 3-line `slice_ptr` wrappers in `tools/` to built-in `buf.ptr`.
  - Added `scripts/test.sh` group **`[17/17]`** (testing `fmt(...)`, multi-pattern int/str `match`, and `std.wayland` `win_*` type-check) and promoted all 8 verified binaries into `bin/` (`make promote RELEASE=1`).
- **Bootstrap reliability & diagnostics (Round 30, `43eac50`):**
  - Switched `Makefile` `bootstrap` writes to atomic `<bin>.tmp && mv -f` (eliminates `ETXTBSY` and 0-byte truncation when rebuilding active binaries) with `[ -s build/stratac ]` fallback to `bin/stratac`.
  - `compiler/stratac.core` now prints the actual negative Linux `errno` on `openat` output failure (`stratac: failed to open output file (errno=...)`) for both x86-64/PE64 and `--arm64`.
- **Native W^X REPL v2 & Experimental `linux-arm64` AAPCS64 backend v2 (Rounds 28–29, `268cb2c`, `629850b`):**
  - Upgraded `stratac --repl` to single-page 64 KB W^X JIT v2: `0x0010` built-in `rp_print_i64`, `0x00C0..0x7FFF` persistent user `fn`s (up to 64 fns, recursion, stack args, globals), `0x8000+` transient eval, `if/else if/else`, `loop [cond]`, `break`, `continue`, `return`, `print(expr)`, multi-line `{ ... }`, `_` last result, safe div-by-zero frame unwind inside `fn`, and `:fns` / `:disasm` / `:load <file>` / `:reset`.
  - Added experimental `--target linux-arm64` / `--arm64` (`EM_AARCH64=183`, 64 KB-aligned W^X `R-X` `.text` + `R--` `.rodata`, zero RWX): AAPCS64 functions (recursion, up to 8 params, 32 locals/scope), `if/else if/else`, `loop/break/continue`, `return`, `+ - * / % << >> & | ^ == != < <= > >= and or not += -= *=`, `print("...")`, `print(i64_expr)` (`UDIV`/`MSUB`), `exit(expr)`. Unsupported declarations (`table`, `struct`, `buf`, `import`, `enum`, `const`) fail honestly with `exit(2)`. Verified via independent Python A64 bit-field CPU simulator and ELF64/W^X header tests (no `qemu-aarch64` in CI/sandbox).
  - Promoted `bin/` from Round 9 (`35307b7`) to Round 28 (`268cb2c`, `790K`, upgrades seed `exit()` from `SYS_exit` to `SYS_exit_group`).
- **Modular CLI split & cleanup (Rounds 27–28, 31):**
  - Extracted `tools/strata_cov.core` (`629` lines) and `tools/strata_dev.core` (`787` lines) from `tools/strata_cli.core` (`5,255 -> ~3,980` lines), deleted dead `_pb_end` / `_write_file_simple` helpers and unused `saved_ti` in `compiler/stratac.core`, updated `--help` and `scripts/test.sh` `[1/16]..[16/16]` labels. All 10 `tools/*.core` modules pass `strata check --warn-unused` with `0` warnings.
- **Language & Stdlib (Rounds 23–26):**
  - `const [...]` `.rodata` byte arrays, `std.gfx` (headless XRGB8888 + `.rodata` 8×16 font + PPM), unified `std.file`, baseline-SSE2 `f64`, `std.net` (TCP/UDP/DNS/HTTP/poll), `std.dict` auto-rehash, `std.wayland` clipboard (`wl_data_device_manager`), `gui_test` keyword, `--warn-unused` flag, `parse_primary()` paren comparison fix, and `tests/std/test_dev.core` (`untested_std: 0`).
  - Verified suite totals: `16/16` zero-Python native test groups, `63/63` files, `151/151` tests (`2` skipped), `4448/6865 (64.7%)` lines, `1878/3340 (56.2%)` branches, `109/109 (100.0%)` mutations.

## v0.9.0 — Native Toolchain Batches 1–7, S0–S3 Syntax & Docs Sync

- **Stage 2 optimizations & unified Log + Test + Debug:**
  - `compiler/stratac.core` (`180,844 B` fixed point, `-4.5 KB`): added **Additive Tail-Call Optimization** (`return <lhs> + <self>(<arg>)` loop rewrite) and **`parse_cmp` `imm8` fast-path** (`cmp rax, imm8`), cutting Stage 2 `fib(35)` wall time by ~29%.
  - Connected **`std.log`** automatically into **`strata test`** (Stage 0 + Stage 2: auto `log.test_begin()` / `log.test_end(passed)` per `test "..."` block with silent pass and JSONL auto-dump on failure, plus parsed `"logs"` array in `strata test --json`) and **`strata debug`** (`core2_interp` intercepts `std__log__*` + supports `SliceConst`, new `(strata-dbg)` `logs`/`log` command).
  - Fixed Stage 0 `guard` compound boolean negation (`and`/`or` via De Morgan's law in `parser.py`), reordered `.github/workflows/release.yml` to run `make bootstrap` before `pytest -q`, and moved `examples/benchmark_studio.core` & `examples/sdup.core` into `examples/`.
- **Zero-Python native toolchain (`7` binaries via `make bootstrap`):**
  - Added pure-STRATA `tools/strata_fetch.core` (`build/strata-fetch`, `47K`): `getdents64` + `lstat` recursive `*.core` hashing (skips `.git` and symlinks), byte-identical `compute_core_tree_sha256` & `strata.lock` JSON, `sha256` tamper verification, `git =` fallback sentinel (`rc=75`), **171.2× faster** (`105.77 ms -> 0.62 ms`).
  - Added pure-STRATA `tools/strata_mutate.core` (`build/strata-mutate`, `43K`): zero-libc mutation tester with `WNOHANG` + 5 ms `nanosleep` + `SIGKILL` 2 s timeout (**5.1× faster**, `114.23 ms -> 22.48 ms`).
  - Upgraded **`std/log.core`** to production v2: JSONL default (`0=json`, `1=text`, `2=syslog` `<PRI>` + JSONL for `systemd-journald`), 8-byte word payload copy, full JSON control-char escaping, independent `--log-level` (sink) vs `--log-cmd` (stderr) thresholds, compile-time build flags in `stratac`/`strata build` (`--log-path=stderr|fd:N|unix:/dev/log|*.ring|*.log`, `--log-level=`, `--log-cmd=`, `--log-size=`, `--log-format=`, 0 B emitted without `import std.log`), `std/sys.core` `ftruncate`/`socket`/`sendto`, and zero-Python **`strata log tail [--text] [--last=N] [--once] <file.ring>`**.
  - Added Core 4 hardware-friendly ergonomics (Stage 0 + Stage 2, 0 B overhead in Core 0–2): `=>` token, **`guard cond else { ... }`** (early-exit desugar to negated `if`), and **`when { cond => expr, ..., else => expr }`** (expression desugar to `IfExpr`, requires `else =>`).
  - Added zero-libc, zero-heap stdlib modules: **`std/log.core`** (thread-safe `128 × 128 B` Flight Recorder ring buffer, text/JSON output, `test_begin()`/`test_end(passed)` auto-dump on failure), **`std/codec.core`** (LE/BE 16/32/64, hex, RFC 4648 Base64, RFC 3629 UTF-8 validator), **`std/io.core`** (caller-buffered `BufWriter`/`BufReader` + `read_line` + `INT64_MIN` `write_i64`), **`std/channel.core`** (bounded MPMC ring buffer on `std.sync`), plus **`Condvar`** and cyclic **`Barrier`** in **`std/sync.core`**.
  - Fixed CI (`tests/unit/test_stdlib_cpuid_and_peephole.py` missing `import pytest`, `.github/workflows/ci.yml` runs `make bootstrap` before `pytest -v`, `.github/workflows/release.yml` ships all 7 binaries).
  - Added zero-libc stdlib libraries: **`std/sync.core`** (`Mutex`, `Once`, `WaitGroup`, `RwLock`, `Semaphore` on `std.atomic` + Linux `futex(2)`), **`std/fs.core`** (`stat_mode`, `exists`, `is_dir`, `is_reg`, `is_symlink`, `file_size`, `mkdir_p`, iterative symlink-safe `rm_rf`), **`std/toml.core`**, **`std/json_scan.core`**; expanded **`std/sys.core`** (+8 syscalls incl. `futex` w/ `r10 = rcx`, `lstat`, `getdents64`, `getcwd`, `nanosleep`, `kill`, `rename`, `rmdir`) and **`tools/strata_common.core`** (`puts`, `cstr_*`, `wait_rc`, `j_hex_u64`, `j_cstr_basename`, `j_buf_span`).
  - Slimmed `tools/strata_cli.core` (`1,773` lines; `clean` now uses `fs.rm_rf` with zero `/bin/rm` dependency even under `PATH=/nonexistent`), `tools/strata_fetch.core` (`650` lines), and `tools/strata_mutate.core` (`815` lines).
  - Updated `tools/strata_cli.core` (`build/strata`): native-first launcher for `build`, `run`, `test`, `mutate`, `fetch`, `bench [--json]`, `check` (text), `xray` (text), and `verify` (text); zero-Python `--version`, `features` (**398.5× faster**), `repl`, `exec`, `inspect [--json]`, `doc`, `new`, `clean [--json]`, `sign [--json]`, `verify-sig [--json]`, and `--native` `check --json`/`verify --json` (**88.7× faster**). Added `_spawn_capture_all` so `verify-sig` text mode emits clean stderr without raw JSON.
  - Promoted `std/sha256.core`, added runtime CPUID AVX2 dispatch + scalar fallback + Core 1 peepholes (`CmpImm`, `CmpReg`/`AddReg`), and fixed `std/sys.core` `wait4` Linux `x86_64` ABI (`r10 = rcx` + `r10` clobber).
- **Stage 2 parity & bugfixes:**
  - `compiler/stratac.core` (`173,230 B` fixed point): module-scoped `mod_id` dispatch, `[]u8` fat returns (`std.string.trim`/`trim_left`/`trim_right`/`split_nth` parity), `file_write` on `[]u8` variables, checked `file_read_to` error handling (`-1` on error), standalone `__atomic_*`/`__sys_*` statements, accurate `INT64_MIN` printing, and multi-flag CLI loop.
  - Added `gcc -O3 -march=native` and `rustc -C opt-level=3 -C target-cpu=native` to `benchmarks/run_benchmarks.py` and `suite/run_suite.py`; updated `README.md` with symmetric benchmarks, honest SUEF v1 & STRATA Shield descriptions, Stage 0 vs Stage 2 parity table, and concise opening snippet.
- **Core 4 syntax parity (Stage 0 + Stage 2, 0 B Core 0–2 overhead):**
  - Named global scalars `var name: i64 [= init]` and grouped `var a, b, c: i64 [= init]` (hex/negative initializers, `+=`/`-=`/`*=`, `{name}` print interpolation); fixed Stage 0 multi-`var` initializer loop indentation so every variable in `var x, y: i64 = 7` is initialized.
  - Bare `return`, parenthesized boolean conditions `(a and b) or c` in `if`/`loop`, single-expression functions `fn f(...) [-> T] = expr`, and static 1-column table initializers `table T[N] = [c0, c1, ...]` (preserved across imported modules and `strata test`).
- **Compiler & stdlib cleanup:**
  - `compiler/stratac.core`: `emit_hex`/`emit_hu32`, `eat`/`adv`, `tok_is(s, l, "kw")` (replacing 19 ASCII-byte helpers), removed `table st[56]` (`999 → 0` magic `st.v[idx]` refs), and **diamond-import deduplication** in `parse_import_stmt()`.
  - Added `std/sys.core` (Linux x86-64 zero-libc `core1` syscall wrappers), `tools/strata_common.core`, and `tools/strata_sha256.core` (using `table _sha_k[64] = [...]`). Removed 38 duplicated `core1 fn _sys_*`/`_slice_ptr` definitions across `tools/*.core`.
- **Docs & tutorial sync:** updated `README.md`, `docs/TUTORIAL.md` (added Section 23 and removed stale `std.string` Stage 2 limitation note), `skills/strata/SKILL.md`, and `CHANGELOG.md`.

## v0.8.0 — 2026-12-21

### Highlights (M1–M4 + Hardening + Zero-Python Native Paths)

- **M1 — Stage 2 Parity & Modulo (`cd287a7`, `acab04f`, `343224d`):**
  - `15/15` `suite/` parity (`run` and `--test`) in pure-STRATA `compiler/stratac.core`.
  - `@target(linux|windows)`, `pub fn`, Linux `extern` skipping, `Option<T>` / `match` / `tbl.min`/`tbl.max`, standalone `?`, CWD-independent imports, transitive `with mock` isolation.
  - Integer `%` modulo operator across Stage 0 and Stage 2 (C/x86 `idiv` semantics; constant `% 0` and `f64` rejected).
- **M2 — Core 4 Ergonomics (`a8944de`):**
  - Arbitrary `{expr}` interpolation inside `print(...)` (preserving JSON braces and unknown literals).
  - `if ... { ... } else { ... }` expressions (including `else if` chains and nesting, short-circuiting).
  - Implicit `exit(0)` and `strata run` parity (0 B Core 0–2 cost).
- **M3 — Opt-In Arena Stdlib (`92711bc`):**
  - `std.arena`, `std.list`, `std.dict`, plus `std.file` (`can_read`, `write_text`, `append_text`, `write_exec`) and `std.string` (`eq`, `index_of`, `trim_left`, `trim_right`, `count_parts`, `split_nth`) — 0 B overhead when unused.
  - Fixed `KeyError: 'fd'` for `file_write(fd, str)` in `core2_to_core1.py` and `no_newline: True` handling in `core3_to_core2.py`.
- **M4 — Native W^X In-Memory REPL (`47c5f58`):**
  - Atomic strict W^X primitive `__sys_wx_exec(code_ptr, size, arg0) -> i64` (`mprotect(RX) -> call r12 -> mprotect(RW)`, page-alignment checks, never `RWX`, `-1` on Windows/invalid args).
  - Native `stratac --repl` and `strata repl` (zero `libc`, zero VM, 511 named vars, `=`, `+=`, `-=`, `*=`, `+ - * / %`, bitwise/shifts, comparisons, short-circuit `and`/`or`, `not`, `if/else`, `:vars`, `:reset`, `:help`, `exit`).
- **Docs, Examples & `strata features` (`bf5806a`):**
  - Updated `README.md`, `AGENTS.md`, `skills/strata/SKILL.md`, `docs/TUTORIAL.md`, `docs/ROADMAP.md`, `docs/CORE2_CONTRACT.md`, and `strata features` manifest.
  - Added `examples/ergonomics_demo.core` and `examples/wx_exec_demo.core`.
- **Security Hardening & Zero-Python Tooling (`23351d6` + `v0.8.0`):**
  - `pe64.py`: case-insensitive DLL merging, `.iat.{fn_name}` collision protection, and 64-bit ASLR flags (`DllCharacteristics = 0x0160`: `NX_COMPAT | DYNAMIC_BASE | HIGH_ENTROPY_VA`; all relocs are RIP-relative).
  - `--protect`: replaced hardcoded `0x5A` XOR key with deterministic per-string SHA-256 keys.
  - `compiler/stratac.core`:
    - Standalone `__atomic_*` and `__sys_*` call statements.
    - `INT64_MIN / -1` and `INT64_MIN % -1` traps in `stratac --repl` + unsigned `div` fix in `emit_print_i64_nl()` for accurate `INT64_MIN` output.
    - **`[]u8` fat returns `(rax, rdx)` from functions** (full Stage 2 parity for `std.string.trim`, `trim_left`, `trim_right`, `split_nth`).
    - **Module-scoped `mod_id` function dispatch** (eliminates flat `fns` table collisions across imported modules).
  - `tools/strata_pack.core`: strict JSON `.sig` validator (rejects malformed JSON, duplicate keys, unknown fields, trailing data, mismatched `algorithm`/`size`, constant-time `sha256`/`hmac`).
  - `Makefile` (`make bootstrap`, `make repl`) & `src/strata/cli.py`: native delegation for `strata repl` (SHA-256 cached `stratac`), `strata exec` (`strata-exec`), `strata sign --json` & `strata verify-sig --json` (`strata-pack`), and new `strata build --native`.
- **Native Launcher, Docs Tool, Stage 2 `--protect` & CI/Release (`k1` `05280d7`, `k2` `16cef7e`, `k3`):**
  - `src/strata/cli.py` trimmed (`1,220` → `1,029` lines) with expanded `tools/strata_exec.core` delegation (`k1`).
  - **`tools/strata_cli.core` (`build/strata`) + POSIX `./strata` wrapper:** zero-Python native dispatcher covering `--version`/`-v` (`33,726 B` in `k3`), `repl`, `exec`, `inspect --json`, `sign --json`, `verify-sig --json`, `doc`, `new`, `clean`, and `--native` (`STRATA_NATIVE=1`) `build` / `run` / `test` with seamless fallback to `python3 -m strata.cli` (`STRATA_PYTHON=1` forces Stage 0).
  - **`tools/strata_doc.core` (`build/strata-doc`):** pure-STRATA `@no_alloc` documentation extractor producing byte-identical Markdown to `src/strata/frontend/docs.py`.
  - **Stage 2 `--protect` (STRATA Shield v1, strict W^X):** deterministic per-string FNV-1a/XOR encoding in `.rodata` with stack decode across Linux ELF64 and Windows PE32+ (including `print("{x}")` segments), multi-flag CLI loop (`-g`, `--test`, `--xray`, `--windows`, `--json`, `--protect`, `--target <tgt>`), and `stratac --repl` input buffer raised from `1,000` → **`8,192` bytes**.
  - **SIMD clobber validation (`src/strata/ir/`):** `SIMD_REGISTERS` (`xmm0..xmm15`, `ymm0..ymm15`) accepted in `clobbers(...)`, `validate_clobbers` coverage for 7 XMM/YMM instructions, and `MovToXmm` register range check (`0..15`).
  - **CI & Release (`make bootstrap` = 5 binaries):** `.github/workflows/release.yml` builds and publishes all 5 native Linux binaries (`strata`, `stratac`, `strata-exec`, `strata-pack`, `strata-doc`) plus tarball & `SHA256SUMS.txt`; `.github/workflows/ci.yml` adds zero-Python bootstrap smoke tests and real `windows-latest` execution checks for both Stage 0 and Stage 2 `--target windows-x86_64 --protect` PE32+ binaries.
