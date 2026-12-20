#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static int64_t ht_key[131072];
static int64_t ht_val[131072];
static int64_t ht_used[131072];

static inline int64_t hash_slot(int64_t k, int64_t mask) {
    return ((k * 2654435761LL) ^ (k >> 7)) & mask;
}

static void ht_insert(int64_t k, int64_t v) {
    int64_t mask = 131071;
    int64_t slot = hash_slot(k, mask);
    while (ht_used[slot] != 0) {
        if (ht_key[slot] == k) { ht_val[slot] = v; return; }
        slot = (slot + 1) & mask;
    }
    ht_key[slot] = k;
    ht_val[slot] = v;
    ht_used[slot] = 1;
}

static int ht_get(int64_t k, int64_t *out) {
    int64_t mask = 131071;
    int64_t slot = hash_slot(k, mask);
    while (ht_used[slot] != 0) {
        if (ht_key[slot] == k) { *out = ht_val[slot]; return 1; }
        slot = (slot + 1) & mask;
    }
    return 0;
}

int main(void) {
    for (int64_t i = 1; i <= 60000; i++) ht_insert(i * 3, i * 7);
    int64_t acc = 0;
    for (int64_t q = 1; q <= 300000; q++) {
        int64_t v = 0;
        if (ht_get((q & 65535) * 3, &v)) acc += v;
        else acc += 1;
    }
    printf("%lld\n", (long long)acc);
    return 0;
}
