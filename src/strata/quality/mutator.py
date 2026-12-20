from __future__ import annotations

import copy
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from strata.backend.elf64 import emit_from_core0
from strata.frontend.modules import resolve_imports
from strata.frontend.parser import parse
from strata.passes import core1_to_core0, core2_to_core1, core3_to_core2, core4_to_core3

_CMP_MUTATIONS: dict[str, str] = {
    "==": "!=",
    "!=": "==",
    "<": "<=",
    "<=": "<",
    ">": ">=",
    ">=": ">",
}

_BIN_MUTATIONS: dict[str, str] = {
    "+": "-",
    "-": "+",
    "*": "/",
    "/": "*",
}

_LOGIC_MUTATIONS: dict[str, str] = {
    "and": "or",
    "or": "and",
}


@dataclass(frozen=True)
class MutantSite:
    mutant_id: int
    function: str
    path: tuple[Any, ...]
    field: str
    kind: str
    original: Any
    mutated: Any
    line: int
    column: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.mutant_id,
            "function": self.function,
            "line": self.line,
            "column": self.column,
            "kind": self.kind,
            "original": str(self.original),
            "mutated": str(self.mutated),
        }


def _collect_sites(
    node: Any,
    fn_name: str,
    path: tuple[Any, ...],
    out: list[MutantSite],
) -> None:
    if isinstance(node, list):
        for idx, item in enumerate(node):
            _collect_sites(item, fn_name, (*path, idx), out)
        return
    if not isinstance(node, dict):
        return

    kind = node.get("node")
    span = node.get("span") or {}
    line = int(span.get("line", 0))
    col = int(span.get("col", 0))

    if kind == "CmpOp" and node.get("op") in _CMP_MUTATIONS:
        orig = node["op"]
        out.append(MutantSite(len(out) + 1, fn_name, path, "op", "CmpOp", orig, _CMP_MUTATIONS[orig], line, col))
    elif kind == "BinOp" and node.get("op") in _BIN_MUTATIONS:
        orig = node["op"]
        out.append(MutantSite(len(out) + 1, fn_name, path, "op", "BinOp", orig, _BIN_MUTATIONS[orig], line, col))
    elif kind == "LogicOp" and node.get("op") in _LOGIC_MUTATIONS:
        orig = node["op"]
        out.append(MutantSite(len(out) + 1, fn_name, path, "op", "LogicOp", orig, _LOGIC_MUTATIONS[orig], line, col))

    for key, val in node.items():
        if key in ("span", "tags", "layer"):
            continue
        if isinstance(val, (dict, list)):
            _collect_sites(val, fn_name, (*path, key), out)


def _apply_mutation(ast: dict[str, Any], site: MutantSite) -> dict[str, Any]:
    mutated = copy.deepcopy(ast)
    cur: Any = mutated
    for step in site.path:
        cur = cur[step]
    cur[site.field] = site.mutated
    return mutated


def _compile_and_run_tests_memfd(c4_ast: dict[str, Any], *, base_dir: Path | None, timeout_s: float = 2.0) -> str:
    """Compile a Core 4 AST in test_mode and run it in RAM via memfd_create.

    Returns one of: 'passed', 'killed', 'timeout', 'compile_error'.
    """
    try:
        resolved = resolve_imports(c4_ast, base_dir=base_dir)
        c3 = core4_to_core3.lower(resolved, test_mode=True)
        c2 = core3_to_core2.lower(c3)
        c1 = core2_to_core1.lower(c2)
        c0 = core1_to_core0.lower(c1)
        elf = emit_from_core0(c0)
    except Exception:
        return "compile_error"

    fd = os.memfd_create("strata_mut", os.MFD_CLOEXEC)
    try:
        view = memoryview(elf)
        written = 0
        while written < len(elf):
            n = os.write(fd, view[written:])
            if n <= 0:
                return "compile_error"
            written += n
        try:
            cp = subprocess.run(
                [f"/proc/self/fd/{fd}"],
                capture_output=True,
                timeout=timeout_s,
                check=False,
                pass_fds=(fd,),
            )
            return "passed" if cp.returncode == 0 else "killed"
        except subprocess.TimeoutExpired:
            return "timeout"
    finally:
        os.close(fd)


def run_mutation_testing(
    source: str,
    filename: str,
    *,
    base_dir: Path | None = None,
    max_mutants: int = 50,
    timeout_s: float = 2.0,
) -> dict[str, Any]:
    """Run built-in AST mutation testing against a `.core` file's native `test "..."` suite."""
    c4 = parse(source, filename=filename)
    has_tests = any(s.get("node") == "TestDecl" for s in c4.get("body", [])) or bool(c4.get("tests"))
    if not has_tests:
        raise ValueError(f"No native `test \"...\"` blocks found in {filename}")

    baseline = _compile_and_run_tests_memfd(c4, base_dir=base_dir, timeout_s=max(timeout_s, 5.0))
    if baseline != "passed":
        raise ValueError(f"Baseline tests failed before mutation testing ({baseline})")

    sites: list[MutantSite] = []
    for idx, fn in enumerate(c4.get("functions", [])):
        if fn.get("node") == "FnDef":
            _collect_sites(fn.get("body", []), fn["name"], ("functions", idx, "body"), sites)

    selected = sites[:max_mutants]
    killed = 0
    timeouts = 0
    compile_errors = 0
    survivors: list[dict[str, Any]] = []

    for site in selected:
        mut_ast = _apply_mutation(c4, site)
        outcome = _compile_and_run_tests_memfd(mut_ast, base_dir=base_dir, timeout_s=timeout_s)
        if outcome == "killed":
            killed += 1
        elif outcome == "timeout":
            killed += 1
            timeouts += 1
        elif outcome == "compile_error":
            compile_errors += 1
        else:
            survivors.append(site.to_dict())

    tested = len(selected) - compile_errors
    score = round((killed / tested) * 100.0, 2) if tested > 0 else 100.0
    return {
        "file": filename,
        "total_sites_found": len(sites),
        "mutants_tested": tested,
        "killed": killed,
        "survived": len(survivors),
        "timeouts": timeouts,
        "compile_errors": compile_errors,
        "mutation_score": score,
        "survivors": survivors,
    }


def run_annotated_mutations(
    source: str,
    filename: str,
    *,
    base_dir: Path | None = None,
    timeout_s: float = 2.0,
) -> list[dict[str, Any]]:
    """Run language-level `@mutate` / `@mutate(N)` contracts automatically during `strata test`.

    Returns a list of per-function mutation contract results (empty if no function has `@mutate`).
    """
    c4 = parse(source, filename=filename)
    annotated = [
        (idx, fn)
        for idx, fn in enumerate(c4.get("functions", []))
        if fn.get("node") == "FnDef" and fn.get("mutate_min_score") is not None
    ]
    if not annotated:
        return []

    results: list[dict[str, Any]] = []
    for idx, fn in annotated:
        fn_name = fn["name"]
        min_score = int(fn["mutate_min_score"])
        sites: list[MutantSite] = []
        _collect_sites(fn.get("body", []), fn_name, ("functions", idx, "body"), sites)
        killed = 0
        timeouts = 0
        compile_errors = 0
        survivors: list[dict[str, Any]] = []
        for site in sites:
            mut_ast = _apply_mutation(c4, site)
            outcome = _compile_and_run_tests_memfd(mut_ast, base_dir=base_dir, timeout_s=timeout_s)
            if outcome == "killed":
                killed += 1
            elif outcome == "timeout":
                killed += 1
                timeouts += 1
            elif outcome == "compile_error":
                compile_errors += 1
            else:
                survivors.append(site.to_dict())
        tested = len(sites) - compile_errors
        score = round((killed / tested) * 100.0, 2) if tested > 0 else 100.0
        results.append(
            {
                "function": fn_name,
                "min_score": min_score,
                "mutants_tested": tested,
                "killed": killed,
                "timeouts": timeouts,
                "survived": len(survivors),
                "mutation_score": score,
                "passed": score >= min_score,
                "survivors": survivors,
            }
        )
    return results
