#[allow(dead_code)]
struct Sensor {
    temp: i64,
    limit: i64,
    pressure: i64,
    flags: i64,
}

fn main() {
    let n: usize = 2_000_000;
    let mut s = Vec::with_capacity(n);
    for i in 0..n {
        let ii = i as i64;
        s.push(Sensor {
            temp: (ii & 127) + 20,
            limit: 100,
            pressure: (ii & 255) + 900,
            flags: ii & 3,
        });
    }
    let mut alarms: i64 = 0;
    let mut total: i64 = 0;
    for row in &s {
        if row.temp > row.limit {
            alarms += 1;
        }
        total += row.temp;
    }
    println!("{}", alarms + total);
}
