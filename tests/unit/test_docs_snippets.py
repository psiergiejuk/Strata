"""Verify documentation STRATA code blocks and SKILL.md capability parity."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from strata.pipeline import compile_all_layers

REPO_ROOT = Path(__file__).resolve().parents[2]
DOC_FILES = (
    REPO_ROOT / "docs" / "TUTORIAL.md",
    REPO_ROOT / "skills" / "strata" / "SKILL.md",
)


def _extract_strata_blocks() -> list[tuple[str, int, str]]:
    items: list[tuple[str, int, str]] = []
    for path in DOC_FILES:
        rel = path.relative_to(REPO_ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        for idx, match in enumerate(re.finditer(r"```strata\n(.*?)```", text, re.S), 1):
            items.append((rel, idx, match.group(1)))
    return items


@pytest.mark.parametrize(
    ("doc_path", "block_idx", "code"),
    _extract_strata_blocks(),
    ids=[f"{p}#block{i}" for p, i, _ in _extract_strata_blocks()],
)
def test_doc_strata_snippet_typechecks(doc_path: str, block_idx: int, code: str):
    layers = compile_all_layers(code, filename=f"{doc_path}#block{block_idx}.core", base_dir=REPO_ROOT)
    assert "core0" in layers


def test_skill_md_does_not_contradict_features_manifest():
    proc = subprocess.run(
        [sys.executable, "-m", "strata.cli", "features"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")},
    )
    features = json.loads(proc.stdout)["features"]
    skill_text = (REPO_ROOT / "skills" / "strata" / "SKILL.md").read_text(encoding="utf-8")
    unsupported_lines = [ln for ln in skill_text.splitlines() if "Not yet supported" in ln]
    assert unsupported_lines, "SKILL.md should document unsupported features"
    unsupported = unsupported_lines[0]
    if features.get("option_type"):
        assert "Option<T>" not in unsupported
    if features.get("generics") is False:
        assert "generics" in unsupported
    if features.get("tuples") is False:
        assert "tuples" in unsupported
    if features.get("closures") is False:
        assert "closures" in unsupported
    if features.get("async_await") is False:
        assert "async" in unsupported
