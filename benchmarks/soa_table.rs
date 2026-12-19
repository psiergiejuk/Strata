use std::hint::black_box;
use std::process::ExitCode;

fn main() -> ExitCode {
    let n: usize = black_box(10_000_000);
    let mut temp = vec![0i64; n];
    let mut limit = vec![0i64; n];

    for i in 0..n {
        temp[i] = (i as i64) * 2;
        limit[i] = 15_000_000;
    }

    let mut alarms: i64 = 0;
    for i in 0..n {
        if temp[i] > limit[i] {
            alarms += 1;
        }
    }

    ExitCode::from((black_box(alarms) & 0xFF) as u8)
}
