from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Callable

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "differential"))


@pytest.fixture
def run_elf(tmp_path: Path) -> Callable[[bytes, str], subprocess.CompletedProcess[bytes]]:
    """Write an ELF64 binary to a temp file, chmod +x, execute it, and return CompletedProcess."""

    def _run(elf_bytes: bytes, name: str = "prog") -> subprocess.CompletedProcess[bytes]:
        exe_path = tmp_path / name
        exe_path.write_bytes(elf_bytes)
        exe_path.chmod(exe_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return subprocess.run(
            [os.fspath(exe_path)],
            capture_output=True,
            check=False,
            timeout=5,
        )

    return _run


@pytest.fixture
def sample_core4_exit42() -> dict:
    """Canonical synthetic Core 4 JSON IR for `exit(42)`."""
    return {
        "node": "Program",
        "layer": "core4",
        "span": {"file": "main.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "ExitStmt",
                "layer": "core4",
                "span": {"file": "main.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "code": {
                    "node": "IntLit",
                    "layer": "core4",
                    "type": "i64",
                    "value": 42,
                    "span": {"file": "main.core", "line": 1, "col": 6},
                    "tags": [],
                },
            }
        ],
    }


@pytest.fixture
def sample_core3_exit42() -> dict:
    """Canonical synthetic Core 3 JSON IR for `exit(42)`."""
    return {
        "node": "Program",
        "layer": "core3",
        "span": {"file": "main.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "ExitStmt",
                "layer": "core3",
                "span": {"file": "main.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "code": {
                    "node": "IntLit",
                    "layer": "core3",
                    "type": "i64",
                    "value": 42,
                    "span": {"file": "main.core", "line": 1, "col": 6},
                    "tags": [],
                },
            }
        ],
    }


@pytest.fixture
def sample_core2_exit42() -> dict:
    """Canonical synthetic Core 2 JSON IR for `exit(42)`."""
    return {
        "node": "Program",
        "layer": "core2",
        "span": {"file": "main.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "SysExit",
                "layer": "core2",
                "span": {"file": "main.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "code": {
                    "node": "IntConst",
                    "layer": "core2",
                    "type": "i64",
                    "value": 42,
                    "span": {"file": "main.core", "line": 1, "col": 6},
                    "tags": [],
                },
            }
        ],
    }


@pytest.fixture
def sample_core1_exit42() -> dict:
    """Canonical synthetic Core 1 JSON IR for `exit(42)` on x86_64."""
    return {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": {"file": "main.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "instructions": [
            {
                "node": "MovImm",
                "layer": "core1",
                "dst": "rax",
                "value": 60,
                "span": {"file": "main.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
            },
            {
                "node": "MovImm",
                "layer": "core1",
                "dst": "rdi",
                "value": 42,
                "span": {"file": "main.core", "line": 1, "col": 6},
                "tags": ["@no_alloc"],
            },
            {
                "node": "Syscall",
                "layer": "core1",
                "span": {"file": "main.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
            },
        ],
    }
