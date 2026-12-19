const fs = require("fs");

const line = Buffer.from("STRATA_BENCHMARK_LINE_012345678\n");
const fd = fs.openSync("/tmp/strata_bench_a.txt", "w");
for (let i = 0; i < 50000; i++) {
  fs.writeSync(fd, line);
}
fs.closeSync(fd);

const inFd = fs.openSync("/tmp/strata_bench_a.txt", "r");
const outFd = fs.openSync("/tmp/strata_bench_b.txt", "w");
const buf = Buffer.allocUnsafe(4096);
let total = 0;
while (true) {
  const n = fs.readSync(inFd, buf, 0, 4096, null);
  if (n <= 0) break;
  total += n;
  fs.writeSync(outFd, buf, 0, n);
}
fs.closeSync(inFd);
fs.closeSync(outFd);
process.exit(total & 0xff);
