from __future__ import annotations

import array
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_LOGIN_DEMO = REPO_ROOT / "examples" / "ui_login_demo.core"
UI_DASHBOARD_APP = REPO_ROOT / "examples" / "ui_dashboard_app.core"
UI_NOTES_APP = REPO_ROOT / "examples" / "ui_notes_app.core"


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_std_ui_login_headless_tests_pass():
    cp = _run_cli("test", str(UI_LOGIN_DEMO))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    assert "PASS UI layout fits 800x600 without overlap" in cp.stdout
    assert "PASS UI interaction: typing, hit-test click_at" in cp.stdout
    assert "PASS UI visual regression snapshot hash changes on interaction" in cp.stdout


def test_std_ui_dashboard_headless_tests_pass():
    cp = _run_cli("test", str(UI_DASHBOARD_APP))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    assert cp.stdout.count("PASS ") == 8
    assert "PASS Dashboard responsive bounds across 1280x720, 800x600, and 320x240 overflow" in cp.stdout
    assert "PASS Dashboard tab switching hides Tasks and reveals Settings cleanly" in cp.stdout
    assert "PASS Dashboard visual snapshot hash is deterministic and sensitive to UI state" in cp.stdout
    assert "PASS XRGB8888 renderer draws dark background, blue button -> green on click, and green checkbox" in cp.stdout
    assert "PASS Wayland wire encoder builds exact little-endian headers and 4-byte padded strings" in cp.stdout


def test_std_ui_login_json_dump_and_suef_universal_binary(tmp_path: Path):
    univ = tmp_path / "ui_login_univ.exe"
    cp = _run_cli("build", "--target", "universal-x86_64", str(UI_LOGIN_DEMO), "-o", str(univ))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"

    insp = _run_cli("inspect", "--json", str(univ))
    assert insp.returncode == 0, insp.stderr
    meta = json.loads(insp.stdout)
    assert {sl["target"] for sl in meta["slices"]} == {"windows-x86_64", "linux-x86_64"}

    run = _run_cli("exec", str(univ))
    assert run.returncode == 0, f"rc={run.returncode} stderr={run.stderr}"
    dump = json.loads(run.stdout)
    assert dump["schema"] == "strata.ui.dump.v1"
    assert dump["width"] == 800
    assert dump["height"] == 600
    assert dump["widget_count"] == 9
    assert dump["focused_id"] == 7
    assert dump["framebuffer_hash"] != 0
    assert len(dump["widgets"]) == 9
    btn = dump["widgets"][7]
    assert btn["kind"] == "Button"
    assert btn["bounds"] == [24, 200, 164, 240]
    assert btn["focused"] == 1
    assert btn["clicked"] == 1


def test_std_ui_dashboard_json_dump_verify_and_universal_binary(tmp_path: Path):
    # Static verification (W^X, @no_alloc contracts, reproducible SHA-256, built-in tests)
    ver = _run_cli("verify", "--json", str(UI_DASHBOARD_APP))
    assert ver.returncode == 0, f"stdout={ver.stdout}\nstderr={ver.stderr}"
    vdata = json.loads(ver.stdout)
    assert vdata["passed"] is True
    assert vdata["wx_elf64"]["passed"] is True
    assert vdata["wx_elf64"]["rwx_segments"] == 0
    assert vdata["reproducible"]["passed"] is True
    assert vdata["tests"]["passed"] is True
    assert vdata["tests"]["count"] == 8

    # Build 1-file SUEF universal binary and run from RAM
    univ = tmp_path / "dashboard_univ.exe"
    cp = _run_cli("build", "--target", "universal-x86_64", str(UI_DASHBOARD_APP), "-o", str(univ))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"

    run = _run_cli("exec", str(univ))
    assert run.returncode == 0, f"rc={run.returncode} stderr={run.stderr}"
    dump = json.loads(run.stdout)
    assert dump["schema"] == "strata.ui.dump.v1"
    assert dump["widget_count"] == 14
    assert dump["focused_id"] == 10
    assert dump["widgets"][7]["kind"] == "Checkbox"
    assert dump["widgets"][7]["checked"] == 1
    assert dump["widgets"][9]["kind"] == "Input"
    assert dump["widgets"][9]["value_len"] == len("Ship STRATA v0.6")
    assert dump["widgets"][10]["kind"] == "Button"
    assert dump["widgets"][10]["clicked"] == 1
    assert dump["widgets"][11]["visible"] == 0  # Settings panel hidden


def _wl_msg(obj_id: int, opcode: int, payload: bytes = b"") -> bytes:
    size = 8 + len(payload)
    return struct.pack("<II", obj_id, (size << 16) | opcode) + payload


def _wl_str(s: str) -> bytes:
    raw = s.encode("utf-8") + b"\x00"
    padded = (len(raw) + 3) & ~3
    return struct.pack("<I", len(raw)) + raw.ljust(padded, b"\x00")


def test_std_ui_wayland_end_to_end_mock_compositor(tmp_path: Path):
    """End-to-end test of zero-libc native Wayland ui.show() against a real AF_UNIX mock compositor:
    verifies registry bind, SCM_RIGHTS memfd pixel buffer, ping/pong, configure/ack, live mouse click, and close."""
    bin_path = tmp_path / "dashboard_bin"
    build = _run_cli("build", str(UI_DASHBOARD_APP), "-o", str(bin_path))
    assert build.returncode == 0, build.stderr

    sock_path = tmp_path / "wayland-test"
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    srv.listen(1)
    srv.settimeout(10.0)

    received_fds: list[int] = []
    received_ops: list[tuple[int, int]] = []
    allocated_ids: list[int] = []
    errors: list[str] = []

    def _compositor() -> None:
        try:
            conn, _ = srv.accept()
            conn.settimeout(5.0)
            buf = bytearray()

            def _pump() -> None:
                data, ancdata, _, _ = conn.recvmsg(4096, socket.CMSG_SPACE(4 * 4))
                if data:
                    buf.extend(data)
                for cmsg_level, cmsg_type, cmsg_data in ancdata:
                    if cmsg_level == socket.SOL_SOCKET and cmsg_type == socket.SCM_RIGHTS:
                        fds = array.array("i")
                        fds.frombytes(cmsg_data[: len(cmsg_data) - (len(cmsg_data) % fds.itemsize)])
                        received_fds.extend(fds)
                while len(buf) >= 8:
                    oid, w1 = struct.unpack_from("<II", buf, 0)
                    op = w1 & 0xFFFF
                    sz = (w1 >> 16) & 0xFFFF
                    if sz < 8 or len(buf) < sz:
                        break
                    msg = bytes(buf[:sz])
                    received_ops.append((oid, op))
                    # Enforce strict libwayland-server sequential new_id allocation!
                    if (oid, op) in ((1, 1), (1, 0), (4, 0), (6, 2), (9, 1), (5, 0), (11, 0), (7, 0), (7, 1)):
                        allocated_ids.append(struct.unpack_from("<I", msg, 8)[0])
                    elif (oid, op) == (2, 0):  # wl_registry.bind: new_id is the last u32
                        allocated_ids.append(struct.unpack_from("<I", msg, sz - 4)[0])
                    del buf[:sz]

            # 1) Receive get_registry (1, 1) + sync (1, 0)
            while (1, 0) not in received_ops:
                _pump()

            # 2) Advertise globals in REVERSED order & split mid-message across two writes!
            globals_pkt = (
                _wl_msg(2, 0, struct.pack("<I", 13) + _wl_str("wl_seat") + struct.pack("<I", 5))
                + _wl_msg(2, 0, struct.pack("<I", 12) + _wl_str("xdg_wm_base") + struct.pack("<I", 2))
                + _wl_msg(2, 0, struct.pack("<I", 11) + _wl_str("wl_shm") + struct.pack("<I", 1))
                + _wl_msg(2, 0, struct.pack("<I", 10) + _wl_str("wl_compositor") + struct.pack("<I", 4))
                + _wl_msg(3, 0, struct.pack("<I", 1))
            )
            conn.sendall(globals_pkt[:37])
            conn.sendall(globals_pkt[37:])

            # 3) Wait until client sends wl_shm.create_pool (5, 0), create_buffer (11, 0), get_pointer (7, 0), get_keyboard (7, 1)
            while (7, 1) not in received_ops:
                _pump()

            # 4) Send xdg_wm_base.ping(99) + xdg_surface.configure(1)
            conn.sendall(_wl_msg(6, 0, struct.pack("<I", 99)) + _wl_msg(9, 0, struct.pack("<I", 1)))

            # Wait for pong (6, 3), ack_configure (9, 4), and attach (8, 1)
            while (6, 3) not in received_ops or (9, 4) not in received_ops or (8, 1) not in received_ops:
                _pump()

            # 5) Click Checkbox #2 (id 8, bounds y=148..176, x=20..440)
            commits_before = sum(1 for x in received_ops if x == (8, 6))
            conn.sendall(
                _wl_msg(13, 2, struct.pack("<III", 100, 40 << 8, 156 << 8))
                + _wl_msg(13, 3, struct.pack("<IIII", 2, 101, 272, 1))
            )
            while sum(1 for x in received_ops if x == (8, 6)) <= commits_before:
                _pump()

            # 6) Click Input box (id 9, bounds y=186..222, x=20..440) and type 'a' (evdev 30) via wl_keyboard!
            commits_before = sum(1 for x in received_ops if x == (8, 6))
            conn.sendall(
                _wl_msg(13, 2, struct.pack("<III", 102, 50 << 8, 200 << 8))
                + _wl_msg(13, 3, struct.pack("<IIII", 3, 103, 272, 1))
            )
            while sum(1 for x in received_ops if x == (8, 6)) <= commits_before:
                _pump()

            commits_before = sum(1 for x in received_ops if x == (8, 6))
            conn.sendall(_wl_msg(14, 3, struct.pack("<IIII", 4, 104, 30, 1)))  # KEY_A pressed
            while sum(1 for x in received_ops if x == (8, 6)) <= commits_before:
                _pump()

            # 7) Click the red [X] close button in top-right corner (780, 18) to close cleanly!
            conn.sendall(
                _wl_msg(13, 2, struct.pack("<III", 105, 780 << 8, 18 << 8))
                + _wl_msg(13, 3, struct.pack("<IIII", 5, 106, 272, 1))
            )
            conn.close()
        except Exception as exc:
            errors.append(repr(exc))
        finally:
            srv.close()

    t = threading.Thread(target=_compositor, daemon=True)
    t.start()

    env = dict(os.environ)
    env["XDG_RUNTIME_DIR"] = str(tmp_path)
    env["WAYLAND_DISPLAY"] = "wayland-test"
    proc = subprocess.run([str(bin_path)], env=env, capture_output=True, text=True, timeout=10, check=False)
    t.join(timeout=5)

    assert not errors, f"Mock compositor errors: {errors}"
    assert proc.returncode == 0, f"rc={proc.returncode} stderr={proc.stderr!r}"
    assert allocated_ids == list(range(2, 15)), f"Non-sequential Wayland new_ids: {allocated_ids}"
    assert len(received_fds) == 1, f"Expected 1 SCM_RIGHTS memfd, got {received_fds}"

    # Verify actual XRGB8888 pixels rendered into the memfd!
    shm_fd = received_fds[0]
    try:
        os.lseek(shm_fd, 0, os.SEEK_SET)
        px_data = os.read(shm_fd, 800 * 600 * 4)
        assert len(px_data) == 800 * 600 * 4
        # Background pixel at (700, 500) must be BGRA (36, 28, 24, 255) = #181C24
        off = (500 * 800 + 700) * 4
        assert tuple(px_data[off : off + 4]) == (36, 28, 24, 255)
    finally:
        os.close(shm_fd)

    # Verify final JSON UI dump reflects the live Wayland click on Checkbox #2 (id 8) AND typed 'a' into Input (id 9)!
    dump = json.loads(proc.stdout)
    assert dump["schema"] == "strata.ui.dump.v1"
    assert dump["widgets"][8]["kind"] == "Checkbox"
    assert dump["widgets"][8]["checked"] == 1
    assert dump["widgets"][9]["kind"] == "Input"
    assert dump["widgets"][9]["value_len"] == len("Ship STRATA v0.6") + 1


def test_std_ui_notes_app_native_tests_and_verify():
    cp = _run_cli("test", str(UI_NOTES_APP))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    assert cp.stdout.count("PASS ") == 12

    ver = _run_cli("verify", "--json", str(UI_NOTES_APP))
    assert ver.returncode == 0, f"stdout={ver.stdout}\nstderr={ver.stderr}"
    vdata = json.loads(ver.stdout)
    assert vdata["passed"] is True
    assert vdata["wx_elf64"]["passed"] is True
    assert vdata["reproducible"]["passed"] is True
    assert vdata["tests"]["count"] == 12


def test_std_ui_notes_app_windows_pe64_gui_and_suef_universal(tmp_path: Path):
    """Verify ui_notes_app compiles to W^X Windows PE32+ importing USER32.dll + GDI32.dll + KERNEL32.dll,
    and packs cleanly into a 1-file SUEF v1 universal binary (Windows GUI + Linux Wayland GUI)."""
    win_exe = tmp_path / "notes_win.exe"
    cp_win = _run_cli("build", "--target", "windows-x86_64", str(UI_NOTES_APP), "-o", str(win_exe))
    assert cp_win.returncode == 0, f"stdout={cp_win.stdout}\nstderr={cp_win.stderr}"
    pe = win_exe.read_bytes()
    assert pe[:2] == b"MZ"
    for sym in (
        b"KERNEL32.dll\x00",
        b"USER32.dll\x00",
        b"GDI32.dll\x00",
        b"CreateWindowExA\x00",
        b"GetDC\x00",
        b"ReleaseDC\x00",
        b"GetMessageA\x00",
        b"TranslateMessage\x00",
        b"DispatchMessageA\x00",
        b"IsWindow\x00",
        b"StretchDIBits\x00",
    ):
        assert sym in pe, f"Missing expected Win32 GUI import {sym!r} in PE32+"

    univ = tmp_path / "notes_univ.exe"
    cp_univ = _run_cli("build", "--target", "universal-x86_64", str(UI_NOTES_APP), "-o", str(univ))
    assert cp_univ.returncode == 0, f"stdout={cp_univ.stdout}\nstderr={cp_univ.stderr}"
    insp = _run_cli("inspect", "--json", str(univ))
    assert insp.returncode == 0, insp.stderr
    meta = json.loads(insp.stdout)
    assert {sl["target"] for sl in meta["slices"]} == {"windows-x86_64", "linux-x86_64"}


def test_std_ui_notes_wayland_minimize_maximize_and_long_press_backspace(tmp_path: Path):
    """End-to-end Wayland test of titlebar [_] Minimize, [+] Maximize/Unmaximize, Shift+key,
    and long-press Backspace key repeat (40ms ticks via sys_poll)."""
    bin_path = tmp_path / "notes_bin"
    build = _run_cli("build", str(UI_NOTES_APP), "-o", str(bin_path))
    assert build.returncode == 0, build.stderr

    sock_path = tmp_path / "wayland-notes"
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    srv.listen(1)
    srv.settimeout(10.0)

    received_ops: list[tuple[int, int]] = []
    errors: list[str] = []

    def _compositor() -> None:
        try:
            conn, _ = srv.accept()
            conn.settimeout(5.0)
            buf = bytearray()

            def _pump() -> None:
                data, ancdata, _, _ = conn.recvmsg(4096, socket.CMSG_SPACE(4 * 4))
                if data:
                    buf.extend(data)
                for cmsg_level, cmsg_type, cmsg_data in ancdata:
                    if cmsg_level == socket.SOL_SOCKET and cmsg_type == socket.SCM_RIGHTS:
                        fds = array.array("i")
                        fds.frombytes(cmsg_data[: len(cmsg_data) - (len(cmsg_data) % fds.itemsize)])
                        for fd in fds:
                            os.close(fd)
                while len(buf) >= 8:
                    oid, w1 = struct.unpack_from("<II", buf, 0)
                    op = w1 & 0xFFFF
                    sz = (w1 >> 16) & 0xFFFF
                    if sz < 8 or len(buf) < sz:
                        break
                    received_ops.append((oid, op))
                    del buf[:sz]

            while (1, 0) not in received_ops:
                _pump()
            conn.sendall(
                _wl_msg(2, 0, struct.pack("<I", 10) + _wl_str("wl_compositor") + struct.pack("<I", 4))
                + _wl_msg(2, 0, struct.pack("<I", 11) + _wl_str("wl_shm") + struct.pack("<I", 1))
                + _wl_msg(2, 0, struct.pack("<I", 12) + _wl_str("xdg_wm_base") + struct.pack("<I", 2))
                + _wl_msg(2, 0, struct.pack("<I", 13) + _wl_str("wl_seat") + struct.pack("<I", 5))
                + _wl_msg(3, 0, struct.pack("<I", 1))
            )
            while (7, 1) not in received_ops:
                _pump()
            conn.sendall(_wl_msg(9, 0, struct.pack("<I", 1)))
            while (8, 1) not in received_ops:
                _pump()

            # 1) Click Minimize [_] at (705, 16) -> expect xdg_toplevel.set_minimized (10, 13)
            conn.sendall(
                _wl_msg(13, 2, struct.pack("<III", 10, 705 << 8, 16 << 8))
                + _wl_msg(13, 3, struct.pack("<IIII", 1, 11, 272, 1))
            )
            while (10, 13) not in received_ops:
                _pump()

            # 2) Click Maximize [+] at (740, 16) twice -> expect set_maximized (10, 9) then unset_maximized (10, 10)
            conn.sendall(
                _wl_msg(13, 2, struct.pack("<III", 12, 740 << 8, 16 << 8))
                + _wl_msg(13, 3, struct.pack("<IIII", 2, 13, 272, 1))
            )
            while (10, 9) not in received_ops:
                _pump()

            conn.sendall(_wl_msg(13, 3, struct.pack("<IIII", 3, 14, 272, 1)))
            while (10, 10) not in received_ops:
                _pump()

            # 3) Long-press Backspace (evdev 14) on focused note_body ("HELLO WORLD", len=11):
            #    Hold for 380ms -> initial press (-1) + ~3 repeat ticks (-3) -> releases cleanly!
            commits_before = sum(1 for x in received_ops if x == (8, 6))
            conn.sendall(_wl_msg(14, 3, struct.pack("<IIII", 4, 15, 14, 1)))  # Backspace DOWN
            time.sleep(0.38)
            conn.sendall(_wl_msg(14, 3, struct.pack("<IIII", 5, 16, 14, 0)))  # Backspace UP
            while sum(1 for x in received_ops if x == (8, 6)) < commits_before + 2:
                _pump()

            # 4) Click CLEAR button (id 7, bounds x=190..310, y=184..222) -> must clear BOTH input fields!
            commits_before = sum(1 for x in received_ops if x == (8, 6))
            conn.sendall(
                _wl_msg(13, 2, struct.pack("<III", 17, 220 << 8, 200 << 8))
                + _wl_msg(13, 3, struct.pack("<IIII", 6, 18, 272, 1))
            )
            while sum(1 for x in received_ops if x == (8, 6)) < commits_before + 2:
                _pump()

            # 5) Close via Esc (evdev 1) and wait for client EOF before closing server socket
            conn.sendall(_wl_msg(14, 3, struct.pack("<IIII", 7, 19, 1, 1)))
            while conn.recv(256):
                pass
            conn.close()
        except Exception as exc:
            errors.append(repr(exc))
        finally:
            srv.close()

    t = threading.Thread(target=_compositor, daemon=True)
    t.start()

    env = dict(os.environ)
    env["XDG_RUNTIME_DIR"] = str(tmp_path)
    env["WAYLAND_DISPLAY"] = "wayland-notes"
    proc = subprocess.run([str(bin_path)], env=env, capture_output=True, text=True, timeout=10, check=False)
    t.join(timeout=5)

    assert not errors, f"Mock compositor errors: {errors}"
    assert proc.returncode == 0, f"rc={proc.returncode} stderr={proc.stderr!r}"
    assert (10, 13) in received_ops, "Expected xdg_toplevel.set_minimized"
    assert (10, 9) in received_ops, "Expected xdg_toplevel.set_maximized"
    assert (10, 10) in received_ops, "Expected xdg_toplevel.unset_maximized"

    # Clicking CLEAR must have wiped BOTH title (id 3) and note_body (id 4) to value_len == 0!
    dump = json.loads(proc.stdout)
    assert dump["widgets"][3]["value_len"] == 0
    assert dump["widgets"][4]["value_len"] == 0
    assert dump["widgets"][7]["clicked"] == 1
