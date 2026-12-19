"""Static architectural boundary tests on Python imports inside `src/strata/`.

Uses Python's `ast` module to guarantee that compiler layers never import
forbidden lower/upper modules (enforcing strict one-step lowering and
separation of ELF packaging and reference interpreter).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC_ROOT = Path(__file__).resolve().parents[2] / "src" / "strata"


def _collect_imports(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            imports.add(mod)
            for alias in node.names:
                if mod:
                    imports.add(f"{mod}.{alias.name}")
                else:
                    imports.add(alias.name)
    return imports


def _assert_no_forbidden_imports(rel_path: str, forbidden_prefixes: tuple[str, ...]) -> None:
    target = SRC_ROOT / rel_path
    assert target.exists(), f"Expected module does not exist yet: {target}"
    imported = _collect_imports(target)
    violations = [
        imp
        for imp in sorted(imported)
        if any(imp == prefix or imp.startswith(f"{prefix}.") for prefix in forbidden_prefixes)
    ]
    assert not violations, f"{rel_path} violates layer import boundaries: {violations}"


@pytest.mark.parametrize(
    ("rel_path", "forbidden"),
    [
        # Frontend only parses into Core 4 IR; never touches passes or backend
        (
            "frontend/lexer.py",
            ("strata.passes", "strata.backend", "strata.interp", "strata.xray"),
        ),
        (
            "frontend/parser.py",
            ("strata.passes", "strata.backend", "strata.interp", "strata.xray"),
        ),
        # Core 4 -> Core 3: strictly portable, no lower passes, no backend
        (
            "passes/core4_to_core3.py",
            (
                "strata.backend",
                "strata.passes.core3_to_core2",
                "strata.passes.core2_to_core1",
                "strata.passes.core1_to_core0",
                "strata.frontend",
            ),
        ),
        # Core 3 -> Core 2: strictly portable, no CPU/backend knowledge
        (
            "passes/core3_to_core2.py",
            (
                "strata.backend",
                "strata.passes.core4_to_core3",
                "strata.passes.core2_to_core1",
                "strata.passes.core1_to_core0",
                "strata.frontend",
            ),
        ),
        # Core 2 -> Core 1: produces structured assembly IR, never encodes machine bytes or ELF
        (
            "passes/core2_to_core1.py",
            (
                "strata.backend.x86_64",
                "strata.backend.elf64",
                "strata.backend.gas_oracle",
                "strata.passes.core1_to_core0",
                "strata.frontend",
            ),
        ),
        # Core 1 -> Core 0: encodes machine instructions, never packages ELF or touches frontend
        (
            "passes/core1_to_core0.py",
            (
                "strata.backend.elf64",
                "strata.frontend",
                "strata.passes.core4_to_core3",
                "strata.passes.core3_to_core2",
                "strata.passes.core2_to_core1",
            ),
        ),
        # ELF64 emitter is a separate packaging stage consuming Core 0 only
        (
            "backend/elf64.py",
            ("strata.frontend", "strata.passes", "strata.interp"),
        ),
        # Core 2 reference interpreter must be completely independent of native backend
        (
            "interp/core2_interp.py",
            ("strata.backend", "strata.passes.core2_to_core1", "strata.passes.core1_to_core0"),
        ),
    ],
)
def test_module_respects_architectural_import_boundaries(rel_path: str, forbidden: tuple[str, ...]):
    _assert_no_forbidden_imports(rel_path, forbidden)
