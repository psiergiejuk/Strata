.PHONY: test build run xray ir mutate clean

FILE ?= examples/exit42.core
OUT  ?= build/$(basename $(notdir $(FILE)))

test:
	pytest -v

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
