import os
import sys

line = b"STRATA_BENCHMARK_LINE_012345678\n"
fd = os.open("/tmp/strata_bench_a.txt", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
for _ in range(50_000):
    os.write(fd, line)
os.close(fd)

in_fd = os.open("/tmp/strata_bench_a.txt", os.O_RDONLY)
out_fd = os.open("/tmp/strata_bench_b.txt", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
total = 0
while True:
    chunk = os.read(in_fd, 4096)
    if not chunk:
        break
    total += len(chunk)
    os.write(out_fd, chunk)
os.close(in_fd)
os.close(out_fd)
sys.exit(total & 0xFF)
