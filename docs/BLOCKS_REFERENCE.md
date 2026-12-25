# STRATA Core 8 — Starter Block Library (`std.blocks`)

**117** bloków, na których składa się potok Core 8: kształt danych, walidacja, bramki tempa,
agregacja, algebra klas `@rate`, sploty diamentu, arytmetyka cyfr, warianty z uchwytem instancji
(§M) oraz bloki usługowe — CSV/JSON/HTTP, zegar i kolejka (§N). Numeracja 1–100 to rdzeń,
101–108 to `*_h`, 109–117 to usługi. Import:

```strata
import std.blocks

r = job |> blocks.clamp(0, 4096) |> blocks.require_pos
```

Wszystkie zwracają `Outcome[i64]` (trójstan `Ok` / `Buffered` / `Dropped`) i mają obowiązkowe
`@rate(in:, out:)`. Zero alokacji, zero runtime'u — patrz [CORE8.md](CORE8.md) §13.2 (transport vs
payload) i §16 (ta biblioteka).

Kody odrzuceń: **204** brak dopasowania (element wypada ze strumienia) · **400** poza zadeklarowanym
zakresem / zły kształt · **409** duplikat (klucz już widziany) · **413** za duże · **422** niepoprawny
format (np. wartość ujemna tam, gdzie nie ma sensu) · **429** przekroczone tempo.

Te kody to **bramki kształtu i tempa, nie werdykty domenowe** (§13.2 CORE8): blok mówi „nie obsługuję
tego wejścia", a nie „dane są złe".

Każdy blok trzymający stan zeruje `blocks.reset_all()`; zapas dla `budget` ustawia `blocks.set_budget(n)`.

Sto bloków: 50 pierwszych to kształt/rate/agregacja/diament/cyfry (§5–§15 CORE8), 50 kolejnych to
dialog/UI, login i sesja, wykres i raport, tekst oraz harmonogram. Wszystkie mówią jednym payloadem
`i64`, więc składają się w jeden potok bez konwersji.

## Quick Index

| Grupa | Bloki |
|---|---|
| **A. Kształt danych** | `pass`, `reject`, `clamp`, `abs_v`, `negate`, `scale2`, `sign_of`, `floor_to_10` |
| **B. Walidacja** | `require_pos`, `require_nonzero`, `not_negative`, `max_val`, `in_range`, `even_only`, `odd_only`, `mod_k` |
| **C. Bramki tempa** | `hold`, `rate_gate`, `budget`, `retry_once`, `throttle_half`, `shed_gt` |
| **D. Agregacja** | `acc_sum`, `acc_count`, `acc_min`, `acc_max`, `acc_avg`, `batch`, `first_only`, `dedup` |
| **E. Algebra klas @rate** | `class_for_hz`, `merge_class`, `wire_ok`, `class_ns`, `fanin_ok`, `clamp_class` |
| **F. Diament** | `join_sum`, `join_max`, `join_ratio`, `tee_l`, `tee_r`, `pair_left`, `pair_right` |
| **G. Cyfry i kody** | `digits_sum`, `digits_count`, `ascii_upper`, `hex_nibble`, `hex_digit`, `is_digit`, `hash_djb2` |
| **H. Dialog / UI** | `dialog_open`, `dialog_modal`, `dialog_title`, `dialog_body`, `dialog_buttons`, `dialog_choice`, `dialog_busy`, `dialog_close`, `menu_item`, `hotkey` |
| **I. Login / sesja** | `user_shape`, `pass_shape`, `login_pair`, `token_issue`, `token_check`, `session_open`, `session_close`, `role_of`, `attempt_budget`, `lockout_reset` |
| **J. Wykres / raport** | `bar_height`, `axis_ticks`, `plot_point`, `legend_label`, `pct_of`, `histogram_bin`, `series_len`, `report_cols`, `spark_char`, `chart_scale` |
| **K. Tekst** | `lower_ascii`, `drop_space`, `slug_char`, `truncate_at`, `join_pair`, `split_hi`, `split_lo`, `rot13`, `checksum8`, `is_alpha` |
| **L. Harmonogram** | `tick_ms`, `debounce`, `cooldown`, `backoff`, `window_open`, `window_close`, `heartbeat`, `deadline_ok`, `next_slot`, `cron_min` |
| **M. Instancje `*_h`** | `rate_gate_h`, `batch_h`, `dedup_h`, `debounce_h`, `acc_sum_h`, `acc_avg_h`, `budget_h`, `first_only_h` |
| **N. Usługi** | `csv_rows`, `csv_fields`, `csv_header`, `csv_cell`, `json_check`, `http_status`, `clock_gate_h`, `queue_push_h`, `queue_pop_h` |

## Full reference

| # | blok | `@rate(…)` | wejście | co robi |
|---|---|---|---|---|

| 1 | `pass` | `in: R100, out: R100` | v | przepuszcza wartość nietkniętą (tożsamość, dno potoku i miejsce na breakpoint) |
| 2 | `reject` | `in: R1, out: R1` | code | odrzuca wszystko z podanym kodem (jawny koniec potoku, świetne w testach) |
| 3 | `clamp` | `in: R100, out: R100` | v, lo, hi | obcina do [lo, hi] |
| 4 | `abs_v` | `in: R100, out: R100` | v | wartość bezwzględna |
| 5 | `negate` | `in: R100, out: R100` | v | zmiana znaku |
| 6 | `scale2` | `in: R100, out: R100` | v | podwojenie (typowy „wzbogacenie", które nie zmienia rzędu wielkości) |
| 7 | `sign_of` | `in: R100, out: R100` | v | -1 / 0 / 1 |
| 8 | `floor_to_10` | `in: R100, out: R100` | v | zaokrągla w dół do dziesiątki |
| 9 | `require_pos` | `in: R100, out: R100` | v | dodatnie, inaczej Dropped(400) |
| 10 | `require_nonzero` | `in: R100, out: R100` | v | niezerowe, inaczej Dropped(204) |
| 11 | `not_negative` | `in: R100, out: R100` | v | nieujemne, inaczej Dropped(400) |
| 12 | `max_val` | `in: R100, out: R100` | v, n | nie większe niż n, inaczej Dropped(413) |
| 13 | `in_range` | `in: R100, out: R100` | v, lo, hi | w [lo, hi], inaczej Dropped(204) |
| 14 | `even_only` | `in: R100, out: R100` | v | parzyste, inaczej Dropped(422) |
| 15 | `odd_only` | `in: R100, out: R100` | v | nieparzyste, inaczej Dropped(422) |
| 16 | `mod_k` | `in: R100, out: R100` | v, k | reszta z dzielenia; k == 0 to Dropped(400), nie wyjątek |
| 17 | `hold` | `in: R100, out: R1` | v | zawsze Buffered(1): „nie teraz", bez odrzucania (zawieszenie potoku) |
| 18 | `rate_gate` | `in: R100, out: R1` | v, k | przepuszcza 1 na k wywołań, resztę odrzuca z 429 (odpowiednik .limit()) |
| 19 | `budget` | `in: R100, out: R1` | v | puszcza dopóki zapas nie zejdzie do zera, potem Dropped(429) |
| 20 | `retry_once` | `in: R100, out: R100` | v | pierwsze wejście Buffered(1), drugie z tym samym kluczem Ok(v) |
| 21 | `throttle_half` | `in: R100, out: R1` | v | 2 z każdych 4 wywołań (kroki 1–2), resztę Dropped(429) (okno kroczone, nie zegarowe; licznik własny, `reset_all` go zeruje) |
| 22 | `shed_gt` | `in: R100, out: R1` | v, n | odrzuca 429 to, co większe niż n (zrzut nadmiaru, nie błąd danych) |
| 23 | `acc_sum` | `in: R10K, out: R1` | v | suma narastająca |
| 24 | `acc_count` | `in: R10K, out: R1` | v | liczba sztuk |
| 25 | `acc_min` | `in: R10K, out: R1` | v | minimum (pierwsza wartość ustawia próg) |
| 26 | `acc_max` | `in: R10K, out: R1` | v | maksimum (pierwsza wartość ustawia próg) |
| 27 | `acc_avg` | `in: R10K, out: R1` | v, k | średnia sum narastających podzielona przez k (k == 0 to Dropped(400)) |
| 28 | `batch` | `in: R10K, out: R1` | v, k | zbiera k sztuk: Buffered(n) do pełna, potem Ok(suma) i zerowanie (wzorzec granicy) |
| 29 | `first_only` | `in: R10K, out: R1` | v | przepuszcza pierwszy element, kolejne Dropped(409) |
| 30 | `dedup` | `in: R10K, out: R1` | v | klucz już widziany to Dropped(409); klucz = v & 63 |
| 31 | `class_for_hz` | `in: R1, out: R1` | hz | najmniejsza klasa mieszcząca podaną częstotliwość (R1=1 … R10K=10000) |
| 32 | `merge_class` | `in: R1, out: R1` | r, k | k strumieni klasy r potrzebuje r + ceil(log10 k), najwyżej R10K (§5.2) |
| 33 | `wire_ok` | `in: R1, out: R1` | producer_out, consumer_in | czy krawędź producer.out <= consumer.in przechodzi E8020 (1 = tak) |
| 34 | `class_ns` | `in: R1, out: R1` | c | budżet nanosekund na operację dla klasy (R1 = 1 s, R10K = 100 us) |
| 35 | `fanin_ok` | `in: R1, out: R1` | r, k, consumer_in | czy k źródeł klasy r mieści się w zadeklarowanym wejściu konsumenta |
| 36 | `clamp_class` | `in: R1, out: R1` | c | przycina numer klasy do 0..4 |
| 37 | `join_sum` | `in: R10, out: R1` | a, b | join dwuwejściowy: a + b (§3.5, klasa merge_class(R1, 2) = R10) |
| 38 | `join_max` | `in: R10, out: R1` | a, b | join dwuwejściowy: max(a, b) |
| 39 | `join_ratio` | `in: R10, out: R1` | a, b | join dwuwejściowy: a * 100 / b, b == 0 to Dropped(204) |
| 40 | `tee_l` | `in: R1, out: R1` | v | lewa noga rozgałęzienia: przepuszcza wartość (fan-out robi okablowanie) |
| 41 | `tee_r` | `in: R1, out: R1` | v | prawa noga rozgałęzienia: przepuszcza **tę samą** wartość |
| 42 | `pair_left` | `in: R1, out: R1` | v | lewa strona spotkania dwóch sygnałów: czeka Buffered, aż przyjdzie prawa; jeden czekający na klucz, powtórka nie podnosi głębokości, `-1` jest poprawną wartością |
| 43 | `pair_right` | `in: R1, out: R1` | v | prawa strona spotkania: kto przyjdzie drugi, ten odblokowuje parę |
| 44 | `digits_sum` | `in: R100, out: R100` | v | suma cyfr dziesiętnych (znak ignorowany) |
| 45 | `digits_count` | `in: R100, out: R100` | v | liczba cyfr dziesiętnych (0 ma jedną) |
| 46 | `ascii_upper` | `in: R100, out: R100` | c | mała litera na wielką, reszta bez zmian |
| 47 | `hex_nibble` | `in: R100, out: R100` | n | 0..15 na kod ASCII cyfry szesnastkowej, poza zakresem Dropped(422) |
| 48 | `hex_digit` | `in: R100, out: R100` | c | kod ASCII cyfry szesnastkowej na wartość 0..15, inaczej Dropped(422) |
| 49 | `is_digit` | `in: R100, out: R100` | c | cyfra ASCII czy nie; nie-cyfra to Dropped(422), nie „fałsz" |
| 50 | `hash_djb2` | `in: R100, out: R100` | v | djb2 po cyfrach dziesiętnych, przycięty do 16 bitów |

### H–L. Paczka 51–100

Bloki 51–100 mówią jednym payloadem `i64` i mają **jedną wspólną regułę kształtu**
(`_shape_len(n, lo, hi)` w kodzie):

| sytuacja | kod |
|---|---|
| wartość ujemna | **422** zły format |
| poniżej dolnej granicy | **400** poza zadeklarowanym zakresem |
| powyżej górnej granicy | **413** za duże |

Wcześniej każdy blok miał własną, niespójną granicę (`dialog_title(0)` dawało 400, a
`pass_shape(4)` 422 za to samo — za małą wartość).

| # | Blok | `@rate` | Wejścia | Co robi |
|---|---|---|---|---|
| 51 | `dialog_open` | `in: R1, out: R1` | spec | spec = kind (0..3) \| buttons (1..3) przesunięte o 4: bramka kształtu okna |
| 52 | `dialog_modal` | `in: R1, out: R1` | spec | tylko bit modalności przechodzi dalej |
| 53 | `dialog_title` | `in: R100, out: R100` | n | tytuł 1..64 znaków; 0 to pusty tytuł (400), więcej niż 64 to 413 |
| 54 | `dialog_body` | `in: R100, out: R100` | n | treść 0..512; pusta treść jest poprawna (dialog z samym tytułem) |
| 55 | `dialog_buttons` | `in: R1, out: R1` | n | 1..3 przyciski; 0 i 4+ to zły kształt okna |
| 56 | `dialog_choice` | `in: R1, out: R1` | n | wybór przycisku: 0 = zamknięcie krzyżykiem, 1..3 = przycisk |
| 57 | `dialog_busy` | `in: R1, out: R1` | v | dopóki okno jest otwarte, nic nowego nie wchodzi (Buffered, nie Dropped) |
| 58 | `dialog_close` | `in: R1, out: R1` | v | zamknięcie okna zwalnia bramkę `dialog_busy` |
| 59 | `menu_item` | `in: R1, out: R1` | i | pozycja menu 0..9. Czysty kształt: wcześniej zapisywał `blk_menu_pick`, którego |
| 60 | `hotkey` | `in: R100, out: R100` | c | ASCII litera/cyfra na kod akcji: 0..25 dla a..z, 100..109 dla 0..9 |
| 61 | `user_shape` | `in: R1, out: R1` | u | identyfikator użytkownika 1..999999; 0 to brak, ujemny to zły format |
| 62 | `pass_shape` | `in: R100, out: R100` | n | długość hasła 8..128: poniżej 8 → 400, powyżej 128 → 413, ujemna → 422 |
| 63 | `login_pair` | `in: R1, out: R1` | u, p | dwa wejścia naraz: użytkownik i hasło muszą być oba kształtne. |
| 64 | `token_issue` | `in: R1, out: R1` | seed | token z ziarna (ten sam algorytm co `hash_djb2`, inny klucz) |
| 65 | `token_check` | `in: R1, out: R1` | tok | token jednorazowy: ten sam token drugi raz → 409 (klucz jest sprawdzany, nie tylko adres w tablicy) |
| 66 | `session_open` | `in: R1, out: R1` | sid | sesja z tożsamością: ta sama `sid` drugi raz → 409; do 8 równoległych, dziewiąta czeka (`Buffered(8)`) |
| 67 | `session_close` | `in: R1, out: R1` | sid | zwalnia slot sesji; zamykanie sesji, której nie ma → 409 |
| 68 | `role_of` | `in: R1, out: R1` | level | 0 gość, 1 użytkownik, 2 administrator; inna wartość to zły kształt |
| 69 | `attempt_budget` | `in: R100, out: R100` | n | bramka tempa prób logowania: ponad `n` prób to 429 |
| 70 | `lockout_reset` | `in: R1, out: R1` | v | zerowanie licznika prób (po udanym logowaniu) |
| 71 | `bar_height` | `in: R1, out: R1` | v, maxh | wartość 0..100 na wysokość 0..maxh pikseli |
| 72 | `axis_ticks` | `in: R1, out: R1` | n | 1..10 podziałek; 0 nic nie znaczy, 11+ to za dużo na osi |
| 73 | `plot_point` | `in: R1, out: R1` | x, y | punkt (x, y) w zakresie 0..1023, pakowany jako x * 1024 + y |
| 74 | `legend_label` | `in: R100, out: R100` | n | długość etykiety 1..16; dłuższa nie zmieści się w legendzie |
| 75 | `pct_of` | `in: R1, out: R1` | v, total | promile całości (0..1000); total <= 0 to zły format, nie „zero procent" |
| 76 | `histogram_bin` | `in: R1, out: R1` | v | koszyk 0..9 po 10 jednostek; powyżej 99 wpada do ostatniego |
| 77 | `series_len` | `in: R1, out: R1` | n | długość serii 1..4096 punktów |
| 78 | `report_cols` | `in: R1, out: R1` | n | szerokość kolumny raportu 1..80 (terminal) |
| 79 | `spark_char` | `in: R1, out: R1` | v | 0..7 na znak „iskry" ▁..█ (U+2581 + v), jak w sparkline |
| 80 | `chart_scale` | `in: R1, out: R1` | v, k | mnożenie skali z bramką przepełnienia (\|v\| > 10^9 to 413) |
| 81 | `lower_ascii` | `in: R100, out: R100` | c | wielka litera na małą, reszta bez zmian |
| 82 | `drop_space` | `in: R100, out: R100` | c | spacja/tabulator/nowa linia wypada ze strumienia jako 204 (brak dopasowania) |
| 83 | `slug_char` | `in: R100, out: R100` | c | tylko [a-z0-9-] przechodzi; reszta to 204 (wypada), nie „błąd" |
| 84 | `truncate_at` | `in: R100, out: R100` | n, limit | długość do `n`: dłuższy tekst to 413 (obcinanie to decyzja wołającego) |
| 85 | `join_pair` | `in: R1, out: R1` | hi, lo | dwie 10-bitowe liczby w jedną: hi * 1024 + lo |
| 86 | `split_hi` | `in: R1, out: R1` | v | górne 10 bitów pary |
| 87 | `split_lo` | `in: R1, out: R1` | v | dolne 10 bitów pary |
| 88 | `rot13` | `in: R100, out: R100` | c | litery przesunięte o 13, cyfry i znaki bez zmian |
| 89 | `checksum8` | `in: R100, out: R100` | v | suma bajtów złożona do 8 bitów |
| 90 | `is_alpha` | `in: R100, out: R100` | c | litera ASCII czy nie; nie-litera to 422 (żeby nie mylić z „fałsz") |
| 91 | `tick_ms` | `in: R1, out: R1` | ms | długość kroku 0..1000 ms; większa to zły kształt |
| 92 | `debounce` | `in: R1, out: R1` | v | przepuszcza co drugi sygnał: pierwszy idzie, drugi czeka (Buffered(1)), |
| 93 | `cooldown` | `in: R1, out: R1` | v | po przyjęciu zdarzenia bramka zamyka się na jeden krok |
| 94 | `backoff` | `in: R1, out: R1` | attempt | 2^próba przycięte do 1024 kroczy |
| 95 | `window_open` | `in: R1, out: R1` | v | otwiera okno zbierania; otwarte okno to zły kształt (409) |
| 96 | `window_close` | `in: R1, out: R1` | v | zamyka okno zbierania |
| 97 | `heartbeat` | `in: R1, out: R1` | tick, gap | brak bicia przez `gap` kroczy to Buffered (czekamy), nie odrzucenie |
| 98 | `deadline_ok` | `in: R1, out: R1` | ms | dodatni zapas czasu przechodzi, zerowy/ujemny to minięty termin (429) |
| 99 | `next_slot` | `in: R1, out: R1` | v | round-robin po 8 slotach **dla tego klucza**: `v` wybiera pierścień (16 pierścieni), |
| 100 | `cron_min` | `in: R1, out: R1` | m | minuta 0..59; poza zakresem to zły kształt |

### M. Instancje: `*_h` (101–108)

Każdy blok stanowy bez sufiksu jest **singletonem**. Wariant z uchwytem `h` (0..7) trzyma stan we
własnym wierszu tabeli, więc dwie bramki / dwa batche / dwa dedupy w jednym programie są niezależne.
Poza zakresem `h` → `Dropped(400)`.

| # | Blok | `@rate` | Wejścia | Co robi |
|---|---|---|---|---|
| 101 | `rate_gate_h` | `in: R1, out: R1` | v, k, h | co `k`-te zdarzenie instancji `h` przechodzi; reszta `Buffered(0)` |
| 102 | `batch_h` | `in: R100, out: R1` | v, k, h | zbiera `k` wartości instancji `h`, domyka `Ok(sum)` |
| 103 | `dedup_h` | `in: R100, out: R100` | v, h | 32 klucze **na instancję**; powtórka → `Dropped(409)` |
| 104 | `debounce_h` | `in: R1, out: R1` | v, h | powtórka tej samej wartości w instancji → `Dropped(204)` |
| 105 | `acc_sum_h` | `in: R10K, out: R1` | v, h | suma bieżąca instancji |
| 106 | `acc_avg_h` | `in: R10K, out: R1` | v, h | średnia bieżąca instancji |
| 107 | `budget_h` | `in: R1, out: R1` | v, cap, h | po `cap` zdarzeniach instancji → `Dropped(429)` |
| 108 | `first_only_h` | `in: R1, out: R1` | v, h | tylko pierwsza wartość instancji, reszta `Dropped(204)` |

Pomocnicze (nie bloki): `reset_h(h)` zeruje jedną instancję i zwraca `0`, `acc_take_h(h)` zabiera
sumę i zeruje akumulator. `reset_all()` zeruje też instancje.

### N. Bloki usługowe (109–117)

Robią realną robotę, ale **nie dotykają I/O**: dane dostają jako `(ptr, len)`, bufor wyjściowy
podaje wołający. Zero alokacji — czytają bajty przez `arena.rd8`, CSV przez `std.csv`.

| # | Blok | `@rate` | Wejścia | Co robi |
|---|---|---|---|---|
| 109 | `csv_rows` | `in: R100, out: R1` | src, len | liczba wierszy; pusto → 400, >100 000 → 413, brak wierszy → 422 |
| 110 | `csv_fields` | `in: R100, out: R1` | src, len, delim | liczba pól nagłówka; zły `delim` → 422 |
| 111 | `csv_header` | `in: R100, out: R1` | src, len, delim, want | nagłówek musi mieć `want` kolumn, inaczej `Dropped(422)` |
| 112 | `csv_cell` | `in: R100, out: R1` | src, len, row, col, delim, out, cap | odkodowana komórka do `out`; brak komórki → 400, nie mieści się → 413 |
| 113 | `json_check` | `in: R100, out: R1` | src, len | balans nawiasów i cudzysłowów; `Ok(maks. głębokość)`, niezbalansowany → 422 |
| 114 | `http_status` | `in: R10K, out: R1` | src, len | kod z pierwszej linii odpowiedzi; nie `HTTP…` lub spoza 100–599 → 422 |
| 115 | `clock_gate_h` | `in: R1, out: R1` | now_ms, per_ms, h | **prawdziwy** zegar: jedno zdarzenie na `per_ms`; za wcześnie → `Buffered(ile ms)` |
| 116 | `queue_push_h` | `in: R1, out: R1` | v, h | FIFO 16 slotów na instancję; pełna → `Dropped(413)` |
| 117 | `queue_pop_h` | `in: R1, out: R1` | h | zdjęcie z kolejki; pusto → `Buffered(0)` |

Granice tych bloków są opisane wprost w [CORE8.md](CORE8.md) §16.4: `json_check` sprawdza tylko
**strukturę** (nie jest parserem JSON-a), `http_status` czyta tylko pierwszą linię (nie jest
klientem HTTP), a `clock_gate_h` dostaje `now_ms` od wołającego, żeby został deterministyczny.

## Reguły, których te bloki pilnują

* **`Dropped` nie jest werdyktem domenowym** — blok odrzuca to, czego nie obsługuje, z kodem
  transportowym; decyzja biznesowa jedzie osobnym sygnałem (CORE8.md §13.2).
* **`Buffered` tylko w bramkach i skrzynkach** (`hold`, `rate_gate`, `batch`, `retry_once`,
  `pair_left`/`pair_right`). To jedyny mechanizm backpressure.
* **Stan jest w module**, więc biblioteka jest jedną instancją: `reset_all()` przed każdym
  niezależnym przebiegiem. Stan per instancja to phase 5 `state:` (CORE8.md §3.7).
* **Payload to `i64`** (handle) — bloki są `-> Outcome[i64]`, więc „dokument" to uchwyt do wiersza
  tabeli (CORE8.md §14.1).
* **Klasy są deklaracją, nie gwarancją** — `wire_ok`, `merge_class` i `fanin_ok` liczą te same reguły,
  których pilnuje E8020 (CORE8.md §5.2), ale para sygnałów spięta przez `pair_left`/`pair_right`
  wymyka się im, bo sprzężenie siedzi w stanie (CORE8.md §15.3).


## Przykład: `job.to(login)`

Cały sens biblioteki widać, gdy blok złożony z pięciu ogniw jest wołany z okablowania — pełny,
uruchomiony plik: `examples/level8/login_flow.core`.

**Docelowo** (CORE8.md §14-15):

```strata
@rate(in: R100, out: R1)
block login(user: User)
    needs { require_pos, rate_gate, dedup, budget, hash_djb2 }
    emits { token(Token), denied(code) }
{ … }

jobs.to(login)                      # <- wywołanie
login.token.to(session.open)        # .emits -> sygnał
login.denied.to(audit.reject)
```

**Dziś** (dokładnie to samo, bez `needs`/`emits`/`.to()`):

```strata
@rate(in: R100, out: R1)
block login(user: i64) -> Outcome[i64] {
    v1  = blocks.require_pos(user)?      # .needs: require_pos
    v2  = blocks.rate_gate(v1, 3)?       # .needs: rate_gate — 1 na 3 próby
    v3  = blocks.dedup(v2)?              # .needs: dedup
    v4  = blocks.budget(v3)?             # .needs: budget
    tok = blocks.hash_djb2(v4)?          # .needs: hash_djb2
    return Ok(tok)                       # .emits: token(Token)
}

r = job |> login                         # jobs.to(login)
match r {
    Ok(token)   { … }                    # login.token  -> session.open
    Buffered(d) { … }                    # login.wait   -> retry_pool
    Dropped(code) { … }                  # login.denied -> audit.reject
}
```

`?` przenosi trójstan, więc **ciało bloku nie ma ani jednego `match`** — propagacja `Dropped` i
`Buffered` jest darmowa. To jest różnica między „blok z bloków" a ręcznym splotem gałęzi z §3.5.

Wynik dla 12 prób, użytkownicy `[3, 0, 7, 3, 12, -5, 3, 9, 7, 0, 15, 4]`, zapas `budget` = 2:

```
login ok=2 denied=10 codes=400:3,429:7 tokens 46504 46510
login parked wait=12 ok=0 denied=0
```

| ogniwo | efekt |
|---|---|
| `require_pos` | 3× `Dropped(400)` — użytkownik 0, 0, -5 |
| `rate_gate(3)` | 6× `Dropped(429)` — hamulec brute-force, przepuszcza 1 na 3 |
| `dedup` | 0 odrzuceń — ocalali `[3, 9, 4]` są różni |
| `budget` (zapas 2) | 1× `Dropped(429)` — trzeci się nie mieści |
| `hash_djb2` | tokeny 46504 i 46510 |

Druga linia to ten sam strumień za blokiem `hold`: **`Buffered` parkuje próbę, nie odrzuca** —
12× `wait`, zero odrzuceń, zero sesji. To jest cała różnica między „czekaj" a „nie".
