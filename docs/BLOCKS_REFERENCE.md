# STRATA Core 8 — Starter Block Library (`std.blocks`)

**50** podstawowych bloków, na których składa się potok Core 8: kształt danych, walidacja, bramki
tempa, agregacja, algebra klas `@rate`, sploty diamentu i arytmetyka cyfr. Import:

```strata
import std.blocks

r = job |> blocks.clamp(0, 4096) |> blocks.require_pos
```

Wszystkie zwracają `Outcome[i64]` (trójstan `Ok` / `Buffered` / `Dropped`) i mają obowiązkowe
`@rate(in:, out:)`. Zero alokacji, zero runtime'u — patrz [CORE8.md](CORE8.md) §13.2 (transport vs
payload) i §16 (ta biblioteka).

Kody odrzuceń: **204** brak dopasowania · **400** złe wejście · **409** duplikat · **413** za duże ·
**422** niepoprawny format · **429** przekroczone tempo.

Każdy blok trzymający stan zeruje `blocks.reset_all()`; zapas dla `budget` ustawia `blocks.set_budget(n)`.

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
