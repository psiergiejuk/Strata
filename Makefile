.PHONY: test build run xray ir mutate bootstrap promote repl clean

FILE ?= examples/exit42.core
OUT  ?= build/$(basename $(notdir $(FILE)))
BINS := strata stratac strata-exec strata-pack strata-doc strata-mutate strata-fetch strata-debug

test:
	./scripts/test.sh

# Self-hosted zero-Python bootstrap: uses build/stratac if present, else official seed bin/stratac.
# (Historical Stage 0 Python compiler is preserved in git tag `legacy-python-stage0`.)
bootstrap:
	@mkdir -p build
	@SEED=""; \
	if [ -x build/stratac ]; then SEED="./build/stratac"; \
	elif [ -x bin/stratac ]; then SEED="./bin/stratac"; \
	else echo "error: neither build/stratac nor bin/stratac found" >&2; exit 1; fi; \
	echo "Seeding from $$SEED"; \
	"$$SEED" compiler/stratac.core build/stratac1
	./build/stratac1 compiler/stratac.core build/stratac
	cmp build/stratac1 build/stratac
	rm -f build/stratac1
	./build/stratac tools/strata_exec.core build/strata-exec
	./build/stratac tools/strata_pack.core build/strata-pack
	./build/stratac tools/strata_doc.core build/strata-doc
	./build/stratac tools/strata_mutate.core build/strata-mutate
	./build/stratac tools/strata_fetch.core build/strata-fetch
	./build/stratac tools/strata_debug.core build/strata-debug
	./build/stratac tools/strata_cli.core build/strata
	@echo "Bootstrapped zero-Python native toolchain: build/strata, build/stratac, build/strata-exec, build/strata-pack, build/strata-doc, build/strata-mutate, build/strata-fetch, build/strata-debug"

# Promote verified build/ binaries into the official checked-in bin/ toolchain directory.
promote: bootstrap test
	@mkdir -p bin
	@for b in $(BINS); do cp "build/$$b" "bin/$$b" && chmod +x "bin/$$b"; done
	@echo "Promoted 8 verified native binaries into bin/"

repl: build/stratac
	./build/stratac --repl

build/stratac: compiler/stratac.core
	$(MAKE) bootstrap

build:
	@mkdir -p $(dir $(OUT))
	./strata build $(FILE) -o $(OUT)
	@echo "Built $(OUT)"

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
