from __future__ import annotations

import socket
import subprocess
import time
from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.pipeline import compile_all_layers


def test_native_http_server_responds_200_ok(tmp_path: Path):
    # Pick a free ephemeral port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    src = (
        "import std.net\n"
        "buf req[1024]\n"
        f"srv = net.tcp_listen({port})\n"
        "if srv < 0 {\n"
        "  exit(1)\n"
        "}\n"
        "cli = net.accept(srv)\n"
        "n = file_read(cli, req, 1024)\n"
        'file_write(cli, "HTTP/1.1 200 OK\\nContent-Length: 12\\n\\nHello STRATA")\n'
        "file_close(cli)\n"
        "file_close(srv)\n"
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="mini_http.core")
    exe = tmp_path / "mini_http"
    exe.write_bytes(emit_from_core0(layers["core0"]))
    exe.chmod(0o755)

    srv_proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        resp = b""
        for _ in range(30):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1.0) as s:
                    s.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
                    resp = s.recv(4096)
                break
            except OSError:
                time.sleep(0.02)
        srv_proc.wait(timeout=3)
    finally:
        if srv_proc.poll() is None:
            srv_proc.kill()

    assert srv_proc.returncode == 0
    assert b"200 OK" in resp
    assert b"Hello STRATA" in resp
