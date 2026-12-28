#!/bin/sh
# Jeden strzał na Kaggle (TPU v5e-8 albo T4): emituje moduły StableHLO przez STRATA i mierzy je przez XLA.
#
#   sh suite/tpu_bench/kaggle_run.sh --selftest                     # 512,1024,2048 × 10 wariantów
#   sh suite/tpu_bench/kaggle_run.sh --selftest --sizes 512,1024     # szybciej (oszczędza sesję)
#
# Nie trzeba wcześniej robić `make bootstrap`: `bin/strata` i `bin/stratac` są w repo i wystarczają
# do emisji modułów. `--bootstrap` wymusza pełny, świeży toolchain w `build/`.
set -eu

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"

if [ ! -x build/strata ] && [ ! -x bin/strata ]; then
    echo "==> brak toolchainu (build/strata i bin/strata) — make bootstrap" >&2
    make bootstrap
fi

if [ -x build/strata ]; then
    STRATA=./build/strata
else
    STRATA=./bin/strata
    echo "==> build/strata brak — używam $STRATA z repo (pełny toolchain: make bootstrap)" >&2
fi

exec python3 suite/tpu_bench/tpu_run.py --strata "$STRATA" "$@"
