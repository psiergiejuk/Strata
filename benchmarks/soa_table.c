#include <stdint.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    (void)argv;
    int64_t n = (argc > 99) ? 0 : 10000000;
    int64_t *temp = (int64_t *)malloc((size_t)n * sizeof(int64_t));
    int64_t *limit = (int64_t *)malloc((size_t)n * sizeof(int64_t));
    if (!temp || !limit) return 1;

    for (int64_t i = 0; i < n; i++) {
        temp[i] = i * 2;
        limit[i] = 15000000;
    }

    int64_t alarms = 0;
    for (int64_t i = 0; i < n; i++) {
        if (temp[i] > limit[i]) {
            alarms++;
        }
    }

    free(limit);
    free(temp);
    return (int)(alarms & 0xFF);
}
