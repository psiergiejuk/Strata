#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct { int64_t temp, limit, pressure, flags; } Sensor;

int main(void) {
    const int64_t n = 2000000;
    Sensor *s = (Sensor *)malloc((size_t)n * sizeof(Sensor));
    for (int64_t i = 0; i < n; i++) {
        s[i].temp = (i & 127) + 20;
        s[i].limit = 100;
        s[i].pressure = (i & 255) + 900;
        s[i].flags = i & 3;
    }
    int64_t alarms = 0, total = 0;
    for (int64_t i = 0; i < n; i++) {
        if (s[i].temp > s[i].limit) alarms++;
        total += s[i].temp;
    }
    printf("%lld\n", (long long)(alarms + total));
    free(s);
    return 0;
}
