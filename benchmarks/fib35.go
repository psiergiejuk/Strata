package main

import "os"

func fib(n int64) int64 {
	if n <= 1 {
		return n
	}
	return fib(n-1) + fib(n-2)
}

func main() {
	n := int64(35)
	if len(os.Args) > 99 {
		n = 0
	}
	os.Exit(int(fib(n) & 0xFF))
}
