# STRATA na TPU (backend StableHLO / XLA)

TPU **nie ma publicznego ISA ani kerneli** — nie da się dla niego emitować PTX-a jak dla CUDA.
Jedyny sposób, żeby „policzyć coś na TPU", to podać graf w **StableHLO** i pozwolić XLA zrobić
kafelkowanie, scheduling i mapowanie na MXU. Ten katalog robi dokładnie to:

```
std/xla.core                        emituje moduły StableHLO (tekst MLIR) — jak std/cuda.core emituje PTX
suite/tpu_bench/strata_tpu_bench.core   driver: wypisuje moduły dla 512² i 1024² (separator @@@)
suite/tpu_bench/tpu_run.py          kompiluje je przez PJRT (jax._src.compiler.backend_compile_and_load)
                                    i mierzy — na CPU, GPU i TPU tym samym kodem
```

## Uruchomienie

**Na Kaggle (Accelerator: `TPU v5e-8`, wymaga weryfikacji tożsamości):**

```bash
./build/strata run suite/tpu_bench/strata_tpu_bench.core > /tmp/modules.txt   # same moduły .mlir
python3 suite/tpu_bench/tpu_run.py --modules /tmp/modules.txt --selftest
```

albo jednym strzałem (runner sam woła toolchain):

```bash
python3 suite/tpu_bench/tpu_run.py --strata ./build/strata --selftest
```

**Lokalnie bez akceleratora** (sensowne tylko jako test poprawności — dostaniesz backend `cpu`):

```bash
python3 -m pip install -q "jax[cpu]"
python3 suite/tpu_bench/tpu_run.py --strata ./build/strata --selftest --sizes 512 --iters-512 3
```

## Co ten benchmark mierzy (a czego nie)

Mierzy: **ile wyciąga XLA z grafu wyemitowanego przez STRATA** — czyli „górny pułap" tego, co da się
osiągnąć na TPU bez pisania kerneli, plus kolumna `JAX_TPU_RESULT` z równoważnego programu w JAX
(czyli uczciwy baseline „tej samej treści, innego frontendu").

Nie mierzy: wydajności naszego kodu. Na TPU **całą robotę robi XLA** — nie ma tam naszych kafelków,
potoku, `ldmatrix`, ani niczego, co diagnozowaliśmy w `strata_mma_f16_f32`. Jeżeli `STRATA_TPU_RESULT`
i `JAX_TPU_RESULT` wychodzą zbliżone, to jest to **poprawny wynik**, a nie błąd pomiaru.

Liczby z T4 nie są porównywalne 1:1: tam mierzymy ręcznie pisane kernele CUDA na 65 TFLOP/s FP16 TC,
tu graf XLA na ~197 TFLOP/s bf16/MXU (v5e, na chip). Porównywać można tylko **procent szczytu**.

## Czego się spodziewać

| wiersz | co robi TPU | uwaga |
|---|---|---|
| `gemm_bf16` | natywna ścieżka MXU | tu TPU jest najmocniejsze; oczekuj dziesiątek % szczytu |
| `gemm_f32` | **brak f32 na MXU** — XLA emuluje (bf16×3 / VPU) | wynik będzie *gorszy niż bf16*, i to jest sprzęt, nie nasz błąd |
| `softmax`, `layernorm` | VPU + redukcje po wierszach | wąskie gardło pasma, nie mocy — jak na GPU, ale inne proporcje |
| `ffn_f32` | LN → GEMM → GELU → GEMM → softmax | dominują dwa GEMM-y; `tanh` jest drogi na VPU |

Żeby zobaczyć MXU w pełnej formie, uruchom z `--sizes 2048` (zmień też `_bench_size` w
`strata_tpu_bench.core`), gdzie macierze przestają się mieścić w L2 — tam kafelkowanie XLA zaczyna
odgrywać rolę, której przy 512²/1024² jeszcze nie widać.

## Ograniczenia implementacji

- `jax._src.compiler.backend_compile_and_load` jest **prywatnym** API JAX-a (to ta sama ścieżka, której
  używa `jax.jit`). Jeśli w przyszłej wersji JAX-a zniknie, runner wypisze `STRATA_TPU_FAIL` per moduł
  i nadal policzy kolumnę `JAX_TPU_RESULT` (czyli porównanie przetrwa, straci tylko „moduły z STRATA").
- Moduły są wyłącznie **jedno-urządzeniowe**. `TPU v5e-8` ma 8 chipów; skalowanie na wiele chipów
  (`shard_map`, kolektywy, `psum`) to osobny temat i osobne pomiary.
- Wszystkie kształty są **statyczne** (XLA nie lubi dynamicznych): 512 i 1024 są zaszyte w module.
