use std::fs::File;
use std::io::{Read, Write};
use std::process::ExitCode;

fn main() -> ExitCode {
    let line = b"STRATA_BENCHMARK_LINE_012345678\n";
    {
        let mut f = File::create("/tmp/strata_bench_a.txt").unwrap();
        for _ in 0..50_000 {
            f.write_all(line).unwrap();
        }
    }
    let mut in_f = File::open("/tmp/strata_bench_a.txt").unwrap();
    let mut out_f = File::create("/tmp/strata_bench_b.txt").unwrap();
    let mut buf = [0u8; 4096];
    let mut total: usize = 0;
    loop {
        let n = in_f.read(&mut buf).unwrap();
        if n == 0 {
            break;
        }
        total += n;
        out_f.write_all(&buf[..n]).unwrap();
    }
    ExitCode::from((total & 0xFF) as u8)
}
