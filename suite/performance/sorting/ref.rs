#[inline]
fn lcg_next(seed: i64) -> i64 {
    (seed.wrapping_mul(1103515245).wrapping_add(12345)) & 2147483647
}

fn sift_down(arr: &mut [i64], start: usize, end_idx: usize) {
    let mut root = start;
    while root * 2 + 1 <= end_idx {
        let child = root * 2 + 1;
        let mut swap_idx = root;
        if arr[swap_idx] < arr[child] { swap_idx = child; }
        if child + 1 <= end_idx && arr[swap_idx] < arr[child + 1] { swap_idx = child + 1; }
        if swap_idx == root { return; }
        arr.swap(root, swap_idx);
        root = swap_idx;
    }
}

fn heapsort(arr: &mut [i64]) {
    let n = arr.len();
    let mut start = (n - 2) / 2;
    loop {
        sift_down(arr, start, n - 1);
        if start == 0 { break; }
        start -= 1;
    }
    for end_idx in (1..n).rev() {
        arr.swap(0, end_idx);
        sift_down(arr, 0, end_idx - 1);
    }
}

fn main() {
    let n = 200000usize;
    let mut arr = vec![0i64; n];
    let mut seed = 42i64;
    for x in arr.iter_mut() {
        seed = lcg_next(seed);
        *x = seed;
    }
    heapsort(&mut arr);
    let ok: i64 = if arr.windows(2).all(|w| w[0] <= w[1]) { 1 } else { 0 };
    println!("{}", ok + arr[0] + arr[100000] + arr[199999]);
}
