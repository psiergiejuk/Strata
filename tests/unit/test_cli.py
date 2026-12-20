from __future__ import annotations

import subprocess
from pathlib import Path

from strata.cli import main


def test_cli_build_defaults_output_path_and_executes(tmp_path: Path):
    src = tmp_path / "hello.core"
    src.write_text("exit(42)\n", encoding="utf-8")

    rc = main(["build", str(src)])
    assert rc == 0

    exe = tmp_path / "hello"
    assert exe.exists()
    proc = subprocess.run([str(exe)], capture_output=True, check=False)
    assert proc.returncode == 42


def test_cli_formats_pretty_diagnostics_without_traceback(tmp_path: Path, capsys):
    src = tmp_path / "bad.core"
    src.write_text("exit(missing)\n", encoding="utf-8")

    rc = main(["build", str(src)])
    assert rc == 1
    err = capsys.readouterr().err
    assert "error[core4] bad.core:1:6:" in err
    assert "exit(missing)" in err
    assert "^" in err
    assert "Traceback" not in err


def test_cli_version_flag(capsys):
    import pytest
    from strata import __version__

    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out
