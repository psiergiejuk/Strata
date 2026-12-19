#include <fcntl.h>
#include <stdint.h>
#include <unistd.h>

int main(void) {
    const char line[] = "STRATA_BENCHMARK_LINE_012345678\n";
    int fd = open("/tmp/strata_bench_a.txt", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    for (int i = 0; i < 50000; i++) {
        if (write(fd, line, 32) != 32) return 1;
    }
    close(fd);

    int in_fd = open("/tmp/strata_bench_a.txt", O_RDONLY);
    int out_fd = open("/tmp/strata_bench_b.txt", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    char buf[4096];
    int64_t total = 0;
    ssize_t n;
    while ((n = read(in_fd, buf, sizeof(buf))) > 0) {
        total += n;
        if (write(out_fd, buf, (size_t)n) != n) return 1;
    }
    close(in_fd);
    close(out_fd);
    return (int)(total & 0xFF);
}
