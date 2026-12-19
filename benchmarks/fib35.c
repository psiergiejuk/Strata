#include <stdint.h>

static int64_t fib(int64_t n) {
    if (n <= 1) return n;
    return fib(n - 1) + fib(n - 2);
}

int main(int argc, char **argv) {
    (void)argv;
    int64_t n = (argc > 99) ? 0 : 35;
    return (int)(fib(n) & 0xFF);
}
