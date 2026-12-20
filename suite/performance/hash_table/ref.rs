#[inline]
fn hash_slot(k: i64, mask: usize) -> usize {
    ((k.wrapping_mul(2654435761) ^ (k >> 7)) as usize) & mask
}

fn main() {
    const CAP: usize = 131072;
    const MASK: usize = CAP - 1;
    let mut keys = vec![0i64; CAP];
    let mut vals = vec![0i64; CAP];
    let mut used = vec![0u8; CAP];

    for i in 1i64..=60000 {
        let k = i * 3;
        let v = i * 7;
        let mut slot = hash_slot(k, MASK);
        while used[slot] != 0 {
            if keys[slot] == k { vals[slot] = v; break; }
            slot = (slot + 1) & MASK;
        }
        if used[slot] == 0 {
            keys[slot] = k;
            vals[slot] = v;
            used[slot] = 1;
        }
    }

    let mut acc: i64 = 0;
    for q in 1i64..=300000 {
        let k = (q & 65535) * 3;
        let mut slot = hash_slot(k, MASK);
        let mut found = false;
        while used[slot] != 0 {
            if keys[slot] == k {
                acc += vals[slot];
                found = true;
                break;
            }
            slot = (slot + 1) & MASK;
        }
        if !found { acc += 1; }
    }
    println!("{}", acc);
}
