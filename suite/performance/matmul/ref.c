#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static int64_t mat_a[36864];
static int64_t mat_b[36864];
static int64_t mat_c[36864];

int main(void) {
    const int64_t n = 192, tile = 16;
    for (int64_t i = 0; i < n; i++) {
        for (int64_t j = 0; j < n; j++) {
            int64_t idx = i * n + j;
            mat_a[idx] = ((i * 3 + j) & 15) + 1;
            mat_b[idx] = ((i + j * 5) & 15) + 1;
            mat_c[idx] = 0;
        }
    }
    for (int64_t ii = 0; ii < n; ii += tile) {
        for (int64_t kk = 0; kk < n; kk += tile) {
            for (int64_t jj = 0; jj < n; jj += tile) {
                int64_t i_end = ii + tile < n ? ii + tile : n;
                int64_t k_end = kk + tile < n ? kk + tile : n;
                int64_t j_end = jj + tile < n ? jj + tile : n;
                for (int64_t i = ii; i < i_end; i++) {
                    int64_t row_off = i * n;
                    for (int64_t k = kk; k < k_end; k++) {
                        int64_t a_ik = mat_a[row_off + k];
                        int64_t b_off = k * n;
                        for (int64_t j = jj; j < j_end; j++) {
                            mat_c[row_off + j] += a_ik * mat_b[b_off + j];
                        }
                    }
                }
            }
        }
    }
    int64_t total = 0;
    for (int64_t i = 0; i < n * n; i++) total += mat_c[i];
    printf("%lld\n", (long long)total);
    return 0;
}
