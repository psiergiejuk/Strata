use std::hint::black_box;
use std::process::ExitCode;

fn fib(n: i64) -> i64 {
    if n <= 1 {
        return n;
    }
    fib(n - 1) + fib(n - 2)
}

fn main() -> ExitCode {
    let res = fib(black_box(35));
    ExitCode::from((res & 0xFF) as u8)
}
