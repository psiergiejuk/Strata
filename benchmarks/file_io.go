package main

import (
	"io"
	"os"
)

func main() {
	line := []byte("STRATA_BENCHMARK_LINE_012345678\n")
	f, err := os.OpenFile("/tmp/strata_bench_a.txt", os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0644)
	if err != nil {
		os.Exit(1)
	}
	for i := 0; i < 50000; i++ {
		if _, err := f.Write(line); err != nil {
			os.Exit(1)
		}
	}
	f.Close()

	inF, err := os.Open("/tmp/strata_bench_a.txt")
	if err != nil {
		os.Exit(1)
	}
	outF, err := os.OpenFile("/tmp/strata_bench_b.txt", os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0644)
	if err != nil {
		os.Exit(1)
	}
	buf := make([]byte, 4096)
	var total int64
	for {
		n, err := inF.Read(buf)
		if n > 0 {
			total += int64(n)
			if _, werr := outF.Write(buf[:n]); werr != nil {
				os.Exit(1)
			}
		}
		if err == io.EOF {
			break
		}
		if err != nil {
			os.Exit(1)
		}
	}
	inF.Close()
	outF.Close()
	os.Exit(int(total & 0xFF))
}
