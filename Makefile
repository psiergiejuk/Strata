.PHONY: test build run xray ir mutate bootstrap repl clean

FILE ?= examples/exit42.core
OUT  ?= build/$(basename $(notdir $(FILE)))

test:
	pytest -v

bootstrap:
	@mkdir -p build
	./strata build compiler/stratac.core -o build/stratac0
	./build/stratac0 compiler/stratac.core build/stratac1
	./build/stratac1 compiler/stratac.core build/stratac
	cmp build/stratac1 build/stratac
	rm -f build/stratac0 build/stratac1
	./build/stratac tools/strata_exec.core build/strata-exec
	./build/stratac tools/strata_pack.core build/strata-pack
	./build/stratac tools/strata_doc.core build/strata-doc
	./build/stratac tools/strata_mutate.core build/strata-mutate
	./build/stratac tools/strata_fetch.core build/strata-fetch
	./build/stratac tools/strata_cli.core build/strata
	@echo "Bootstrapped zero-Python native toolchain: build/strata, build/stratac, build/strata-exec, build/strata-pack, build/strata-doc, build/strata-mutate, build/strata-fetch"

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
	./strata xray $(FILE) --all

ir:
	./strata ir $(FILE)

mutate:
	mutmut run "strata.passes.*"

clean:
	rm -rf build mutants .pytest_cache
