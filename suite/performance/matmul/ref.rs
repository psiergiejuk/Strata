fn main() {
    let n: usize = 192;
    let tile: usize = 16;
    let mut mat_a = vec![0i64; n * n];
    let mut mat_b = vec![0i64; n * n];
    let mut mat_c = vec![0i64; n * n];
    for i in 0..n {
        for j in 0..n {
            let idx = i * n + j;
            mat_a[idx] = (((i * 3 + j) & 15) + 1) as i64;
            mat_b[idx] = (((i + j * 5) & 15) + 1) as i64;
        }
    }
    let mut ii = 0;
    while ii < n {
        let mut kk = 0;
        while kk < n {
            let mut jj = 0;
            while jj < n {
                let i_end = (ii + tile).min(n);
                let k_end = (kk + tile).min(n);
                let j_end = (jj + tile).min(n);
                for i in ii..i_end {
                    let row_off = i * n;
                    for k in kk..k_end {
                        let a_ik = mat_a[row_off + k];
                        let b_off = k * n;
                        for j in jj..j_end {
                            mat_c[row_off + j] += a_ik * mat_b[b_off + j];
                        }
                    }
                }
                jj += tile;
            }
            kk += tile;
        }
        ii += tile;
    }
    let total: i64 = mat_c.iter().sum();
    println!("{}", total);
}
