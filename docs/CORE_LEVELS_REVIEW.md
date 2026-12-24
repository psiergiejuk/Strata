# Pełny audyt i przegląd bezpieczeństwa `exp/core-levels` (`STRATA Core 0..7`)

> **Uwaga aktualizacyjna (`main` = `fbdc4cb`):** Ten raport dokumentuje stan audytu na commit **`c9d3951`** (`16` przykładów, `224` asercje). W kolejnych commitach rozszerzono pakiet przykładów dla `Core 5..7` (`25` przykładów), dodano warstwę `Core 6` do `onion_app`, rozbito `tools/strata_core_level.core`, podpięto `make test-core-levels` do CI, zintegrowano CLI/LSP (`core-level`, diagnostyki `E600x`/`E6010`/`E6900`), dodano `std.arena.alloc_local`, naprawiono `parse_core1_fn` (`+=`), wyeliminowano `E6010` w `61/61 std/*.core`, dodano ABA-safe tagged freelist (`arc_alloc`/`arc_release`) i `sso_hash_full`, włączono `strata-core-level` do G2 (`12` binariów) i zmergowano całość na `main` (`fbdc4cb`, zielone CI).
**Gałąź:** `exp/core-levels` (bazowy commit przed naprawami: `51c8e90`, forked from `e820b82`)
**Zakres:** `tools/strata_core_level.core`, `tools/strata_core_level_rules.core`, `exp/core67/{core6_oop,core7_mem,core7_extras,opt_w4_cow}.core`, `tests/{core_levels_mutate.core,test_core_levels.sh}`, `docs/{CORE_LEVELS,CORE6_CORE7}.md`, `README.md`, audyt `std/*.core` (`61` modułów) oraz weryfikacja faktów w `compiler/src/40_stmt_fn.core` i `std/arena.core`.

---

## 1. Podsumowanie wykonawcze

W trakcie statycznego i **live adwersarialnego przeglądu** (19+ ukierunkowanych PoC + testy runtime `exp/core67/` + audyt wszystkich 61 modułów `std/*.core`) wykryto **szereg realnych błędów krytycznych (P0), wysokich (P1) oraz średnich/długu technicznego (P2)**:

- **Wszystkie znalezione błędy P0 i P1 w `tools/strata_core_level.core` oraz `exp/core67/*.core` zostały naprawione**, przebudowane i potwierdzone testami regresyjnymi.
- **Poprawiono rozbieżność `58` → `61` modułów `std.*` w `README.md`** (zgodnie z `check_golden.sh` G3).
- **Wykryto i udokumentowano rzeczywisty dług architektoniczny `origin/main` w `std/*.core`** (3 moduły wewnętrznie naruszające zasadę cebuli przy `--check-imports` oraz `examples/core4_demo.core`). Nie modyfikowano `std/` ani `compiler/src/`, aby zachować pełną izolację gałęzi `exp/core-levels`.
- **Po naprawach:**
  - `./scripts/check_golden.sh`: **`8/8 PASS`**
  - `./tests/test_core_levels.sh`: **`224 passed, 0 failed`** (`20/20` meta-mutantów zabitych, `96/100` mutantów w `strata-mutate`, `16/16` przykładów, `onion_app`, `64/64` macierz `8×8`, regresje `A1..A18`, `4.8 s`)
  - Rozmiar `build/strata-core-level`: **`87 KB`** (statyczny ELF64 zero-`libc`, ścisłe W^X), `tools/strata_core_level.core`: `<= 1500` linii (G5 OK).

---

## 2. Wykryte i naprawione błędy — `tools/strata_core_level.core`

| ID | Priorytet | Problem (przed naprawą) | Zweryfikowany PoC | Naprawa | Status |
| :---: | :---: | --- | --- | --- | :---: |
| **P0-1** | Krytyczny | **1-poziomowe skanowanie importów (`_scan_dep_file`)** — brak analizy przechodniej cebuli `C4 -> C2 -> C6` | `A1`: `top4.core (@core 4) -> mid.core -> c6.core (@core 6)` dawało `OK (exit 0)` | Zastąpiono `_scan_dep_file` **kolejką BFS `_scan_dep_bfs`** (`q_tbl[64]`, `vis_tbl[128]`) z wykrywaniem cykli i izolowanym **`_dep_line_buf[4096]`** (złapano też subtelne nadpisywanie `_line_buf` callera po powrocie z BFS!) | **Naprawione** (`[E6010]`, `effective=Core 0`) |
| **P0-2** | Krytyczny | **Ciche przepełnienie tabeli `feats[256]`** — `_add_feat` podbijało `g_eff_core`, ale pętla naruszeń iterowała tylko `0..g_feat_cnt` | `A2`: 265 funkcji `Core 2` + `weak leak = 0` pod `@core(2)` zwracało **`OK` z `effective=Core 7 cap=Core 2` (`exit 0`)!** | Dodano `table layer_seen[8]` (pierwsza linia per warstwa `0..7` + `has_viol`). Po przekroczeniu 256 cech nieprzykryta warstwa `> cap` zawsze emituje `[E600X]` | **Naprawione** (`[E6007]`, `exit 1`) |
| **P0-3** | Krytyczny | **Ciche obcinanie plików `> 262140 B` i zależności `> 65500 B` oraz długich linii `> 4095 B`** | `A10`: plik `355913 B` z `weak` na końcu → `OK`; `A13`: `weak` po kolumnie `4150` → `OK`; `A15`: duża zależność → `OK` | `_read_file_into` wykonuje 1-bajtowy `probe read` i zwraca `-2` przy przekroczeniu limitu → `[E6000]` (exit `1`); główne i zależne linie są skanowane **chunkami `4090 B`** z przenoszeniem stanu `in_str`/`in_chr`/`in_cmt` | **Naprawione** (`A10`, `A13`, `A15`) |
| **P0-4** | Krytyczny | **Brak sprawdzania granic buforów w `_resolve_dep_path` i `_load_toml_core`** | Inspekcja statyczna (zapis do `_imp_path[4096]` i `_path_z[4096]`) | Wspólna funkcja `_build_imp_path` i guard `dir_len + 1 + suf.len >= 4095` | **Naprawione** |
| **P0-5** | Krytyczny | **Brak obsługi `in_chr` w skanerze zależności** — literał `'"'` lub `'#'` psuł parsowanie reszty linii | `A5`: `c = '"'; class Hidden { x: i64 }` w depie omijało `[E6010]` | Wspólna funkcja `_sanitize_chunk_into(src, len, dst)` używana dla pliku głównego i BFS zależności (pełne `in_str`, `in_chr`, `\\`, `#`, `//`) | **Naprawione** (`[E6010]`) |
| **P1-1** | Wysoki | **Obejścia non-goals `E6900`:** `try{` bez spacji oraz `fn bad() { return eval("1") }` | `A3a` (`try{ x = 1 }`) i `A3b` (`fn bad() { return eval("1") }`) dawały `OK` | Dodano `_has_try_block` (`try` + opcjonalne spacje + `{`) oraz `_has_eval_call_not_def` (dopuszcza wyłącznie definicję `fn eval(` i metodę `.eval(`) | **Naprawione** (`[E6900]`, `fn eval(` nadal `OK`) |
| **P1-2** | Wysoki | **Dyrektywa `@core(N)` z dodatkowym kodem/śmieciem w tej samej linii** | `A3c` (`@core(4) class Leak`) i `A3d` (`@core(4) garbage`) dawały `OK` | `_parse_core_attr` zgłasza `[E6000]` przy dowolnym tokenie po `)` i zwraca pozycję `rest`, więc `@core(4) class Leak` zgłasza również `[E6006]` | **Naprawione** |
| **P1-3** | Wysoki | **Obejście średnikiem `;`** (`x = 1; scope a`, `x = 1; with f`) | `A4a`, `A4b` zwracały `OK` | `_process_line_segments` dzieli każdą oczyszczoną linię po `;` (w pliku głównym i w BFS zależności) | **Naprawione** (`[E6005]`, `[E6006]`) |
| **P1-4** | Wysoki | **Błędy parsowania `strata.toml` i wyciek `./strata.toml` z CWD** | `A6a`: `core = 12` → `cap=1`; `A6b`: `core = 9` ignorowane; `A6c`: `[project] 7` + `[build] 3` → `cap=7`; `A7`: skan `/tmp/alone.core` z katalogu innego projektu dziedziczył `cap=1` | Usunięto fallback do `./strata.toml`; pełna walidacja wartości (`ve - p != 1` lub spoza `0..7` → `[E6000]`); wybierane jest **minimum** z `[project]` i `[build]` | **Naprawione** (`A6a–c`, `A7`) |
| **P1-5** | Wysoki | **Obcinanie `--json` powyżej `16380 B` (`strata_common._jout`)** | `A9d`: 260 naruszeń z długą nazwą pliku zwracało **ucięty, niepoprawny JSON** (`16380 B`) | Streaming `_j_maybe_flush(fd)` co `> 14000 B` w `_emit_json` i `_emit_text` (zweryfikowano `38529 B` poprawnym `python3 -m json.tool`) | **Naprawione** |
| **P1-6** | Wysoki | **Ciche ignorowanie wszystkich poza ostatnim plików pozycyjnych** | `A8`: `strata-core-level bad.core ok.core` zwracało `OK` | Wielokrotny argument pozycyjny zwraca teraz `exit 2` | **Naprawione** |
| **P1-7** | Wysoki | **False positives na zwykłych zmiennych `list`, `dict`, `with` oraz brak `print(` w `Core 2`** | `A12`: `list = 10; dict = 20; with = 30` w `@core(2)` → `E6004/E6006`; `A16`: `examples/hello.core` → `Core 0 (raw)` | Kolekcje `Core 4` wymagają kropki (`list.`, `dict.`, `std.list`, …); `with` wymaga `_is_kw_decl`; dodano `_has_print_call` (`Core 2`) | **Naprawione** |
| **P1-8** | Średni | **Zbyt szeroki prefiks `--m` dla `--max-core`, niepodłączone reguły `is_trail_ws` i `next_brace_depth`, martwy BSS `_saved_src[262144]` i nieużywane zmienne** | `A17`: `--mfoo` dawało `invalid --max-core`; `grep` potwierdził `0` wywołań `is_trail_ws`/`next_brace_depth` | Ścisły prefiks `--max-core`; podłączono obie reguły; usunięto `_saved_src[262144]`, `_tok_buf`, `_path_eq_lit`, `g_in_fn_top`, `g_first_*`, `g_any_fail`, `g_imp_depth`, `t_off`; naruszenia wypisują realny powód cechy (`_add_viol_span`) | **Naprawione** |

---

## 3. Wykryte i naprawione błędy — `exp/core67/*.core`

| Plik | Funkcja | Problem | PoC / Dowód | Naprawa |
| --- | --- | --- | --- | --- |
| `core7_mem.core` | `pool_new` | Brak walidacji `max_slots <= 0`, `payload_bytes < 0` i przepełnienia `max_slots * stride` | Inspekcja + `test_c67_safe`: `(0, 32)`, `(4, -8)`, `(100000000, 64)` | Guardy zwracające `0` przed obliczeniem `total` |
| `core7_mem.core` | `rc_release`, `rc_retain`, `rc_reuse_or_alloc` | **Double-free korumpował freelistę** (`rc = 0 - 1 = -1` nadpisywało `next_free`!) oraz brak checków `null` | Przed naprawą: `o3_oom=0 df_ret=0 corrupt_next_free=-1` | Guardy `pool == 0`, `obj == 0`, `rc <= 0` → `-1` (bez zapisu do wolnego slotu) |
| `core7_mem.core` | `arc_release`, `arc_retain` | Atomowy `lock xadd` dla `rc`, ale **nieatomowy data race** na `free_head` (`pool + 16`) | Inspekcja `core7_mem.core:112–125` | Lock-free pętla **`atomic.cas(pool + 16, head, slot)`** + atomowy licznik `deinit` + uczciwy komentarz o ABA w wielowątkowym reuse |
| `core7_extras.core` | `cow_set` | **OOM dereference (`nobj == 0` po wcześniejszym `rc - 1`!)** oraz brak checku granic `idx < 0 or idx >= n` | `cow_set` przy pełnej puli pisało pod `0x0` | Guardy `null`, `rc <= 0`, `idx` bounds; `rc_alloc` wykonywane **przed** dekrementacją starego `rc` |
| `core7_extras.core` | `cow_new`, `cow_clone`, `cow_release` | Brak sprawdzenia `n * 8 <= stride - 16`, `null` i double-free | `test_c67_safe`: `cow_new(cp, 10)` na slocie `32 B` | Wszystkie 3 funkcje walidują argumenty, `cow_new` sprawdza pojemność slotu |
| `core7_extras.core` | `sso_hash_two_words` | Komentarz sugerował pełny 16-bajtowy hash, podczas gdy kod próbkuje **6 z 16 bajtów** (0..3 z `w0`, 0..1 z `w1`) | Inspekcja kodu | Doprecyzowano komentarz (bez zmiany ciała, by zachować identyczny checksum `W3` w benchmarku wielojęzycznym) |
| `core6_oop.core` | `shape_scale`, `shape_area`, `shape_deinit` | Brak checku `ptr == 0` / `counter_ptr == 0`; nieznany `tag` wpadał w gałąź trójkąta; mylący komentarz `+24 scale_factor` | `test_c67_safe`: `shape_area(0)`, `tag == 99`, `shape_deinit(0, cnt)` | Jawne `if tag == 2`, zwracanie `-1` dla błędnych danych/tagu, poprawiony komentarz `+24 reserved (init=1)` |
| `opt_w4_cow.core` | główna pętla | Brak checku `sl == 0` przed dereferencją `sl + 8` | Inspekcja + runtime `chk=12052268` | Dodano guard `if sl == 0` przed dekrementacją `rc` i dereferencją |

---

## 4. Audyt `std/*.core` (`61` modułów) i weryfikacja `compiler/src/`

### Rozkład warstw `std/*.core` (bez `--check-imports`)
- `Core 3`: **`13`** modułów
- `Core 4`: **`3`** moduły
- `Core 5`: **`45`** modułów
- Fałszywych trafień `Core 6` / `Core 7` / `E6900`: **`0 / 61`**

### Rzeczywiste naruszenia cebuli wewnątrz `std/*.core` (z `--check-imports -I .`)
Wykryto **3 moduły** w odziedziczonym `origin/main`, które same używają składni `Core 3/4`, a importują moduły sklasyfikowane wewnętrznie jako `Core 5` (ze względu na `for..in` / `slice()`):
1. `std/codec.core` (`Core 4` → import w linii 9)
2. `std/tensor.core` (`Core 3` → importy w liniach 22, 23)
3. `std/tween.core` (`Core 3` → import w linii 6)

Ponadto istniejący przykład repozytorium `examples/core4_demo.core` (`Core 4`) zgłasza **4× `[E6010]`** (linie 7–10), ponieważ `std.strlist`, `std.strbuf`, `std.dict` i `std.string` są wewnętrznie na warstwie `Core 5`. To cenne odkrycie dla przyszłego etapu rozdzielania `std/` na czyste podwarstwy `Core 4` vs `Core 5`.

### Weryfikacja zgodności dokumentacji z kodem `compiler/src/` i `std/arena.core`
- **`std/arena.core`**: potwierdzono 4× operacje `atomic.load`/`atomic.store` w ścieżce alokacji (`is_valid` linia `42`, `alloc` linie `127`, `128`, `132`) — generują `mfence` w backendzie `core1`.
- **`compiler/src/40_stmt_fn.core:15–50` (`emit_scope_restore`)**: potwierdzono **brak `mfence`** (czysty `mov [rax + 16], rcx`).
- **`README.md`**: znaleziono i naprawiono **3 nieaktualne wystąpienia `58` modułów `std.*` → `61`**.

---

## 5. Znane ograniczenia (pozostawione świadomie poza zakresem gałęzi)

1. **`compiler/src/40_stmt_fn.core` (`parse_core1_fn`)** w `0.9.0` nadal ignoruje arytmetykę `rax += rsi` / `rax += rdi` (odnotowane w `CORE_LEVELS.md`).
2. **Klasyfikacja jest analizą leksykalno-składniową (liniową)**, nie pełnym AST: wieloliniowe literały stringowe lub nietypowe formatowanie wieloliniowego `@core(\n4\n)` wykraczają poza bieżący parser liniowy.
3. **Kolejka BFS importów** ma stałe limity `64` pliki / `64 KiB` na zależność (teraz **głośno odrzucane** przez `[E6000]` zamiast cichego obcięcia) oraz rozwiązuje ścieżki względem katalogu pliku głównego, `.` i katalogów `-I`.
4. **`exp/core67/core7_mem.core::arc_release`**: używa `lock cmpxchg` eliminującego bezpośredni race na `free_head`, ale pełny wielowątkowy reuse pod dużym współbieżnym obciążeniem wymaga tagged pointera lub per-thread slabów (ochrona przed ABA).
5. **Testy `tests/test_core_levels.sh` sprawdzają wariant `build/strata-core-level` na Linuksie x86-64** (kompilator `0.9.0` nie był zmieniany).

---

## 6. Weryfikacja końcowa po naprawach

- `./scripts/check_golden.sh`: **`8/8 PASS`**
- `./tests/test_core_levels.sh`: **`TOTAL: 224 passed, 0 failed`** (`20/20` meta-mutantów zabitych, `96/100` `strata-mutate`, `16/16` przykładów, `onion_app`, `64/64` macierz `8×8`, `A1..A18` regresje bezpieczeństwa + runtime safety `exp/core67`)
- Walidacja streamowanego JSON-a (`38529 B`, 256 naruszeń) przez `python3 -m json.tool`: **`VALID JSON`**
- `exp/core67/opt_w4_cow.core`: **`OPT_W4_COW chk=12052268`** (checksum bez zmian)
