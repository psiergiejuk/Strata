#include <stdint.h>
#include <stdio.h>

static int64_t arr[200000];

static inline int64_t lcg_next(int64_t seed) {
    return (seed * 1103515245LL + 12345LL) & 2147483647LL;
}

static void sift_down(int64_t start, int64_t end_idx) {
    int64_t root = start;
    while (root * 2 + 1 <= end_idx) {
        int64_t child = root * 2 + 1;
        int64_t swap_idx = root;
        if (arr[swap_idx] < arr[child]) swap_idx = child;
        if (child + 1 <= end_idx && arr[swap_idx] < arr[child + 1]) swap_idx = child + 1;
        if (swap_idx == root) return;
        int64_t tmp = arr[root]; arr[root] = arr[swap_idx]; arr[swap_idx] = tmp;
        root = swap_idx;
    }
}

static void heapsort(int64_t n) {
    for (int64_t start = (n - 2) / 2; start >= 0; start--) sift_down(start, n - 1);
    for (int64_t end_idx = n - 1; end_idx > 0; end_idx--) {
        int64_t tmp = arr[end_idx]; arr[end_idx] = arr[0]; arr[0] = tmp;
        sift_down(0, end_idx - 1);
    }
}

int main(void) {
    const int64_t n = 200000;
    int64_t seed = 42;
    for (int64_t i = 0; i < n; i++) {
        seed = lcg_next(seed);
        arr[i] = seed;
    }
    heapsort(n);
    int64_t ok = 1;
    for (int64_t i = 1; i < n; i++) if (arr[i - 1] > arr[i]) ok = 0;
    printf("%lld\n", (long long)(ok + arr[0] + arr[100000] + arr[199999]));
    return 0;
}
