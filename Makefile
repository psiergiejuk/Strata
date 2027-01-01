.PHONY: test build android android-smoke run xray ir mutate core-level test-core-levels c67 test-c67 bootstrap promote repl repl-jit clean

FILE ?= examples/exit42.core
OUT  ?= build/$(basename $(notdir $(FILE)))
BINS := strata stratac strata-exec strata-pack strata-doc strata-mutate strata-fetch strata-debug strata-pkg strata-fmt
STRATAC_ALL := $(sort $(wildcard compiler/src/*.core))
# Kolejnosc skladania ma znaczenie w DWÓCH miejscach, bo kompilator nie
# obsluguje referencji do przodu miedzy plikami:
#
#   1. 58_tir_bridge przed 57_ir_pipeline - 57 wolá tir_pipeline_stage() z 58.
#      Sortowanie alfabetyczne daje odwrotnie (57 przed 58) i 15 bledow
#      "undefined function" przy bootstrapie.
#   2. 60_tir przed 58_tir_bridge - 58 wolá tir_node/tir_binop/tir_clear z 60.
#      Sortowanie daje 60 PO 58, wiec trzeba je tez przestawic.
#
# Reszta plikow jest niezalezna, wiec sortowanie alfabetyczne jest dla nich
# poprawne. Zmiana kolejnosci w tym miejscu jest bezpieczna tylko dlatego, ze
# 58 i 60 nie woluja niczego z 57 ani z plikow miedzy nimi.
STRATAC_PARTS := $(filter-out compiler/src/57_ir_pipeline.core compiler/src/58_tir_bridge.core compiler/src/60_tir.core,$(STRATAC_ALL)) compiler/src/60_tir.core compiler/src/58_tir_bridge.core compiler/src/57_ir_pipeline.core
STRATAC_SRC   := build/stratac_all.core

test:
	./scripts/test.sh

# Self-hosted zero-Python bootstrap: assembles compiler/src/*.core -> build/stratac_all.core,
# strips comments/blank lines/leading indentation (keeping it well under legacy bin/stratac's
# 512 KiB source buffer), then seeds from build/stratac if present, else official bin/stratac.
# (Historical Stage 0 Python compiler is preserved in git tag `legacy-python-stage0`.)
$(STRATAC_SRC): $(STRATAC_PARTS) Makefile
	@mkdir -p build
	@LC_ALL=C awk '!/^[[:space:]]*#/ && NF>0 { sub(/^[[:space:]]+/, ""); print }' $(STRATAC_PARTS) > $(STRATAC_SRC).tmp && mv -f $(STRATAC_SRC).tmp $(STRATAC_SRC)

bootstrap: $(STRATAC_SRC)
	@mkdir -p build
	@chmod +x scripts/bootstrap_diag.sh
	@set -e; SEED=""; \
	if [ -s build/stratac ] && [ -x build/stratac ]; then SEED="./build/stratac"; \
	elif [ -s bin/linux/stratac ] && [ -x bin/linux/stratac ]; then SEED="./bin/linux/stratac"; \
	else echo "error: neither build/stratac nor bin/linux/stratac found" >&2; exit 1; fi; \
	./scripts/bootstrap_diag.sh probe $(STRATAC_SRC) "$$SEED"; \
	PREV="$$SEED"; ROUND=0; \
	while : ; do \
	  ROUND=$$((ROUND + 1)); \
	  if [ $$ROUND -gt 6 ]; then \
	    echo "error: bootstrap did not reach a fixed point after 6 stages (see build/bootstrap_logs)" >&2; exit 1; \
	  fi; \
	  ./scripts/bootstrap_diag.sh stage stage$$ROUND "$$PREV" $(STRATAC_SRC) build/stratac_n$$ROUND; \
	  if cmp -s "$$PREV" build/stratac_n$$ROUND; then \
	    echo "bootstrap: fixed point reached after $$ROUND stage(s) ($$(wc -c < build/stratac_n$$ROUND | tr -d ' ') B)"; \
	    break; \
	  fi; \
	  PREV="./build/stratac_n$$ROUND"; \
	done; \
	mv -f build/stratac_n$$ROUND build/stratac; \
	rm -f build/stratac_n1 build/stratac_n2 build/stratac_n3 build/stratac_n4 build/stratac_n5 build/stratac_n6
	@./scripts/bootstrap_diag.sh stage strata-exec   ./build/stratac tools/strata_exec.core   build/strata-exec.tmp   && mv -f build/strata-exec.tmp   build/strata-exec
	@./scripts/bootstrap_diag.sh stage strata-pack   ./build/stratac tools/strata_pack.core   build/strata-pack.tmp   && mv -f build/strata-pack.tmp   build/strata-pack
	@./scripts/bootstrap_diag.sh stage strata-doc    ./build/stratac tools/strata_doc.core    build/strata-doc.tmp    && mv -f build/strata-doc.tmp    build/strata-doc
	@./scripts/bootstrap_diag.sh stage strata-mutate ./build/stratac tools/strata_mutate.core build/strata-mutate.tmp && mv -f build/strata-mutate.tmp build/strata-mutate
	@./scripts/bootstrap_diag.sh stage strata-fetch  ./build/stratac tools/strata_fetch.core  build/strata-fetch.tmp  && mv -f build/strata-fetch.tmp  build/strata-fetch
	@./scripts/bootstrap_diag.sh stage strata-pkg    ./build/stratac tools/strata_pkg.core    build/strata-pkg.tmp    && mv -f build/strata-pkg.tmp    build/strata-pkg
	@./scripts/bootstrap_diag.sh stage strata-debug  ./build/stratac tools/strata_debug.core  build/strata-debug.tmp  && mv -f build/strata-debug.tmp  build/strata-debug
	@./scripts/bootstrap_diag.sh stage strata        ./build/stratac tools/strata_cli.core    build/strata.tmp        && mv -f build/strata.tmp        build/strata
	@./scripts/bootstrap_diag.sh stage strata-lsp    ./build/stratac tools/strata_lsp.core    build/strata-lsp.tmp    && mv -f build/strata-lsp.tmp    build/strata-lsp
	@./scripts/bootstrap_diag.sh stage strata-mcp    ./build/stratac tools/strata_mcp.core    build/strata-mcp.tmp    && mv -f build/strata-mcp.tmp    build/strata-mcp
	@./build/stratac -I tools tools/strata_core_level.core build/strata-core-level.tmp && mv -f build/strata-core-level.tmp build/strata-core-level
	@./build/stratac -I tools tools/strata_c67.core build/strata-c67.tmp && mv -f build/strata-c67.tmp build/strata-c67
	@./build/stratac -I tools tools/strata_repl.core build/strata-repl.tmp && mv -f build/strata-repl.tmp build/strata-repl
	@./build/stratac -I tools tools/strata_fmt.core build/strata-fmt.tmp && mv -f build/strata-fmt.tmp build/strata-fmt
	@./scripts/bootstrap_diag.sh clean
	@echo "Bootstrapped zero-Python native toolchain: build/strata, build/stratac, build/strata-exec, build/strata-pack, build/strata-doc, build/strata-mutate, build/strata-fetch, build/strata-pkg, build/strata-debug, build/strata-core-level, build/strata-c67, build/strata-repl, build/strata-fmt (+ adapters: strata-lsp, strata-mcp)"

# Cross-compile native Windows x86-64 (PE32+, zero-libc, zero-LLVM/MinGW) STRATA toolchain
win-toolchain: $(STRATAC_SRC) build/stratac
	@mkdir -p build/win
	@./build/stratac --windows $(STRATAC_SRC) build/win/stratac.exe
	@./build/stratac --windows -I tools tools/strata_core_level.core build/win/strata-core-level.exe
	@./build/stratac --windows -I tools tools/strata_c67.core build/win/strata-c67.exe
	@./build/stratac --windows tools/strata_doc.core build/win/strata-doc.exe
	@./build/stratac --windows tools/strata_pack.core build/win/strata-pack.exe
	@echo "Built native Windows PE32+ toolchain: build/win/{stratac,strata-core-level,strata-c67,strata-doc,strata-pack}.exe"

bench-real: bootstrap
	@chmod +x scripts/bench_real.sh
	@./scripts/bench_real.sh

bench-check: bootstrap
	@chmod +x scripts/bench_real.sh
	@./scripts/bench_real.sh --check

bench-import:
	@chmod +x scripts/bench_real.sh
	@./scripts/bench_real.sh --import $(FILE)

# Promote verified build/ binaries into the official checked-in bin/ toolchain directory.
# Guarded: bin/ is frozen between releases so a broken commit never overwrites the known-good seed.
promote: bootstrap win-toolchain test
	@if [ "$(RELEASE)" != "1" ]; then \
		echo "error: bin/ is frozen between releases — only update bin/ when cutting a release ('make promote RELEASE=1')" >&2; \
		exit 1; \
	fi
	@mkdir -p bin/linux bin/win
	@for b in $(BINS); do cp "build/$$b" "bin/linux/$$b" && chmod +x "bin/linux/$$b"; done
	@cp build/win/*.exe bin/win/
	@echo "Promoted verified release binaries into bin/linux/ and bin/win/"

repl: build/stratac build/strata-repl
	./build/strata-repl

repl-jit: build/stratac
	./build/stratac --repl

build/strata-repl: tools/strata_repl.core build/stratac
	./build/stratac -I tools tools/strata_repl.core build/strata-repl

build/stratac: $(STRATAC_PARTS)
	$(MAKE) bootstrap

build:
	@mkdir -p $(dir $(OUT))
	./strata build $(FILE) -o $(OUT)
	@echo "Built $(OUT)"

android:
	./scripts/android_build.sh $(FILE) $(OUT)

android-smoke:
	./scripts/android_build.sh examples/hello.core build/hello-android-arm64.elf

run:
	./strata run $(FILE)

xray:
	./strata xray $(FILE)

ir:
	./strata ir $(FILE)

mutate:
	./strata mutate $(FILE)

core-level: build/stratac
	./build/stratac -I tools tools/strata_core_level.core build/strata-core-level

test-core-levels: core-level
	./tests/test_core_levels.sh

c67: build/stratac
	./build/stratac -I tools tools/strata_c67.core build/strata-c67

test-c67: c67 core-level
	./tests/test_c67.sh

clean:
	rm -rf build/stratac0 build/stratac1
