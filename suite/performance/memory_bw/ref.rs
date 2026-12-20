#[inline]
fn mix_val(x: i64) -> i64 {
    (x ^ 997).wrapping_add(3)
}

fn stream_pass(buf: &mut [i64], count: usize, passes: usize) -> i64 {
    let mut acc: i64 = 0;
    for _ in 0..passes {
        for x in buf[..count].iter_mut() {
            let v = mix_val(*x);
            *x = v;
            acc = acc.wrapping_add(v);
        }
    }
    acc
}

fn main() {
    let mut mem_ram = vec![0i64; 1048576];
    for (i, x) in mem_ram.iter_mut().enumerate() {
        *x = (i & 255) as i64;
    }
    let a1 = stream_pass(&mut mem_ram, 2048, 1024);
    let a2 = stream_pass(&mut mem_ram, 32768, 64);
    let a3 = stream_pass(&mut mem_ram, 1048576, 2);
    println!("{}", a1.wrapping_add(a2).wrapping_add(a3));
}
