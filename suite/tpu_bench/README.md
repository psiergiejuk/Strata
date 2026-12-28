# STRATA na TPU (backend StableHLO / XLA)

TPU **nie ma publicznego ISA ani kerneli** — nie da się dla niego emitować PTX-a jak dla CUDA.
Jedyny sposób, żeby „policzyć coś na TPU", to podać graf w **StableHLO** i pozwolić XLA zrobić
kafelkowanie, scheduling i mapowanie na MXU. Ten katalog robi dokładnie to:

```
std/xla.core                            emituje moduły StableHLO (tekst MLIR) — jak std/cuda.core emituje PTX
suite/tpu_bench/strata_tpu_bench.core   driver: wypisuje moduły dla 512²/1024²/2048², f32 i bf16 (separator @@@)
suite/tpu_bench/tpu_run.py              kompiluje je przez PJRT (jax._src.compiler.backend_compile_and_load)
                                        i mierzy — na CPU, GPU i TPU tym samym kodem
```

## Uruchomienie

**Na Kaggle (Accelerator: `TPU v5e-8`, wymaga weryfikacji tożsamości, 20 h/tydz. — osobna pula niż GPU):**

```bash
./build/strata run suite/tpu_bench/strata_tpu_bench.core > /tmp/modules.txt   # 30 modułów .mlir
python3 suite/tpu_bench/tpu_run.py --modules /tmp/modules.txt --selftest
```

albo jednym strzałem (runner sam woła toolchain):

```bash
python3 suite/tpu_bench/tpu_run.py --strata ./build/strata --selftest
```

Szybki przebieg na jednym rozmiarze (oszczędza czas sesji):

```bash
python3 suite/tpu_bench/tpu_run.py --strata ./build/strata --sizes 512,1024 --iters-512 20 --iters-1024 10
```

**`build/strata` nie istnieje?** Na świeżym klonie to normalne — i **nie trzeba `make bootstrap`, żeby
wyemitować moduły**: `bin/strata` i `bin/stratac` są w repo. Runner znajduje toolchain sam (kolejność:
`--strata` → `bin/strata` → `--bootstrap` → `make bootstrap`) i wypisuje, czego użył. Pusta kolumna
„STRATA" w tabeli GPU i `modułów: 0` to prawie zawsze dokładnie ten przypadek.

Jednym strzałem (toolchain + emisja + pomiar):

```bash
sh suite/tpu_bench/kaggle_run.sh --selftest                            # 512, 1024, 2048
sh suite/tpu_bench/kaggle_run.sh --selftest --sizes 512,1024 --iters-512 20 --iters-1024 10
```

**Lokalnie bez akceleratora** (tylko test poprawności — backend `cpu`):

```bash
python3 -m pip install -q "jax[cpu]"
python3 suite/tpu_bench/tpu_run.py --strata ./build/strata --selftest --sizes 512 --iters-512 3
```

## Co runner mówi o sprzęcie

Pierwsze trzy linie wyjścia to `backend`, `device` i szczyt bf16. Jeśli backend to `cpu` albo `gpu`, runner
wypisuje wprost, że **to nie są liczby z TPU** (i że `pct_peak` zostanie pusty) — na Kaggle zmień
*Settings → Accelerator* na **TPU v5e-8**; pula TPU jest osobna od GPU, więc sesja z T4 nie policzy TPU.

## Jedenasta poprawka: bf16 to na TPU **optymalizacja**, nie kosmetyka

Każda operacja występuje w dwóch wariantach. To nie jest „ten sam benchmark w innym typie":

| wariant | co robi XLA | sens |
|---|---|---|
| `*_f32` | f32 **nie ma ścieżki MXU** na v5e (MXU = bf16/int8) → emulacja (bf16×3) albo VPU | punkt odniesienia „jak wygląda naiwny port" |
| `gemm_bf16`, `gelu_gemm_bf16` | natywny MXU, akumulacja f32 wewnątrz | pełna prędkość TPU |
| `softmax_bf16`, `layernorm_bf16` | **I/O bf16 (2× mniej ruchu) + matematyka w f32** | redukcja 1024 elementów w bf16 (8-bitowa mantysa) nie ma sensu numerycznie; tak samo robią kernele TPU |
| `ffn_bf16` | LN/softmax w f32, oba GEMM-y i GELU w bf16 | hybryda, którą realnie pisze się na TPU |

Mieszanie typów jest celowe: **im więcej bf16, tym więcej MXU, ale nie kosztem redukcji**. Runner liczy
`pct_peak` tylko dla wariantów bf16 (197 TFLOP/s/chip na v5e) — porównywanie f32 z peakiem bf16 myli.

## Dane wejściowe (i dlaczego to ma znaczenie dla `--selftest`)

Wejścia są **centrowane i skalowane `σ = 0.5/√n`**, czyli jak realne wagi. Przy jednostajnych dodatnich
macierzach logity drugiego GEMM w FFN rosną do ±10³, softmax staje się *one-hot* i w bf16 zmienia się
**argmax** — wynikowy błąd ~0.19 nie jest wtedy błędem modułu, tylko uwarunkowaniem zadania. Dla gęstych
GEMM rozkład danych nie wpływa na czas, więc pomiary zostają porównywalne, a testy numeryczne — sensowne.

## Czego ten benchmark mierzy (a czego nie)

Mierzy: **ile wyciąga XLA z grafu wyemitowanego przez STRATA** — czyli górny pułap tego, co da się osiągnąć
na TPU bez pisania kerneli — plus kolumnę `JAX_TPU_RESULT` z równoważnego programu w JAX.

Nie mierzy: wydajności naszego kodu. Na TPU **całą robotę robi XLA**: nie ma tam naszych kafelków, potoku
ani `ldmatrix`. Jeżeli `STRATA_TPU_RESULT` i `JAX_TPU_RESULT` wyjdą blisko siebie — **to jest poprawny
wynik eksperymentu, nie błąd pomiaru**. Między sprzętami porównuj tylko **procent szczytu**.

## Czego nie ma (świadomie)

- **Wiele chipów.** `TPU v5e-8` ma 8 chipów, ale nasze moduły są jedno-urządzeniowe. Skalowanie wymaga
  partycjonowania SPMD — adnotacji `sdy.sharding` w module albo `in_shardings` po stronie JAX-a — czyli
  innego projektu niż „wygeneruj tekst HLO". Kandydat na osobny krok (da się testować na CPU z
  `XLA_FLAGS=--xla_force_host_platform_device_count=8`).
- **Dynamicznych kształtów.** XLA wymaga statycznych; 512/1024/2048 są wypisane w driverze.
- Stabilnego API: `jax._src.compiler.backend_compile_and_load` jest prywatne (to ta sama ścieżka, której
  używa `jax.jit`). Jeśli zniknie, runner wypisze `STRATA_TPU_FAIL` per moduł i nadal policzy `JAX_TPU_RESULT`.

## Stan weryfikacji

Wszystkie 30 modułów (3 rozmiary × 10 operacji) kompiluje się i przechodzi `--selftest` na backendzie **CPU**
(błędy w granicach zaokrągleń: f32 `1e-8…1e-7`, bf16 `1e-5…1e-2` przy wartościach rzędu 1). Brakuje
wyłącznie przebiegu na samym TPU — ten sam plik `tpu_run.py` bez zmian, bo `backend_compile_and_load`
przyjmuje moduł MLIR i wybiera backend z PJRT.
