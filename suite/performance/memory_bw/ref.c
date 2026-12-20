#include <stdint.h>
#include <stdio.h>

static int64_t mem_ram[1048576];

static inline int64_t mix_val(int64_t x) {
    return (x ^ 997) + 3;
}

static int64_t stream_pass(int64_t count, int64_t passes) {
    int64_t acc = 0;
    for (int64_t p = 0; p < passes; p++) {
        for (int64_t i = 0; i < count; i++) {
            int64_t v = mix_val(mem_ram[i]);
            mem_ram[i] = v;
            acc += v;
        }
    }
    return acc;
}

int main(void) {
    for (int64_t i = 0; i < 1048576; i++) mem_ram[i] = i & 255;
    int64_t a1 = stream_pass(2048, 1024);
    int64_t a2 = stream_pass(32768, 64);
    int64_t a3 = stream_pass(1048576, 2);
    printf("%lld\n", (long long)(a1 + a2 + a3));
    return 0;
}
