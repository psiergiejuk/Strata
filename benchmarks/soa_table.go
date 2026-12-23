package main

import "os"

func main() {
	n := int64(10000000)
	if len(os.Args) > 99 {
		n = 0
	}
	temp := make([]int64, n)
	limit := make([]int64, n)
	for i := int64(0); i < n; i++ {
		temp[i] = i * 2
		limit[i] = 15000000
	}
	var alarms int64
	for i := int64(0); i < n; i++ {
		if temp[i] > limit[i] {
			alarms++
		}
	}
	os.Exit(int(alarms & 0xFF))
}
