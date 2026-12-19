from __future__ import annotations

from datetime import datetime, timezone

import pytest

from strata.backend.elf64 import emit_from_core0
from strata.backend.gas_oracle import assemble_text_bytes, core1_to_gas
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_std_time_unix_monotonic_and_sleep(run_elf):
    src = (
        "import std.time\n"
        "u = time.unix()\n"
        "t0 = time.monotonic_ms()\n"
        "time.sleep_ms(15)\n"
        "t1 = time.monotonic_ms()\n"
        "elapsed = t1 - t0\n"
        "print(u)\n"
        "print(elapsed)\n"
        "if u > 1700000000 and elapsed >= 10 {\n"
        "  exit(42)\n"
        "}\n"
        "exit(1)\n"
    )
    layers = compile_all_layers(src, filename="time_test.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="time_test")
    assert proc.returncode == 42
    lines = proc.stdout.decode().strip().splitlines()
    assert int(lines[0]) > 1_700_000_000
    assert int(lines[1]) >= 10

    # Byte-for-byte match against GNU as oracle
    custom = b"".join(bytes.fromhex(i["bytes"]) for i in layers["core0"]["instructions"])
    assert custom == assemble_text_bytes(core1_to_gas(layers["core1"]))


@pytest.mark.parametrize(
    "ts",
    [
        0,           # 1970-01-01 00:00:00 (Thu -> weekday 3)
        951782400,   # 2000-02-29 00:00:00 (leap day)
        1709164800,  # 2024-02-29 00:00:00 (leap day)
        1797705131,  # 2026-12-19 18:32:11
        1893456000,  # 2030-01-01 00:00:00
    ],
)
def test_std_datetime_matches_python_utc_exact(run_elf, ts: int):
    expected = datetime.fromtimestamp(ts, timezone.utc)
    src = (
        "import std.datetime\n"
        f"ts = {ts}\n"
        "y = datetime.year(ts)\n"
        "m = datetime.month(ts)\n"
        "d = datetime.day(ts)\n"
        "hh = datetime.hour(ts)\n"
        "mm = datetime.minute(ts)\n"
        "ss = datetime.second(ts)\n"
        "wd = datetime.weekday(ts)\n"
        "rt = datetime.to_unix(y, m, d, hh, mm, ss)\n"
        "print(y)\n"
        "print(m)\n"
        "print(d)\n"
        "print(hh)\n"
        "print(mm)\n"
        "print(ss)\n"
        "print(wd)\n"
        "print(rt)\n"
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="dt_test.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="dt_test")

    expected_lines = [
        str(expected.year),
        str(expected.month),
        str(expected.day),
        str(expected.hour),
        str(expected.minute),
        str(expected.second),
        str(expected.weekday()),
        str(ts),
    ]
    assert proc.returncode == interp_rc == 0
    assert proc.stdout.decode().strip().splitlines() == expected_lines
    assert interp_out.strip().splitlines() == expected_lines
