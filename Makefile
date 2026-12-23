.PHONY: test build android android-smoke esp32 esp32-smoke run xray ir mutate bootstrap promote repl clean

FILE ?= examples/exit42.core
OUT  ?= build/$(basename $(notdir $(FILE)))
BINS := strata stratac strata-exec strata-pack strata-doc strata-mutate strata-fetch strata-debug strata-pkg strata-esp32
STRATAC_PARTS := $(sort $(wildcard compiler/src/*.core))
STRATAC_SRC   := build/stratac_all.core

test:
	./scripts/test.sh

# Self-hosted zero-Python bootstrap: assembles compiler/src/*.core -> build/stratac_all.core,
# then seeds from build/stratac if present, else official seed bin/stratac.
# (Historical Stage 0 Python compiler is preserved in git tag `legacy-python-stage0`.)
$(STRATAC_SRC): $(STRATAC_PARTS)
	@mkdir -p build
	@LC_ALL=C awk '!/^[[:space:]]*#/ && NF>0' $(STRATAC_PARTS) > $(STRATAC_SRC).tmp && mv -f $(STRATAC_SRC).tmp $(STRATAC_SRC)

bootstrap: $(STRATAC_SRC)
	@mkdir -p build
	@SEED=""; \
	if [ -s build/stratac ] && [ -x build/stratac ]; then SEED="./build/stratac"; \
	elif [ -s bin/stratac ] && [ -x bin/stratac ]; then SEED="./bin/stratac"; \
	else echo "error: neither build/stratac nor bin/stratac found" >&2; exit 1; fi; \
	echo "Seeding from $$SEED"; \
	"$$SEED" $(STRATAC_SRC) build/stratac0
	./build/stratac0 $(STRATAC_SRC) build/stratac1
	./build/stratac1 $(STRATAC_SRC) build/stratac.tmp
	cmp build/stratac1 build/stratac.tmp
	mv -f build/stratac.tmp build/stratac
	rm -f build/stratac0 build/stratac1
	./build/stratac tools/strata_exec.core build/strata-exec.tmp && mv -f build/strata-exec.tmp build/strata-exec
	./build/stratac tools/strata_pack.core build/strata-pack.tmp && mv -f build/strata-pack.tmp build/strata-pack
	./build/stratac tools/strata_doc.core build/strata-doc.tmp && mv -f build/strata-doc.tmp build/strata-doc
	./build/stratac tools/strata_mutate.core build/strata-mutate.tmp && mv -f build/strata-mutate.tmp build/strata-mutate
	./build/stratac tools/strata_fetch.core build/strata-fetch.tmp && mv -f build/strata-fetch.tmp build/strata-fetch
	./build/stratac tools/strata_pkg.core build/strata-pkg.tmp && mv -f build/strata-pkg.tmp build/strata-pkg
	./build/stratac tools/strata_debug.core build/strata-debug.tmp && mv -f build/strata-debug.tmp build/strata-debug
	./build/stratac tools/strata_esp32.core build/strata-esp32.tmp && mv -f build/strata-esp32.tmp build/strata-esp32
	./build/stratac tools/strata_cli.core build/strata.tmp && mv -f build/strata.tmp build/strata
	./build/stratac tools/strata_lsp.core build/strata-lsp.tmp && mv -f build/strata-lsp.tmp build/strata-lsp
	./build/stratac tools/strata_mcp.core build/strata-mcp.tmp && mv -f build/strata-mcp.tmp build/strata-mcp
	@echo "Bootstrapped zero-Python native toolchain: build/strata, build/stratac, build/strata-exec, build/strata-pack, build/strata-doc, build/strata-mutate, build/strata-fetch, build/strata-pkg, build/strata-debug, build/strata-esp32 (+ adapters: strata-lsp, strata-mcp)"

# Promote verified build/ binaries into the official checked-in bin/ toolchain directory.
# Guarded: bin/ is frozen between releases so a broken commit never overwrites the known-good seed.
promote: bootstrap test
	@if [ "$(RELEASE)" != "1" ]; then \
		echo "error: bin/ is frozen between releases — only update bin/ when cutting a release ('make promote RELEASE=1')" >&2; \
		exit 1; \
	fi
	@mkdir -p bin
	@for b in $(BINS); do cp "build/$$b" "bin/$$b" && chmod +x "bin/$$b"; done
	@echo "Promoted 9 verified release binaries into bin/"

repl: build/stratac
	./build/stratac --repl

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

esp32:
	./scripts/esp32_build.sh transpile $(FILE) $(OUT) $(CHIP)

esp32-smoke:
	./scripts/esp32_build.sh host-test examples/esp32/blink_sensor/app.core esp32c3

run:
	./strata run $(FILE)

xray:
	./strata xray $(FILE)

ir:
	./strata ir $(FILE)

mutate:
	./strata mutate $(FILE)

clean:
	rm -rf build/stratac0 build/stratac1
