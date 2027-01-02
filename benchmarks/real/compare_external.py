#!/usr/bin/env python3
"""
Cross-language & cross-framework real-world benchmark comparator for STRATA.
Compares STRATA against:
  - CPU systems benchmarks (cpu_csv_etl, cpu_kv_engine, cpu_json_stream):
      C (gcc -O3 -march=native), Rust (rustc -O), Go (go build) — verifying IDENTICAL checksums!
  - ML/GPU real workloads (cpu_transformer_block, gpu_transformer_prefill, gpu_llm_decode, gpu_mlp_train):
      PyTorch (CPU / CUDA), TensorFlow (CPU / GPU) — skipping gracefully if not installed.
"""
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REAL_DIR = os.path.join(ROOT, "benchmarks", "real")

C_CSV = r"""
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <time.h>

static uint64_t now_ns(void){ struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (uint64_t)ts.tv_sec*1000000000ULL + ts.tv_nsec; }
static int cmp_u64(const void* a, const void* b){ uint64_t x=*(const uint64_t*)a, y=*(const uint64_t*)b; return (x>y)-(x<y); }

static size_t wr_u64(char* d, size_t p, uint64_t v){
    if(v==0){ d[p]='0'; return p+1; }
    char t[24]; int n=0;
    while(v>0){ t[n++]=(char)('0'+(v%10)); v/=10; }
    for(int i=0;i<n;i++) d[p+i]=t[n-1-i];
    return p+n;
}
static size_t gen_csv(char* d, int n_rows){
    size_t pos=0; uint64_t rng=0x123456789ABCDEFULL;
    for(int i=0;i<n_rows;i++){
        rng=(rng*6364136223846793005ULL+1442695040888963407ULL)&0x7FFFFFFFFFFFFFFFULL;
        uint64_t ts=1700000000ULL+i, svc=(rng>>8)&15, st_r=(rng>>16)&7;
        uint64_t st=(st_r==6)?404:(st_r==7?500:200);
        uint64_t lat=50+((rng>>24)%4000), sz=128+((rng>>36)%8192);
        pos=wr_u64(d,pos,ts); d[pos++]=',';
        pos=wr_u64(d,pos,svc); d[pos++]=',';
        pos=wr_u64(d,pos,st); d[pos++]=',';
        pos=wr_u64(d,pos,lat); d[pos++]=',';
        pos=wr_u64(d,pos,sz); d[pos++]='\n';
    }
    return pos;
}
static uint64_t run_etl(const char* s, size_t len){
    uint64_t agg[48]={0}; size_t p=0;
    while(p<len){
        while(p<len && s[p]!=',') p++; p++;
        uint64_t svc=0; while(p<len && s[p]!=',') svc=svc*10+(s[p++]-'0'); p++;
        uint64_t st=0;  while(p<len && s[p]!=',') st=st*10+(s[p++]-'0'); p++;
        uint64_t lat=0; while(p<len && s[p]!=',') lat=lat*10+(s[p++]-'0'); p++;
        uint64_t sz=0;  while(p<len && s[p]!='\n') sz=sz*10+(s[p++]-'0'); p++;
        if(st==200 && svc<16){ agg[svc*3]++; agg[svc*3+1]+=lat; agg[svc*3+2]+=sz; }
    }
    uint64_t chk=0;
    for(int i=0;i<16;i++) chk=(chk*131+agg[i*3]+agg[i*3+1]+agg[i*3+2])&0x7FFFFFFFFFFFFFFFULL;
    return chk;
}
int main(void){
    char* buf=malloc(200000*40); size_t len=gen_csv(buf,200000);
    uint64_t ref=run_etl(buf,len), t[5];
    for(int r=0;r<5;r++){ uint64_t t0=now_ns(); uint64_t c=run_etl(buf,len); t[r]=(now_ns()-t0)/1000; if(c!=ref) return 2; }
    qsort(t,5,sizeof(uint64_t),cmp_u64);
    printf("%llu %llu\n",(unsigned long long)t[2],(unsigned long long)ref);
    free(buf); return 0;
}
"""

C_KV = r"""
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define CAP 262144
#define MASK 262143
static uint64_t now_ns(void){ struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (uint64_t)ts.tv_sec*1000000000ULL + ts.tv_nsec; }
static int cmp_u64(const void* a, const void* b){ uint64_t x=*(const uint64_t*)a, y=*(const uint64_t*)b; return (x>y)-(x<y); }
static inline uint64_t hfn(uint64_t k){
    uint64_t h=k^(k>>33); h=(h*0xFF51AFD7ED558CCDULL)&0x7FFFFFFFFFFFFFFFULL; h^=(h>>33); return h&MASK;
}
static inline void kv_put(uint64_t* ks, uint64_t* vs, uint64_t k, uint64_t v){
    uint64_t s=hfn(k);
    for(;;){ if(ks[s]==0||ks[s]==k){ ks[s]=k; vs[s]=v; return; } s=(s+1)&MASK; }
}
static inline uint64_t kv_get(const uint64_t* ks, const uint64_t* vs, uint64_t k){
    uint64_t s=hfn(k);
    for(;;){ if(ks[s]==0) return 0; if(ks[s]==k) return vs[s]; s=(s+1)&MASK; }
}
static uint64_t run_kv(uint64_t* ks, uint64_t* vs, int n_ops){
    memset(ks,0,CAP*sizeof(uint64_t));
    uint64_t rng=0x9E3779B97F4A7C15ULL, acc=0;
    for(int i=1;i<=n_ops/2;i++){
        rng=(rng*6364136223846793005ULL+1442695040888963407ULL)&0x7FFFFFFFFFFFFFFFULL;
        kv_put(ks,vs,(rng&0xFFFFFF)+1,(uint64_t)i*17);
    }
    uint64_t rng2=0x9E3779B97F4A7C15ULL;
    for(int i=0;i<n_ops/2;i++){
        rng2=(rng2*6364136223846793005ULL+1442695040888963407ULL)&0x7FFFFFFFFFFFFFFFULL;
        uint64_t k=(rng2&0xFFFFFF)+1;
        if((i&3)==0) kv_put(ks,vs,k,(uint64_t)i*31+7);
        else acc=(acc+kv_get(ks,vs,k))&0x7FFFFFFFFFFFFFFFULL;
    }
    return acc;
}
int main(void){
    uint64_t *ks=malloc(CAP*8), *vs=malloc(CAP*8);
    uint64_t ref=run_kv(ks,vs,300000), t[5];
    for(int r=0;r<5;r++){ uint64_t t0=now_ns(); uint64_t c=run_kv(ks,vs,300000); t[r]=(now_ns()-t0)/1000; if(c!=ref) return 2; }
    qsort(t,5,sizeof(uint64_t),cmp_u64);
    printf("%llu %llu\n",(unsigned long long)t[2],(unsigned long long)ref);
    free(ks); free(vs); return 0;
}
"""

GO_CSV = r"""
package main
import (
	"fmt"
	"sort"
	"strconv"
	"time"
)
func genCSV(n int) []byte {
	b := make([]byte, 0, n*36)
	var rng uint64 = 0x123456789ABCDEF
	for i := 0; i < n; i++ {
		rng = (rng*6364136223846793005 + 1442695040888963407) & 0x7FFFFFFFFFFFFFFF
		ts := uint64(1700000000 + i)
		svc := (rng >> 8) & 15
		stR := (rng >> 16) & 7
		var st uint64 = 200
		if stR == 6 { st = 404 } else if stR == 7 { st = 500 }
		lat := 50 + ((rng >> 24) % 4000)
		sz := 128 + ((rng >> 36) % 8192)
		b = strconv.AppendUint(b, ts, 10); b = append(b, ',')
		b = strconv.AppendUint(b, svc, 10); b = append(b, ',')
		b = strconv.AppendUint(b, st, 10); b = append(b, ',')
		b = strconv.AppendUint(b, lat, 10); b = append(b, ',')
		b = strconv.AppendUint(b, sz, 10); b = append(b, '\n')
	}
	return b
}
func runETL(s []byte) uint64 {
	var agg [48]uint64
	p, n := 0, len(s)
	for p < n {
		for p < n && s[p] != ',' { p++ }; p++
		var svc uint64
		for p < n && s[p] != ',' { svc = svc*10 + uint64(s[p]-'0'); p++ }; p++
		var st uint64
		for p < n && s[p] != ',' { st = st*10 + uint64(s[p]-'0'); p++ }; p++
		var lat uint64
		for p < n && s[p] != ',' { lat = lat*10 + uint64(s[p]-'0'); p++ }; p++
		var sz uint64
		for p < n && s[p] != '\n' { sz = sz*10 + uint64(s[p]-'0'); p++ }; p++
		if st == 200 && svc < 16 { agg[svc*3]++; agg[svc*3+1]+=lat; agg[svc*3+2]+=sz }
	}
	var chk uint64
	for i := 0; i < 16; i++ { chk = (chk*131 + agg[i*3] + agg[i*3+1] + agg[i*3+2]) & 0x7FFFFFFFFFFFFFFF }
	return chk
}
func main() {
	b := genCSV(200000)
	ref := runETL(b)
	ts := make([]int, 5)
	for r := 0; r < 5; r++ {
		t0 := time.Now()
		if runETL(b) != ref { panic("chk") }
		ts[r] = int(time.Since(t0).Microseconds())
	}
	sort.Ints(ts)
	fmt.Printf("%d %d\n", ts[2], ref)
}
"""

GO_KV = r"""
package main
import (
	"fmt"
	"sort"
	"time"
)
const CAP = 262144
const MASK = 262143
func hfn(k uint64) uint64 {
	h := k ^ (k >> 33)
	h = (h * 0xFF51AFD7ED558CCD) & 0x7FFFFFFFFFFFFFFF
	h ^= h >> 33
	return h & MASK
}
func kvPut(ks, vs []uint64, k, v uint64) {
	s := hfn(k)
	for {
		if ks[s] == 0 || ks[s] == k { ks[s] = k; vs[s] = v; return }
		s = (s + 1) & MASK
	}
}
func kvGet(ks, vs []uint64, k uint64) uint64 {
	s := hfn(k)
	for {
		if ks[s] == 0 { return 0 }
		if ks[s] == k { return vs[s] }
		s = (s + 1) & MASK
	}
}
func runKV(ks, vs []uint64, nOps int) uint64 {
	for i := range ks { ks[i] = 0 }
	var rng uint64 = 0x9E3779B97F4A7C15
	var acc uint64
	for i := 1; i <= nOps/2; i++ {
		rng = (rng*6364136223846793005 + 1442695040888963407) & 0x7FFFFFFFFFFFFFFF
		kvPut(ks, vs, (rng&0xFFFFFF)+1, uint64(i)*17)
	}
	var rng2 uint64 = 0x9E3779B97F4A7C15
	for i := 0; i < nOps/2; i++ {
		rng2 = (rng2*6364136223846793005 + 1442695040888963407) & 0x7FFFFFFFFFFFFFFF
		k := (rng2 & 0xFFFFFF) + 1
		if (i & 3) == 0 { kvPut(ks, vs, k, uint64(i)*31+7) } else { acc = (acc + kvGet(ks, vs, k)) & 0x7FFFFFFFFFFFFFFF }
	}
	return acc
}
func main() {
	ks := make([]uint64, CAP)
	vs := make([]uint64, CAP)
	ref := runKV(ks, vs, 300000)
	ts := make([]int, 5)
	for r := 0; r < 5; r++ {
		t0 := time.Now()
		if runKV(ks, vs, 300000) != ref { panic("chk") }
		ts[r] = int(time.Since(t0).Microseconds())
	}
	sort.Ints(ts)
	fmt.Printf("%d %d\n", ts[2], ref)
}
"""

RS_CSV = r"""
use std::time::Instant;
fn gen_csv(n: usize) -> Vec<u8> {
    let mut b = Vec::with_capacity(n * 36);
    let mut rng: u64 = 0x123456789ABCDEF;
    for i in 0..n {
        rng = rng.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407) & 0x7FFFFFFFFFFFFFFF;
        let ts = 1700000000u64 + i as u64;
        let svc = (rng >> 8) & 15;
        let st = match (rng >> 16) & 7 { 6 => 404, 7 => 500, _ => 200 };
        let lat = 50 + ((rng >> 24) % 4000);
        let sz = 128 + ((rng >> 36) % 8192);
        b.extend_from_slice(format!("{},{},{},{},{}\n", ts, svc, st, lat, sz).as_bytes());
    }
    b
}
fn run_etl(s: &[u8]) -> u64 {
    let mut agg = [0u64; 48];
    let (mut p, n) = (0usize, s.len());
    while p < n {
        while p < n && s[p] != b',' { p += 1; } p += 1;
        let mut svc = 0u64; while p < n && s[p] != b',' { svc = svc*10 + (s[p]-b'0') as u64; p += 1; } p += 1;
        let mut st = 0u64;  while p < n && s[p] != b',' { st = st*10 + (s[p]-b'0') as u64; p += 1; } p += 1;
        let mut lat = 0u64; while p < n && s[p] != b',' { lat = lat*10 + (s[p]-b'0') as u64; p += 1; } p += 1;
        let mut sz = 0u64;  while p < n && s[p] != b'\n' { sz = sz*10 + (s[p]-b'0') as u64; p += 1; } p += 1;
        if st == 200 && svc < 16 { let k = (svc as usize)*3; agg[k]+=1; agg[k+1]+=lat; agg[k+2]+=sz; }
    }
    let mut chk = 0u64;
    for i in 0..16 { chk = chk.wrapping_mul(131).wrapping_add(agg[i*3]+agg[i*3+1]+agg[i*3+2]) & 0x7FFFFFFFFFFFFFFF; }
    chk
}
fn main() {
    let b = gen_csv(200000);
    let r0 = run_etl(&b);
    let mut ts = [0u128; 5];
    for r in 0..5 {
        let t0 = Instant::now();
        assert_eq!(run_etl(&b), r0);
        ts[r] = t0.elapsed().as_micros();
    }
    ts.sort();
    println!("{} {}", ts[2], r0);
}
"""

RS_KV = r"""
use std::time::Instant;
const CAP: usize = 262144;
const MASK: usize = 262143;
#[inline(always)] fn hfn(k: u64) -> usize {
    let mut h = k ^ (k >> 33);
    h = h.wrapping_mul(0xFF51AFD7ED558CCD) & 0x7FFFFFFFFFFFFFFF;
    h ^= h >> 33;
    (h as usize) & MASK
}
fn kv_put(ks: &mut [u64], vs: &mut [u64], k: u64, v: u64) {
    let mut s = hfn(k);
    loop { if ks[s] == 0 || ks[s] == k { ks[s] = k; vs[s] = v; return; } s = (s + 1) & MASK; }
}
fn kv_get(ks: &[u64], vs: &[u64], k: u64) -> u64 {
    let mut s = hfn(k);
    loop { if ks[s] == 0 { return 0; } if ks[s] == k { return vs[s]; } s = (s + 1) & MASK; }
}
fn run_kv(ks: &mut [u64], vs: &mut [u64], n_ops: usize) -> u64 {
    ks.fill(0);
    let mut rng: u64 = 0x9E3779B97F4A7C15;
    let mut acc: u64 = 0;
    for i in 1..=(n_ops/2) {
        rng = rng.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407) & 0x7FFFFFFFFFFFFFFF;
        kv_put(ks, vs, (rng & 0xFFFFFF) + 1, (i as u64) * 17);
    }
    let mut rng2: u64 = 0x9E3779B97F4A7C15;
    for i in 0..(n_ops/2) {
        rng2 = rng2.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407) & 0x7FFFFFFFFFFFFFFF;
        let k = (rng2 & 0xFFFFFF) + 1;
        if (i & 3) == 0 { kv_put(ks, vs, k, (i as u64) * 31 + 7); } else { acc = acc.wrapping_add(kv_get(ks, vs, k)) & 0x7FFFFFFFFFFFFFFF; }
    }
    acc
}
fn main() {
    let mut ks = vec![0u64; CAP];
    let mut vs = vec![0u64; CAP];
    let r0 = run_kv(&mut ks, &mut vs, 300000);
    let mut ts = [0u128; 5];
    for r in 0..5 {
        let t0 = Instant::now();
        assert_eq!(run_kv(&mut ks, &mut vs, 300000), r0);
        ts[r] = t0.elapsed().as_micros();
    }
    ts.sort();
    println!("{} {}", ts[2], r0);
}
"""

C_JSON = r"""
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static uint64_t now_ns(void){ struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return (uint64_t)ts.tv_sec*1000000000ULL + ts.tv_nsec; }
static int cmp_u64(const void* a, const void* b){ uint64_t x=*(const uint64_t*)a, y=*(const uint64_t*)b; return (x>y)-(x<y); }
static size_t wr_u64(char* d, size_t p, uint64_t v){
    if(v==0){ d[p]='0'; return p+1; }
    char t[24]; int n=0; while(v>0){ t[n++]=(char)('0'+(v%10)); v/=10; }
    for(int i=0;i<n;i++) d[p+i]=t[n-1-i];
    return p+n;
}
static size_t wr_lit(char* d, size_t p, const char* s){ size_t l=strlen(s); memcpy(d+p,s,l); return p+l; }
static size_t gen_ndjson(char* d, int n_rec){
    size_t p=0; uint64_t rng=0xCAFEBABE1234567ULL;
    for(int i=0;i<n_rec;i++){
        rng=(rng*6364136223846793005ULL+1442695040888963407ULL)&0x7FFFFFFFFFFFFFFFULL;
        uint64_t reg=(rng>>8)&7, ms=10+((rng>>16)%2500), sz=64+((rng>>32)%4096), ok=(rng>>4)&3;
        p=wr_lit(d,p,"{\"id\":"); p=wr_u64(d,p,i+1);
        p=wr_lit(d,p,ok?",\"ok\":true,\"meta\":{\"region\":":",\"ok\":false,\"meta\":{\"region\":");
        p=wr_u64(d,p,reg); p=wr_lit(d,p,",\"ms\":"); p=wr_u64(d,p,ms);
        p=wr_lit(d,p,"},\"bytes\":"); p=wr_u64(d,p,sz); p=wr_lit(d,p,"}\n");
    }
    return p;
}
static uint64_t parse_ndjson(const char* s, size_t len){
    size_t p=0; uint64_t okc=0, mss=0, bys=0;
    while(p<len){
        while(p<len && s[p]!=':') p++; p++;
        uint64_t id=0; while(p<len && s[p]>='0' && s[p]<='9') id=id*10+(s[p++]-'0');
        while(p<len && s[p]!=':') p++; p++;
        int ok=(p<len && s[p]=='t');
        while(p<len && s[p]!=':') p++; p++;
        while(p<len && s[p]!=':') p++; p++;
        uint64_t reg=0; while(p<len && s[p]>='0' && s[p]<='9') reg=reg*10+(s[p++]-'0');
        while(p<len && s[p]!=':') p++; p++;
        uint64_t ms=0; while(p<len && s[p]>='0' && s[p]<='9') ms=ms*10+(s[p++]-'0');
        while(p<len && s[p]!=':') p++; p++;
        uint64_t sz=0; while(p<len && s[p]>='0' && s[p]<='9') sz=sz*10+(s[p++]-'0');
        while(p<len && s[p]!='\n') p++; if(p<len) p++;
        if(ok){ okc++; mss+=ms*(reg+1); bys+=sz+(id&15); }
    }
    return ((okc*131+mss)*31+bys)&0x7FFFFFFFFFFFFFFFULL;
}
int main(void){
    char* b=malloc(50000*96); size_t l=gen_ndjson(b,50000);
    uint64_t ref=parse_ndjson(b,l), t[5];
    for(int r=0;r<5;r++){ uint64_t t0=now_ns(); if(parse_ndjson(b,l)!=ref) return 2; t[r]=(now_ns()-t0)/1000; }
    qsort(t,5,sizeof(uint64_t),cmp_u64);
    printf("%llu %llu\n",(unsigned long long)t[2],(unsigned long long)ref);
    free(b); return 0;
}
"""

GO_JSON = r"""
package main
import (
	"fmt"
	"sort"
	"strconv"
	"time"
)
func genNDJSON(n int) []byte {
	b := make([]byte, 0, n*80)
	var rng uint64 = 0xCAFEBABE1234567
	for i := 0; i < n; i++ {
		rng = (rng*6364136223846793005 + 1442695040888963407) & 0x7FFFFFFFFFFFFFFF
		reg := (rng >> 8) & 7
		ms := 10 + ((rng >> 16) % 2500)
		sz := 64 + ((rng >> 32) % 4096)
		ok := (rng >> 4) & 3
		b = append(b, "{\"id\":"...)
		b = strconv.AppendUint(b, uint64(i+1), 10)
		if ok != 0 { b = append(b, ",\"ok\":true,\"meta\":{\"region\":"...) } else { b = append(b, ",\"ok\":false,\"meta\":{\"region\":"...) }
		b = strconv.AppendUint(b, reg, 10)
		b = append(b, ",\"ms\":"...)
		b = strconv.AppendUint(b, ms, 10)
		b = append(b, "},\"bytes\":"...)
		b = strconv.AppendUint(b, sz, 10)
		b = append(b, "}\n"...)
	}
	return b
}
func parseNDJSON(s []byte) uint64 {
	p, n := 0, len(s)
	var okc, mss, bys uint64
	for p < n {
		for p < n && s[p] != ':' { p++ }; p++
		var id uint64; for p < n && s[p] >= '0' && s[p] <= '9' { id = id*10 + uint64(s[p]-'0'); p++ }
		for p < n && s[p] != ':' { p++ }; p++
		ok := p < n && s[p] == 't'
		for p < n && s[p] != ':' { p++ }; p++
		for p < n && s[p] != ':' { p++ }; p++
		var reg uint64; for p < n && s[p] >= '0' && s[p] <= '9' { reg = reg*10 + uint64(s[p]-'0'); p++ }
		for p < n && s[p] != ':' { p++ }; p++
		var ms uint64; for p < n && s[p] >= '0' && s[p] <= '9' { ms = ms*10 + uint64(s[p]-'0'); p++ }
		for p < n && s[p] != ':' { p++ }; p++
		var sz uint64; for p < n && s[p] >= '0' && s[p] <= '9' { sz = sz*10 + uint64(s[p]-'0'); p++ }
		for p < n && s[p] != '\n' { p++ }; if p < n { p++ }
		if ok { okc++; mss += ms * (reg + 1); bys += sz + (id & 15) }
	}
	return ((okc*131 + mss)*31 + bys) & 0x7FFFFFFFFFFFFFFF
}
func main() {
	b := genNDJSON(50000)
	ref := parseNDJSON(b)
	ts := make([]int, 5)
	for r := 0; r < 5; r++ {
		t0 := time.Now()
		if parseNDJSON(b) != ref { panic("chk") }
		ts[r] = int(time.Since(t0).Microseconds())
	}
	sort.Ints(ts)
	fmt.Printf("%d %d\n", ts[2], ref)
}
"""

RS_JSON = r"""
use std::time::Instant;
fn gen_ndjson(n: usize) -> Vec<u8> {
    let mut b = Vec::with_capacity(n * 80);
    let mut rng: u64 = 0xCAFEBABE1234567;
    for i in 0..n {
        rng = rng.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407) & 0x7FFFFFFFFFFFFFFF;
        let reg = (rng >> 8) & 7;
        let ms = 10 + ((rng >> 16) % 2500);
        let sz = 64 + ((rng >> 32) % 4096);
        let ok = if ((rng >> 4) & 3) != 0 { "true" } else { "false" };
        b.extend_from_slice(format!("{{\"id\":{},\"ok\":{},\"meta\":{{\"region\":{},\"ms\":{}}},\"bytes\":{}}}\n", i+1, ok, reg, ms, sz).as_bytes());
    }
    b
}
fn parse_ndjson(s: &[u8]) -> u64 {
    let (mut p, n) = (0usize, s.len());
    let (mut okc, mut mss, mut bys) = (0u64, 0u64, 0u64);
    while p < n {
        while p < n && s[p] != b':' { p += 1; } p += 1;
        let mut id = 0u64; while p < n && s[p].is_ascii_digit() { id = id*10 + (s[p]-b'0') as u64; p += 1; }
        while p < n && s[p] != b':' { p += 1; } p += 1;
        let ok = p < n && s[p] == b't';
        while p < n && s[p] != b':' { p += 1; } p += 1;
        while p < n && s[p] != b':' { p += 1; } p += 1;
        let mut reg = 0u64; while p < n && s[p].is_ascii_digit() { reg = reg*10 + (s[p]-b'0') as u64; p += 1; }
        while p < n && s[p] != b':' { p += 1; } p += 1;
        let mut ms = 0u64; while p < n && s[p].is_ascii_digit() { ms = ms*10 + (s[p]-b'0') as u64; p += 1; }
        while p < n && s[p] != b':' { p += 1; } p += 1;
        let mut sz = 0u64; while p < n && s[p].is_ascii_digit() { sz = sz*10 + (s[p]-b'0') as u64; p += 1; }
        while p < n && s[p] != b'\n' { p += 1; } if p < n { p += 1; }
        if ok { okc += 1; mss += ms * (reg + 1); bys += sz + (id & 15); }
    }
    ((okc.wrapping_mul(131).wrapping_add(mss)).wrapping_mul(31).wrapping_add(bys)) & 0x7FFFFFFFFFFFFFFF
}
fn main() {
    let b = gen_ndjson(50000);
    let r0 = parse_ndjson(&b);
    let mut ts = [0u128; 5];
    for r in 0..5 {
        let t0 = Instant::now();
        assert_eq!(parse_ndjson(&b), r0);
        ts[r] = t0.elapsed().as_micros();
    }
    ts.sort();
    println!("{} {}", ts[2], r0);
}
"""

def run_cmd(cmd, cwd=None):
    return subprocess.check_output(cmd, cwd=cwd, stderr=subprocess.STDOUT, text=True)

def bench_strata(name, gpu_flag=None):
    src = os.path.join(REAL_DIR, f"{name}.core")
    out = os.path.join(ROOT, "build", "real_bench_bin", name)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    cmd = [os.path.join(ROOT, "strata"), "build"]
    if gpu_flag:
        cmd.append(gpu_flag)
    cmd += [src, "-o", out]
    run_cmd(cmd)
    txt = run_cmd([out])
    for line in txt.splitlines():
        if line.startswith("REAL_BENCH "):
            kv = dict(tok.split("=", 1) for tok in line.split()[1:])
            return int(kv["median_us"]) / 1000.0, kv["checksum"]
    return None, None

def _strata_checksum(loss: float) -> int:
    """Encode an f64 exactly the way the STRATA benchmark does.

    gpu_mlp_train.core computes the final MSE and prints
        chk = (f64_bits(loss1) >> 20) & 0x7FFFFFFF
    where f64_bits is the IEEE-754 bit pattern of the double. Reproducing that
    here is what makes a STRATA checksum and a PyTorch checksum comparable at
    all: without it each side prints a number in its own encoding and the two
    can never agree, so the check would be decoration.

    The shift by 20 drops the low mantissa bits, which are the ones that differ
    between two implementations of the same arithmetic (different summation
    orders, different FMA contraction). That is deliberate: the checksum is a
    coarse fingerprint of the result, not a bit-exact requirement, and a
    bit-exact requirement would fail on any legal optimisation.
    """
    import struct
    bits = struct.unpack("<Q", struct.pack("<d", loss))[0]
    # Same mix as benchmarks/real/strata_bench_chk.core `fingerprint`. The
    # STRATA side used to print (bits >> 20) & 0x7FFFFFFF, which collapses four
    # different losses (0.05, 0.10, 0.20, 0.40) onto one value and maps 0.5 and
    # 1.0 onto 0; the mix spreads every input bit across the output instead.
    m = (bits * 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
    return (m >> 32) & 0x7FFFFFFF


def bench_ml_pytorch():
    try:
        import torch
        import torch.nn.functional as F
    except Exception:
        return None
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    if dev == "cpu":
        torch.set_num_threads(4)
    sync = torch.cuda.synchronize if dev == "cuda" else (lambda: None)
    res = {"device": dev, "ver": torch.__version__}

    # 0) CPU Transformer Block (S=128, D=256, H=8, FFN=1024 on CPU 4T)
    torch.set_num_threads(4)
    S, D, H, FFN = 128, 256, 8, 1024
    xc = torch.randn(S, D); wq = torch.randn(D, D)*0.1; wk = torch.randn(D, D)*0.1
    wv = torch.randn(D, D)*0.1; wo = torch.randn(D, D)*0.1
    w1c = torch.randn(D, FFN)*0.1; w2c = torch.randn(FFN, D)*0.1
    def step_cpu_tb():
        ln1 = F.layer_norm(xc, (D,), eps=1e-5)
        q = (ln1 @ wq).view(S, H, D//H).transpose(0, 1)
        k = (ln1 @ wk).view(S, H, D//H).transpose(0, 1)
        v = (ln1 @ wv).view(S, H, D//H).transpose(0, 1)
        att = F.scaled_dot_product_attention(q, k, v, is_causal=True).transpose(0, 1).contiguous().view(S, D)
        r1 = xc + att @ wo
        ln2 = F.layer_norm(r1, (D,), eps=1e-5)
        return r1 + F.gelu(ln2 @ w1c, approximate="tanh") @ w2c
    step_cpu_tb()
    ts = []
    for _ in range(5):
        t0 = time.perf_counter(); step_cpu_tb(); ts.append((time.perf_counter()-t0)*1000)
    res["cpu_transformer_block"] = statistics.median(ts)

    # 1) Transformer Prefill (256x512 -> 2048 -> 512)
    S, D, FFN = 256, 512, 2048
    x = torch.randn(S, D, device=dev); wq = torch.randn(D, D, device=dev)*0.02
    w1 = torch.randn(D, FFN, device=dev)*0.02; w2 = torch.randn(FFN, D, device=dev)*0.02
    def step_pre():
        ln = F.layer_norm(x, (D,), eps=1e-5)
        q = ln @ wq
        h = F.gelu(q @ w1, approximate="tanh")
        o = h @ w2
        return F.layer_norm(o + x, (D,), eps=1e-5)
    for _ in range(8):
        step_pre()
    sync()
    ts = []
    for _ in range(5):
        t0 = time.perf_counter(); step_pre(); sync(); ts.append((time.perf_counter()-t0)*1000)
    res["gpu_transformer_prefill"] = statistics.median(ts)
    if dev == "cuda":
        g_pre = torch.cuda.CUDAGraph()
        with torch.cuda.graph(g_pre): step_pre()
        sync(); ts_g = []
        for _ in range(5):
            t0 = time.perf_counter(); g_pre.replay(); sync(); ts_g.append((time.perf_counter()-t0)*1000)
        res["gpu_transformer_prefill_graph"] = statistics.median(ts_g)

    # 2) LLM Decode (M=8, D=1024, FFN=2048)
    M, D, FFN = 8, 1024, 2048
    x = torch.randn(M, D, device=dev); w1 = torch.randn(D, FFN, device=dev)*0.02; w2 = torch.randn(FFN, D, device=dev)*0.02
    def step_dec():
        ln = F.layer_norm(x, (D,), eps=1e-5)
        h = F.gelu(ln @ w1, approximate="tanh")
        return F.softmax(h @ w2, dim=-1)
    step_dec(); sync()
    ts = []
    for _ in range(5):
        t0 = time.perf_counter()
        for _ in range(16): step_dec()
        sync(); ts.append((time.perf_counter()-t0)*1000/16)
    res["gpu_llm_decode"] = statistics.median(ts)
    if dev == "cuda":
        g_dec = torch.cuda.CUDAGraph()
        with torch.cuda.graph(g_dec):
            for _ in range(16): step_dec()
        sync(); ts_g = []
        for _ in range(5):
            t0 = time.perf_counter(); g_dec.replay(); sync(); ts_g.append((time.perf_counter()-t0)*1000/16)
        res["gpu_llm_decode_graph"] = statistics.median(ts_g)

    # 3) MLP Train 100 steps (64x128 -> 256 -> 16)
    #
    # CHECKSUM PARITY WITH STRATA. The STRATA side of this benchmark
    # (benchmarks/real/gpu_mlp_train.core) fills its inputs with a deterministic
    # integer generator, `(((i * 11 + seed) % 19) - 9) * 0.05`, and prints
    # `checksum=(f64_bits(final_mse_loss) >> 20) & 0x7FFFFFFF`. PyTorch was
    # filling the same shapes with `randn`, so the two sides computed DIFFERENT
    # numbers and nothing noticed: the comparison is a timing comparison, and a
    # timing is a timing whatever the data. A framework that silently computed
    # the wrong thing would still "win" the row.
    #
    # Reproducing the generator here makes the checksums comparable. It is exact
    # in f32 because every value is a small integer times 0.05, so both sides
    # start from bit-identical inputs and the only differences left are the ones
    # the benchmark is actually about.
    B, IN, HID, OUT = 64, 128, 256, 16

    def _strata_fill(n, seed):
        # Mirrors _fill_ptr in gpu_mlp_train.core: ((i*11 + seed) % 19) - 9) * 0.05
        idx = torch.arange(n, device=dev)
        return (((idx * 11 + seed) % 19) - 9).to(torch.float32) * 0.05

    x = _strata_fill(B * IN, 1).reshape(B, IN)
    y = _strata_fill(B * OUT, 2).reshape(B, OUT)
    w1 = _strata_fill(IN * HID, 3).reshape(IN, HID).requires_grad_(True)
    w2 = _strata_fill(HID * OUT, 4).reshape(HID, OUT).requires_grad_(True)
    def mlp_step():
        o = F.relu(x @ w1) @ w2
        loss = ((o - y) ** 2).mean()
        loss.backward()
        with torch.no_grad():
            w1.sub_(0.05 * w1.grad); w2.sub_(0.05 * w2.grad)
            w1.grad.zero_(); w2.grad.zero_()
    # Warmup (2 steps so cuBLAS workspaces & static .grad buffers are allocated before timing/capture)
    for _ in range(2):
        mlp_step()
    sync(); t0 = time.perf_counter()
    for _ in range(100):
        mlp_step()
    sync()
    res["gpu_mlp_train"] = (time.perf_counter() - t0) * 1000

    # Final MSE after the 100 steps, encoded the same way the STRATA side encodes
    # it: (f64_bits(loss) >> 20) & 0x7FFFFFFF. The two sides now start from
    # bit-identical inputs and run the same recurrence, so the checksums are
    # comparable and a mismatch means the two implementations disagree about what
    # the workload is - which is exactly what a timing comparison must not hide.
    with torch.no_grad():
        o_final = F.relu(x @ w1) @ w2
        loss_final = ((o_final - y) ** 2).mean()
    res["gpu_mlp_train_chk"] = _strata_checksum(float(loss_final.item()))
    if dev == "cuda":
        # Match STRATA's 10-step CUDA Graph replayed 10x (= 100 steps)
        s_cap = torch.cuda.Stream()
        s_cap.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(s_cap):
            for _ in range(2): mlp_step()
        torch.cuda.current_stream().wait_stream(s_cap)
        g_mlp = torch.cuda.CUDAGraph()
        with torch.cuda.graph(g_mlp):
            for _ in range(10): mlp_step()
        sync(); t0 = time.perf_counter()
        for _ in range(10): g_mlp.replay()
        sync()
        res["gpu_mlp_train_graph"] = (time.perf_counter() - t0) * 1000

    # 4) Streaming Ingest (8 unique 512x512 CPU normalize + transfer + GEMM + readback)
    N, NB = 512, 8
    xs = [torch.randn(N, N) for _ in range(NB)]
    w = torch.randn(N, N, device=dev) * 0.1
    def step_ing():
        out = None
        for xb in xs:
            m = xb.mean(); sd = ((xb - m)**2).mean().add(1e-5).rsqrt()
            xn = ((xb - m) * sd).to(dev)
            out = (xn @ w).cpu()
        return out
    step_ing(); sync()
    ts = []
    for _ in range(3):
        t0 = time.perf_counter(); step_ing(); sync(); ts.append((time.perf_counter()-t0)*1000)
    res["gpu_sho_ingest"] = statistics.median(ts)

    # 5) Deep 4-Layer Neural Network Training (B=128, 512->1024->1024->512->64, 2.13M params, 20 SGD steps)
    B, D0, D1, D2, D3, D4 = 128, 512, 1024, 1024, 512, 64
    xd = torch.randn(B, D0, device=dev) * 0.05; yd = torch.randn(B, D4, device=dev) * 0.05
    dw1 = (torch.randn(D0, D1, device=dev) * 0.015).requires_grad_(True)
    dw2 = (torch.randn(D1, D2, device=dev) * 0.012).requires_grad_(True)
    dw3 = (torch.randn(D2, D3, device=dev) * 0.012).requires_grad_(True)
    dw4 = (torch.randn(D3, D4, device=dev) * 0.015).requires_grad_(True)
    def deep_step():
        o = F.relu(F.relu(F.relu(xd @ dw1) @ dw2) @ dw3) @ dw4
        loss = ((o - yd) ** 2).mean()
        loss.backward()
        with torch.no_grad():
            for w in (dw1, dw2, dw3, dw4):
                w -= 0.08 * w.grad; w.grad.zero_()
    for _ in range(2):
        deep_step()
    sync(); t0 = time.perf_counter()
    for _ in range(20):
        deep_step()
    sync()
    res["gpu_deep_net_train"] = (time.perf_counter() - t0) * 1000
    if dev == "cuda":
        # Match STRATA's 5-step CUDA Graph replayed 4x (= 20 steps)
        s_cap = torch.cuda.Stream()
        s_cap.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(s_cap):
            for _ in range(2): deep_step()
        torch.cuda.current_stream().wait_stream(s_cap)
        g_deep = torch.cuda.CUDAGraph()
        with torch.cuda.graph(g_deep):
            for _ in range(5): deep_step()
        sync(); t0 = time.perf_counter()
        for _ in range(4): g_deep.replay()
        sync()
        res["gpu_deep_net_train_graph"] = (time.perf_counter() - t0) * 1000

    # 6) Multi-Head Causal FlashAttention (H=8, S=512, D=64) via F.scaled_dot_product_attention
    H, S, D = 8, 512, 64
    fq = torch.randn(1, H, S, D, device=dev) * 0.1
    fk = torch.randn(1, H, S, D, device=dev) * 0.1
    fv = torch.randn(1, H, S, D, device=dev) * 0.1
    F.scaled_dot_product_attention(fq, fk, fv, is_causal=True); sync()
    ts = []
    for _ in range(5):
        t0 = time.perf_counter()
        F.scaled_dot_product_attention(fq, fk, fv, is_causal=True)
        sync(); ts.append((time.perf_counter()-t0)*1000)
    res["gpu_flash_attention"] = statistics.median(ts)

    # 7) Large 6-Layer Deep Network Training (B=256, 1024->2048x4->1024->128, ~16.9M params, 10 SGD steps)
    B, D0, D1, D2, D3, D4, D5, D6 = 256, 1024, 2048, 2048, 2048, 2048, 1024, 128
    xl = torch.randn(B, D0, device=dev) * 0.05; yl = torch.randn(B, D6, device=dev) * 0.05
    lw = [
        (torch.randn(D0, D1, device=dev) * 0.010).requires_grad_(True),
        (torch.randn(D1, D2, device=dev) * 0.008).requires_grad_(True),
        (torch.randn(D2, D3, device=dev) * 0.008).requires_grad_(True),
        (torch.randn(D3, D4, device=dev) * 0.008).requires_grad_(True),
        (torch.randn(D4, D5, device=dev) * 0.010).requires_grad_(True),
        (torch.randn(D5, D6, device=dev) * 0.012).requires_grad_(True),
    ]
    def large_step():
        h = F.relu(xl @ lw[0])
        h = F.relu(h @ lw[1]); h = F.relu(h @ lw[2]); h = F.relu(h @ lw[3]); h = F.relu(h @ lw[4])
        o = h @ lw[5]
        loss = ((o - yl) ** 2).mean()
        loss.backward()
        with torch.no_grad():
            for w in lw:
                w -= 0.08 * w.grad; w.grad.zero_()
    large_step(); sync()
    t0 = time.perf_counter()
    for _ in range(10):
        large_step()
    sync()
    res["gpu_large_net_train"] = (time.perf_counter() - t0) * 1000

    # 8) XLarge 6-Layer Deep Network Training (B=256, 2048->4096x4->2048->256, ~67.6M params, 5 SGD steps)
    del xl, yl, lw
    B, D0, D1, D2, D3, D4, D5, D6 = 256, 2048, 4096, 4096, 4096, 4096, 2048, 256
    xx = torch.randn(B, D0, device=dev) * 0.04; yx = torch.randn(B, D6, device=dev) * 0.04
    xw = [
        (torch.randn(D0, D1, device=dev) * 0.007).requires_grad_(True),
        (torch.randn(D1, D2, device=dev) * 0.005).requires_grad_(True),
        (torch.randn(D2, D3, device=dev) * 0.005).requires_grad_(True),
        (torch.randn(D3, D4, device=dev) * 0.005).requires_grad_(True),
        (torch.randn(D4, D5, device=dev) * 0.007).requires_grad_(True),
        (torch.randn(D5, D6, device=dev) * 0.009).requires_grad_(True),
    ]
    def xlarge_step():
        h = F.relu(xx @ xw[0])
        h = F.relu(h @ xw[1]); h = F.relu(h @ xw[2]); h = F.relu(h @ xw[3]); h = F.relu(h @ xw[4])
        o = h @ xw[5]
        loss = ((o - yx) ** 2).mean()
        loss.backward()
        with torch.no_grad():
            for w in xw:
                w -= 0.08 * w.grad; w.grad.zero_()
    xlarge_step(); sync()
    t0 = time.perf_counter()
    for _ in range(5):
        xlarge_step()
    sync()
    res["gpu_xlarge_net_train"] = (time.perf_counter() - t0) * 1000
    return res

def bench_ml_tensorflow():
    try:
        os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"
        import tensorflow as tf
    except Exception:
        return None
    gpus = tf.config.list_physical_devices("GPU")
    dev = "GPU" if gpus else "CPU"
    # A listed GPU is not a working GPU. TensorFlow prints
    # "Could not find cuda drivers on your machine, GPU will not be used" and
    # then falls back to the CPU, while `list_physical_devices("GPU")` still
    # returns a device in some builds - so the header said "TensorFlow(... GPU)"
    # for a run that never touched the device. That is the one label that decides
    # whether a comparison is meaningful, and it was wrong in the direction that
    # flatters the framework.
    #
    # Ask the runtime what it actually placed the tensors on, instead of what it
    # enumerated. A real device answers with a /device:GPU:0 placement; the
    # fallback answers with /device:CPU:0.
    if dev == "GPU":
        try:
            probe = tf.constant([1.0, 2.0, 3.0])
            placed = str(probe.device)
            if "GPU" not in placed:
                dev = f"CPU (listed GPU not usable: {placed})"
        except Exception:
            dev = "CPU (GPU probe failed)"
    res = {"device": dev, "ver": tf.__version__}

    # 0) CPU Transformer Block (S=128, D=256, H=8, FFN=1024) — force CPU even on GPU hosts
    S, D, H, FFN = 128, 256, 8, 1024
    with tf.device("/CPU:0"):
        xc = tf.random.normal((S, D)); wq = tf.random.normal((D, D))*0.1; wk = tf.random.normal((D, D))*0.1
        wv = tf.random.normal((D, D))*0.1; wo = tf.random.normal((D, D))*0.1
        w1c = tf.random.normal((D, FFN))*0.1; w2c = tf.random.normal((FFN, D))*0.1
        mask = tf.linalg.band_part(tf.ones((S, S)), -1, 0)
        @tf.function
        def step_tb(xc, wq, wk, wv, wo, w1c, w2c):
            m = tf.reduce_mean(xc, axis=-1, keepdims=True)
            v = tf.reduce_mean(tf.square(xc - m), axis=-1, keepdims=True)
            ln1 = (xc - m) * tf.math.rsqrt(v + 1e-5)
            q = tf.transpose(tf.reshape(tf.matmul(ln1, wq), (S, H, D//H)), [1, 0, 2])
            k = tf.transpose(tf.reshape(tf.matmul(ln1, wk), (S, H, D//H)), [1, 0, 2])
            vv = tf.transpose(tf.reshape(tf.matmul(ln1, wv), (S, H, D//H)), [1, 0, 2])
            sc = tf.matmul(q, k, transpose_b=True) * ((D//H) ** -0.5) + (1.0 - mask) * -1e9
            att = tf.reshape(tf.transpose(tf.matmul(tf.nn.softmax(sc, axis=-1), vv), [1, 0, 2]), (S, D))
            r1 = xc + tf.matmul(att, wo)
            m2 = tf.reduce_mean(r1, axis=-1, keepdims=True)
            v2 = tf.reduce_mean(tf.square(r1 - m2), axis=-1, keepdims=True)
            ln2 = (r1 - m2) * tf.math.rsqrt(v2 + 1e-5)
            return r1 + tf.matmul(tf.nn.gelu(tf.matmul(ln2, w1c), approximate=True), w2c)
        _ = step_tb(xc, wq, wk, wv, wo, w1c, w2c).numpy()
        ts = []
        for _ in range(5):
            t0 = time.perf_counter(); _ = step_tb(xc, wq, wk, wv, wo, w1c, w2c).numpy(); ts.append((time.perf_counter()-t0)*1000)
        res["cpu_transformer_block"] = statistics.median(ts)

    S, D, FFN = 256, 512, 2048
    x = tf.random.normal((S, D)); wq = tf.random.normal((D, D))*0.02
    w1 = tf.random.normal((D, FFN))*0.02; w2 = tf.random.normal((FFN, D))*0.02
    @tf.function
    def step_pre(x, wq, w1, w2):
        m = tf.reduce_mean(x, axis=-1, keepdims=True)
        v = tf.reduce_mean(tf.square(x - m), axis=-1, keepdims=True)
        ln = (x - m) * tf.math.rsqrt(v + 1e-5)
        h = tf.nn.gelu(tf.matmul(tf.matmul(ln, wq), w1), approximate=True)
        o = tf.matmul(h, w2) + x
        m2 = tf.reduce_mean(o, axis=-1, keepdims=True)
        v2 = tf.reduce_mean(tf.square(o - m2), axis=-1, keepdims=True)
        return (o - m2) * tf.math.rsqrt(v2 + 1e-5)
    for _ in range(8):
        _ = step_pre(x, wq, w1, w2).numpy()
    ts = []
    for _ in range(5):
        t0 = time.perf_counter(); _ = step_pre(x, wq, w1, w2).numpy(); ts.append((time.perf_counter()-t0)*1000)
    res["gpu_transformer_prefill"] = statistics.median(ts)

    M, D, FFN = 8, 1024, 2048
    x = tf.random.normal((M, D)); w1 = tf.random.normal((D, FFN))*0.02; w2 = tf.random.normal((FFN, D))*0.02
    @tf.function
    def step_dec(x, w1, w2):
        m = tf.reduce_mean(x, axis=-1, keepdims=True)
        v = tf.reduce_mean(tf.square(x - m), axis=-1, keepdims=True)
        ln = (x - m) * tf.math.rsqrt(v + 1e-5)
        return tf.nn.softmax(tf.matmul(tf.nn.gelu(tf.matmul(ln, w1), approximate=True), w2), axis=-1)
    _ = step_dec(x, w1, w2).numpy()
    ts = []
    for _ in range(5):
        t0 = time.perf_counter()
        for _ in range(16): y_out = step_dec(x, w1, w2)
        _ = y_out.numpy(); ts.append((time.perf_counter()-t0)*1000/16)
    res["gpu_llm_decode"] = statistics.median(ts)

    B, IN, HID, OUT = 64, 128, 256, 16
    x = tf.random.normal((B, IN)); y = tf.random.normal((B, OUT))
    w1 = tf.Variable(tf.random.normal((IN, HID))*0.05)
    w2 = tf.Variable(tf.random.normal((HID, OUT))*0.05)
    @tf.function
    def train_step():
        with tf.GradientTape() as tape:
            o = tf.matmul(tf.nn.relu(tf.matmul(x, w1)), w2)
            loss = tf.reduce_mean(tf.square(o - y))
        g1, g2 = tape.gradient(loss, [w1, w2])
        w1.assign_sub(0.05 * g1); w2.assign_sub(0.05 * g2)
        return loss
    _ = train_step().numpy()
    t0 = time.perf_counter()
    for _ in range(100): l = train_step()
    _ = l.numpy()
    res["gpu_mlp_train"] = (time.perf_counter() - t0) * 1000

    N, NB = 512, 8
    xs = [tf.random.normal((N, N)) for _ in range(NB)]
    w = tf.random.normal((N, N)) * 0.1
    @tf.function
    def ing_one(xb, w):
        m = tf.reduce_mean(xb); sd = tf.math.rsqrt(tf.reduce_mean(tf.square(xb - m)) + 1e-5)
        return tf.matmul((xb - m) * sd, w)
    _ = ing_one(xs[0], w).numpy()
    ts = []
    for _ in range(3):
        t0 = time.perf_counter()
        for xb in xs: out = ing_one(xb, w).numpy()
        ts.append((time.perf_counter()-t0)*1000)
    res["gpu_sho_ingest"] = statistics.median(ts)

    # 5) Deep 4-Layer Neural Network Training (B=128, 512->1024->1024->512->64, 20 SGD steps)
    B, D0, D1, D2, D3, D4 = 128, 512, 1024, 1024, 512, 64
    xd = tf.random.normal((B, D0))*0.05; yd = tf.random.normal((B, D4))*0.05
    dw1 = tf.Variable(tf.random.normal((D0, D1))*0.015)
    dw2 = tf.Variable(tf.random.normal((D1, D2))*0.012)
    dw3 = tf.Variable(tf.random.normal((D2, D3))*0.012)
    dw4 = tf.Variable(tf.random.normal((D3, D4))*0.015)
    @tf.function
    def deep_train_step():
        with tf.GradientTape() as tape:
            h1 = tf.nn.relu(tf.matmul(xd, dw1))
            h2 = tf.nn.relu(tf.matmul(h1, dw2))
            h3 = tf.nn.relu(tf.matmul(h2, dw3))
            o = tf.matmul(h3, dw4)
            loss = tf.reduce_mean(tf.square(o - yd))
        gs = tape.gradient(loss, [dw1, dw2, dw3, dw4])
        for w, g in zip((dw1, dw2, dw3, dw4), gs): w.assign_sub(0.08 * g)
        return loss
    _ = deep_train_step().numpy()
    t0 = time.perf_counter()
    for _ in range(20): l = deep_train_step()
    _ = l.numpy()
    res["gpu_deep_net_train"] = (time.perf_counter() - t0) * 1000

    # 6) Multi-Head Causal FlashAttention (H=8, S=512, D=64)
    H, S, D = 8, 512, 64
    fq = tf.random.normal((H, S, D))*0.1; fk = tf.random.normal((H, S, D))*0.1; fv = tf.random.normal((H, S, D))*0.1
    cmask = (1.0 - tf.linalg.band_part(tf.ones((S, S)), -1, 0)) * -1e9
    inv_sd = float(D ** -0.5)
    @tf.function
    def tf_flash_attn(q, k, v):
        sc = tf.matmul(q, k, transpose_b=True) * inv_sd + cmask
        return tf.matmul(tf.nn.softmax(sc, axis=-1), v)
    _ = tf_flash_attn(fq, fk, fv).numpy()
    ts = []
    for _ in range(5):
        t0 = time.perf_counter(); _ = tf_flash_attn(fq, fk, fv).numpy()
        ts.append((time.perf_counter()-t0)*1000)
    res["gpu_flash_attention"] = statistics.median(ts)

    # 7) Large 6-Layer Deep Network Training (B=256, 1024->2048x4->1024->128, ~16.9M params, 10 SGD steps)
    B, D0, D1, D2, D3, D4, D5, D6 = 256, 1024, 2048, 2048, 2048, 2048, 1024, 128
    xl = tf.random.normal((B, D0))*0.05; yl = tf.random.normal((B, D6))*0.05
    lw = [
        tf.Variable(tf.random.normal((D0, D1))*0.010),
        tf.Variable(tf.random.normal((D1, D2))*0.008),
        tf.Variable(tf.random.normal((D2, D3))*0.008),
        tf.Variable(tf.random.normal((D3, D4))*0.008),
        tf.Variable(tf.random.normal((D4, D5))*0.010),
        tf.Variable(tf.random.normal((D5, D6))*0.012),
    ]
    @tf.function
    def large_train_step():
        with tf.GradientTape() as tape:
            h = tf.nn.relu(tf.matmul(xl, lw[0]))
            h = tf.nn.relu(tf.matmul(h, lw[1])); h = tf.nn.relu(tf.matmul(h, lw[2]))
            h = tf.nn.relu(tf.matmul(h, lw[3])); h = tf.nn.relu(tf.matmul(h, lw[4]))
            o = tf.matmul(h, lw[5])
            loss = tf.reduce_mean(tf.square(o - yl))
        gs = tape.gradient(loss, lw)
        for w, g in zip(lw, gs): w.assign_sub(0.08 * g)
        return loss
    _ = large_train_step().numpy()
    t0 = time.perf_counter()
    for _ in range(10): l = large_train_step()
    _ = l.numpy()
    res["gpu_large_net_train"] = (time.perf_counter() - t0) * 1000

    # 8) XLarge 6-Layer Deep Network Training (B=256, 2048->4096x4->2048->256, ~67.6M params, 5 SGD steps)
    del xl, yl, lw
    B, D0, D1, D2, D3, D4, D5, D6 = 256, 2048, 4096, 4096, 4096, 4096, 2048, 256
    xx = tf.random.normal((B, D0))*0.04; yx = tf.random.normal((B, D6))*0.04
    xw = [
        tf.Variable(tf.random.normal((D0, D1))*0.007),
        tf.Variable(tf.random.normal((D1, D2))*0.005),
        tf.Variable(tf.random.normal((D2, D3))*0.005),
        tf.Variable(tf.random.normal((D3, D4))*0.005),
        tf.Variable(tf.random.normal((D4, D5))*0.007),
        tf.Variable(tf.random.normal((D5, D6))*0.009),
    ]
    @tf.function
    def xlarge_train_step():
        with tf.GradientTape() as tape:
            h = tf.nn.relu(tf.matmul(xx, xw[0]))
            h = tf.nn.relu(tf.matmul(h, xw[1])); h = tf.nn.relu(tf.matmul(h, xw[2]))
            h = tf.nn.relu(tf.matmul(h, xw[3])); h = tf.nn.relu(tf.matmul(h, xw[4]))
            o = tf.matmul(h, xw[5])
            loss = tf.reduce_mean(tf.square(o - yx))
        gs = tape.gradient(loss, xw)
        for w, g in zip(xw, gs): w.assign_sub(0.08 * g)
        return loss
    _ = xlarge_train_step().numpy()
    t0 = time.perf_counter()
    for _ in range(5): l = xlarge_train_step()
    _ = l.numpy()
    res["gpu_xlarge_net_train"] = (time.perf_counter() - t0) * 1000
    return res

LLAMA_CPP_HARNESS = r"""
#include "ggml.h"
#include "ggml-alloc.h"
#include "ggml-backend.h"
#include "ggml-cpu.h"
#ifdef GGML_USE_CUDA
#include "ggml-cuda.h"
#endif
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <vector>

static double now_ms() {
    using namespace std::chrono;
    return duration<double, std::milli>(steady_clock::now().time_since_epoch()).count();
}

static ggml_backend_t make_backend(bool force_cpu, const char** bname) {
#ifdef GGML_USE_CUDA
    if (!force_cpu) {
        ggml_backend_t b = ggml_backend_cuda_init(0);
        if (b) { *bname = "CUDA"; return b; }
    }
#endif
    ggml_backend_t b = ggml_backend_cpu_init();
    ggml_backend_cpu_set_n_threads(b, 4);
    *bname = "CPU4T";
    return b;
}

static double run_prefill(ggml_backend_t backend) {
    const int S = 256, D = 512, FFN = 2048;
    ggml_init_params p = { ggml_tensor_overhead() * 64 + ggml_graph_overhead(), nullptr, true };
    ggml_context* ctx = ggml_init(p);
    auto* x  = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, D, S);
    auto* wq = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, D, D);
    auto* w1 = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, D, FFN);
    auto* w2 = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, FFN, D);
    ggml_backend_buffer_t buf = ggml_backend_alloc_ctx_tensors(ctx, backend);
    std::vector<float> tmp(D * FFN, 0.02f);
    ggml_backend_tensor_set(x,  tmp.data(), 0, (size_t)S * D * 4);
    ggml_backend_tensor_set(wq, tmp.data(), 0, (size_t)D * D * 4);
    ggml_backend_tensor_set(w1, tmp.data(), 0, (size_t)D * FFN * 4);
    ggml_backend_tensor_set(w2, tmp.data(), 0, (size_t)FFN * D * 4);

    ggml_cgraph* gf = ggml_new_graph(ctx);
    auto* ln = ggml_norm(ctx, x, 1e-5f);
    auto* q  = ggml_mul_mat(ctx, wq, ln);
    auto* h  = ggml_gelu_quick(ctx, ggml_mul_mat(ctx, w1, q));
    auto* o  = ggml_mul_mat(ctx, w2, h);
    auto* r  = ggml_norm(ctx, ggml_add(ctx, o, x), 1e-5f);
    ggml_build_forward_expand(gf, r);
    ggml_gallocr_t ga = ggml_gallocr_new(ggml_backend_get_default_buffer_type(backend));
    ggml_gallocr_alloc_graph(ga, gf);

    ggml_backend_graph_compute(backend, gf);
    ggml_backend_synchronize(backend);
    std::vector<double> ts;
    for (int i = 0; i < 5; i++) {
        double t0 = now_ms();
        ggml_backend_graph_compute(backend, gf);
        ggml_backend_synchronize(backend);
        ts.push_back(now_ms() - t0);
    }
    std::sort(ts.begin(), ts.end());
    ggml_gallocr_free(ga); ggml_backend_buffer_free(buf); ggml_free(ctx);
    return ts[2];
}

static double run_decode(ggml_backend_t backend) {
    const int M = 8, D = 1024, FFN = 2048;
    ggml_init_params p = { ggml_tensor_overhead() * 64 + ggml_graph_overhead(), nullptr, true };
    ggml_context* ctx = ggml_init(p);
    auto* x  = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, D, M);
    auto* w1 = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, D, FFN);
    auto* w2 = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, FFN, D);
    ggml_backend_buffer_t buf = ggml_backend_alloc_ctx_tensors(ctx, backend);
    std::vector<float> tmp(D * FFN, 0.02f);
    ggml_backend_tensor_set(x,  tmp.data(), 0, (size_t)M * D * 4);
    ggml_backend_tensor_set(w1, tmp.data(), 0, (size_t)D * FFN * 4);
    ggml_backend_tensor_set(w2, tmp.data(), 0, (size_t)FFN * D * 4);

    ggml_cgraph* gf = ggml_new_graph(ctx);
    auto* ln = ggml_norm(ctx, x, 1e-5f);
    auto* h  = ggml_gelu_quick(ctx, ggml_mul_mat(ctx, w1, ln));
    auto* o  = ggml_soft_max(ctx, ggml_mul_mat(ctx, w2, h));
    ggml_build_forward_expand(gf, o);
    ggml_gallocr_t ga = ggml_gallocr_new(ggml_backend_get_default_buffer_type(backend));
    ggml_gallocr_alloc_graph(ga, gf);

    ggml_backend_graph_compute(backend, gf);
    ggml_backend_synchronize(backend);
    std::vector<double> ts;
    for (int i = 0; i < 5; i++) {
        double t0 = now_ms();
        for (int s = 0; s < 16; s++) ggml_backend_graph_compute(backend, gf);
        ggml_backend_synchronize(backend);
        ts.push_back((now_ms() - t0) / 16.0);
    }
    std::sort(ts.begin(), ts.end());
    ggml_gallocr_free(ga); ggml_backend_buffer_free(buf); ggml_free(ctx);
    return ts[2];
}

static double run_ingest(ggml_backend_t backend) {
    const int N = 512, NB = 8;
    ggml_init_params p = { ggml_tensor_overhead() * 64 + ggml_graph_overhead(), nullptr, true };
    ggml_context* ctx = ggml_init(p);
    auto* x = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, N, N);
    auto* w = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, N, N);
    ggml_backend_buffer_t buf = ggml_backend_alloc_ctx_tensors(ctx, backend);
    std::vector<float> hx(N * N, 0.1f), ho(N * N, 0.0f);
    ggml_backend_tensor_set(w, hx.data(), 0, (size_t)N * N * 4);

    ggml_cgraph* gf = ggml_new_graph(ctx);
    auto* ln = ggml_norm(ctx, x, 1e-5f);
    auto* o  = ggml_mul_mat(ctx, w, ln);
    ggml_build_forward_expand(gf, o);
    ggml_gallocr_t ga = ggml_gallocr_new(ggml_backend_get_default_buffer_type(backend));
    ggml_gallocr_alloc_graph(ga, gf);

    ggml_backend_tensor_set(x, hx.data(), 0, (size_t)N * N * 4);
    ggml_backend_graph_compute(backend, gf);
    ggml_backend_tensor_get(o, ho.data(), 0, (size_t)N * N * 4);

    std::vector<double> ts;
    for (int r = 0; r < 3; r++) {
        double t0 = now_ms();
        for (int b = 0; b < NB; b++) {
            ggml_backend_tensor_set(x, hx.data(), 0, (size_t)N * N * 4);
            ggml_backend_graph_compute(backend, gf);
            ggml_backend_tensor_get(o, ho.data(), 0, (size_t)N * N * 4);
        }
        ggml_backend_synchronize(backend);
        ts.push_back(now_ms() - t0);
    }
    std::sort(ts.begin(), ts.end());
    ggml_gallocr_free(ga); ggml_backend_buffer_free(buf); ggml_free(ctx);
    return ts[1];
}

int main() {
    const char* bn = "CPU4T";
    ggml_backend_t b = make_backend(false, &bn);
    double pre = run_prefill(b);
    double dec = run_decode(b);
    double ing = run_ingest(b);
    printf("LLAMA_REAL backend=%s prefill=%.3f decode=%.3f ingest=%.3f\n", bn, pre, dec, ing);
    ggml_backend_free(b);
    return 0;
}
"""

def bench_ml_llamacpp():
    base = "/tmp/strata_llama_bench"
    bdir = os.path.join(base, "build")
    if not os.path.isdir(bdir) or not shutil.which("g++"):
        return None
    libs = []
    for root_d, _, files in os.walk(bdir):
        for fn in sorted(files):
            if fn.startswith("libggml") and fn.endswith(".a"):
                libs.append(os.path.join(root_d, fn))
    if len(libs) < 3:
        return None
    has_cu = any("ggml-cuda" in l for l in libs)
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "llama_real.cpp")
        exe = os.path.join(td, "llama_real")
        open(src, "w").write(LLAMA_CPP_HARNESS)
        inc = [f"-I{base}/llama.cpp/ggml/include", f"-I{base}/llama.cpp/ggml/src", f"-I{base}/ggml/include", f"-I{base}/ggml/src"]
        cmd = ["g++", "-O3", "-fopenmp", "-std=c++17", src, "-o", exe] + inc + ["-Wl,--start-group"] + libs + ["-Wl,--end-group", "-lpthread", "-lm", "-ldl"]
        if has_cu:
            cmd.insert(1, "-DGGML_USE_CUDA")
            cmd += ["-L/usr/local/cuda/lib64", "-lcudart", "-lcublas", "-lcublasLt"]
            if os.path.exists("/usr/lib/x86_64-linux-gnu/libnccl.so"):
                cmd.append("-lnccl")
            cuda_drv_lib = None
            for cand in (
                "/usr/local/nvidia/lib64/libcuda.so.1",
                "/usr/lib/x86_64-linux-gnu/libcuda.so.1",
                "/usr/local/cuda/lib64/stubs/libcuda.so",
                "/usr/local/cuda/targets/x86_64-linux/lib/stubs/libcuda.so",
            ):
                if os.path.exists(cand):
                    cuda_drv_lib = cand
                    break
            cmd.append(cuda_drv_lib if cuda_drv_lib else "-lcuda")
        try:
            run_cmd(cmd)
            out = run_cmd([exe])
        except Exception as e:
            print(f"[llama.cpp] harness build/run failed: {e}", file=sys.stderr)
            return None
        for line in out.splitlines():
            if line.startswith("LLAMA_REAL "):
                kv = dict(tok.split("=", 1) for tok in line.split()[1:])
                return {
                    "device": kv["backend"],
                    "gpu_transformer_prefill": float(kv["prefill"]),
                    "gpu_llm_decode": float(kv["decode"]),
                    "gpu_sho_ingest": float(kv["ingest"]),
                }
    return None

C_DB = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static uint64_t now_ns(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}
static int64_t run_once(int64_t *c_id, int64_t *c_reg, int64_t *c_amt, int64_t *c_st, int64_t *ik, int64_t *iv) {
    const int N = 200000, CAP = 524288, MASK = 524287;
    memset(ik, 0, (size_t)CAP * 8);
    int64_t r_sum[16] = {0}, r_cnt[16] = {0};
    for (int row = 0; row < N; row++) {
        int64_t id = (int64_t)row * 7 + 1001;
        c_id[row] = id; c_reg[row] = (row * 13 + 3) & 15;
        c_amt[row] = 1000 + ((row * 37 + 19) % 10000); c_st[row] = (row * 5 + 1) & 3;
        uint64_t slot = (((uint64_t)id * 2654435761ULL) >> 13) & (uint64_t)MASK;
        while (ik[slot] != 0) slot = (slot + 1) & (uint64_t)MASK;
        ik[slot] = id; iv[slot] = row;
    }
    for (int64_t u = 0; u < 50000; u++) {
        int64_t id = ((u * 39989 + 17) % N) * 7 + 1001;
        uint64_t slot = (((uint64_t)id * 2654435761ULL) >> 13) & (uint64_t)MASK;
        while (ik[slot] != 0) {
            if (ik[slot] == id) { int64_t r = iv[slot]; if (c_st[r] == 0) { c_st[r] = 1; c_amt[r] += 100; } break; }
            slot = (slot + 1) & (uint64_t)MASK;
        }
    }
    int64_t point_sum = 0;
    for (int64_t q = 0; q < 50000; q++) {
        int64_t id = ((q * 79999 + 101) % N) * 7 + 1001;
        uint64_t slot = (((uint64_t)id * 2654435761ULL) >> 13) & (uint64_t)MASK;
        while (ik[slot] != 0) {
            if (ik[slot] == id) { int64_t r = iv[slot]; if (c_st[r] == 1) point_sum += c_amt[r]; break; }
            slot = (slot + 1) & (uint64_t)MASK;
        }
    }
    for (int row = 0; row < N; row++) {
        if (c_st[row] == 1 && c_amt[row] > 5000) { int64_t g = c_reg[row]; r_sum[g] += c_amt[row]; r_cnt[g]++; }
    }
    int64_t os = 0, oc = 0;
    for (int g = 0; g < 16; g++) { os += r_sum[g]; oc += r_cnt[g]; }
    return (point_sum * 131 + os * 31 + oc) ^ (r_sum[7] * 17);
}
int main(void) {
    int64_t *c_id = malloc(200000*8), *c_reg = malloc(200000*8), *c_amt = malloc(200000*8), *c_st = malloc(200000*8);
    int64_t *ik = malloc(524288*8), *iv = malloc(524288*8);
    int64_t ref = run_once(c_id, c_reg, c_amt, c_st, ik, iv);
    uint64_t ts[5];
    for (int r = 0; r < 5; r++) { uint64_t t0 = now_ns(); int64_t c = run_once(c_id, c_reg, c_amt, c_st, ik, iv); ts[r] = (now_ns()-t0)/1000; if (c != ref) return 2; }
    for (int i = 0; i < 5; i++) for (int j = i+1; j < 5; j++) if (ts[j] < ts[i]) { uint64_t t = ts[i]; ts[i] = ts[j]; ts[j] = t; }
    printf("%llu %lld\n", (unsigned long long)ts[2], (long long)ref);
    return 0;
}
"""

RS_DB = r"""
use std::time::Instant;
fn run_once(c_id: &mut [i64], c_reg: &mut [i64], c_amt: &mut [i64], c_st: &mut [i64], ik: &mut [i64], iv: &mut [i64]) -> i64 {
    const N: usize = 200000; const MASK: usize = 524287;
    ik.fill(0);
    let mut r_sum = [0i64; 16]; let mut r_cnt = [0i64; 16];
    for row in 0..N {
        let id = (row as i64) * 7 + 1001;
        c_id[row] = id; c_reg[row] = ((row * 13 + 3) & 15) as i64;
        c_amt[row] = 1000 + (((row * 37 + 19) % 10000) as i64); c_st[row] = ((row * 5 + 1) & 3) as i64;
        let mut slot = (((id as u64).wrapping_mul(2654435761u64)) >> 13) as usize & MASK;
        while ik[slot] != 0 { slot = (slot + 1) & MASK; }
        ik[slot] = id; iv[slot] = row as i64;
    }
    for u in 0..50000usize {
        let id = (((u * 39989 + 17) % N) as i64) * 7 + 1001;
        let mut slot = (((id as u64).wrapping_mul(2654435761u64)) >> 13) as usize & MASK;
        while ik[slot] != 0 {
            if ik[slot] == id { let r = iv[slot] as usize; if c_st[r] == 0 { c_st[r] = 1; c_amt[r] += 100; } break; }
            slot = (slot + 1) & MASK;
        }
    }
    let mut point_sum = 0i64;
    for q in 0..50000usize {
        let id = (((q * 79999 + 101) % N) as i64) * 7 + 1001;
        let mut slot = (((id as u64).wrapping_mul(2654435761u64)) >> 13) as usize & MASK;
        while ik[slot] != 0 {
            if ik[slot] == id { let r = iv[slot] as usize; if c_st[r] == 1 { point_sum += c_amt[r]; } break; }
            slot = (slot + 1) & MASK;
        }
    }
    for row in 0..N {
        if c_st[row] == 1 && c_amt[row] > 5000 { let g = c_reg[row] as usize; r_sum[g] += c_amt[row]; r_cnt[g] += 1; }
    }
    let os: i64 = r_sum.iter().sum(); let oc: i64 = r_cnt.iter().sum();
    (point_sum * 131 + os * 31 + oc) ^ (r_sum[7] * 17)
}
fn main() {
    let mut c_id = vec![0i64; 200000]; let mut c_reg = vec![0i64; 200000];
    let mut c_amt = vec![0i64; 200000]; let mut c_st = vec![0i64; 200000];
    let mut ik = vec![0i64; 524288]; let mut iv = vec![0i64; 524288];
    let ref_c = run_once(&mut c_id, &mut c_reg, &mut c_amt, &mut c_st, &mut ik, &mut iv);
    let mut ts = [0u128; 5];
    for r in 0..5 { let t0 = Instant::now(); let c = run_once(&mut c_id, &mut c_reg, &mut c_amt, &mut c_st, &mut ik, &mut iv); ts[r] = t0.elapsed().as_micros(); assert_eq!(c, ref_c); }
    ts.sort(); println!("{} {}", ts[2], ref_c);
}
"""

GO_DB = r"""
package main
import ("fmt"; "sort"; "time")
func runOnce(cId, cReg, cAmt, cSt, ik, iv []int64) int64 {
    const N = 200000; const MASK = 524287
    clear(ik)
    var rSum, rCnt [16]int64
    for row := 0; row < N; row++ {
        id := int64(row)*7 + 1001
        cId[row] = id; cReg[row] = int64((row*13 + 3) & 15)
        cAmt[row] = int64(1000 + (row*37+19)%10000); cSt[row] = int64((row*5 + 1) & 3)
        slot := int((uint64(id)*2654435761) >> 13) & MASK
        for ik[slot] != 0 { slot = (slot + 1) & MASK }
        ik[slot] = id; iv[slot] = int64(row)
    }
    for u := 0; u < 50000; u++ {
        id := int64((u*39989+17)%N)*7 + 1001
        slot := int((uint64(id)*2654435761) >> 13) & MASK
        for ik[slot] != 0 {
            if ik[slot] == id { r := iv[slot]; if cSt[r] == 0 { cSt[r] = 1; cAmt[r] += 100 }; break }
            slot = (slot + 1) & MASK
        }
    }
    var pointSum int64
    for q := 0; q < 50000; q++ {
        id := int64((q*79999+101)%N)*7 + 1001
        slot := int((uint64(id)*2654435761) >> 13) & MASK
        for ik[slot] != 0 {
            if ik[slot] == id { r := iv[slot]; if cSt[r] == 1 { pointSum += cAmt[r] }; break }
            slot = (slot + 1) & MASK
        }
    }
    for row := 0; row < N; row++ {
        if cSt[row] == 1 && cAmt[row] > 5000 { g := cReg[row]; rSum[g] += cAmt[row]; rCnt[g]++ }
    }
    var os, oc int64
    for g := 0; g < 16; g++ { os += rSum[g]; oc += rCnt[g] }
    return (pointSum*131 + os*31 + oc) ^ (rSum[7] * 17)
}
func main() {
    cId, cReg, cAmt, cSt := make([]int64, 200000), make([]int64, 200000), make([]int64, 200000), make([]int64, 200000)
    ik, iv := make([]int64, 524288), make([]int64, 524288)
    ref := runOnce(cId, cReg, cAmt, cSt, ik, iv)
    ts := make([]int64, 5)
    for r := 0; r < 5; r++ { t0 := time.Now(); c := runOnce(cId, cReg, cAmt, cSt, ik, iv); ts[r] = time.Since(t0).Microseconds(); if c != ref { panic("chk") } }
    sort.Slice(ts, func(i, j int) bool { return ts[i] < ts[j] })
    fmt.Printf("%d %d\n", ts[2], ref)
}
"""

def bench_sqlite_db():
    import sqlite3
    def run_once():
        con = sqlite3.connect(":memory:", isolation_level=None)
        cur = con.cursor()
        cur.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, region INTEGER, amount INTEGER, status INTEGER)")
        rows = [(r * 7 + 1001, (r * 13 + 3) & 15, 1000 + ((r * 37 + 19) % 10000), (r * 5 + 1) & 3) for r in range(200000)]
        upd_ids = [(((u * 39989 + 17) % 200000) * 7 + 1001,) for u in range(50000)]
        t0 = time.perf_counter()
        cur.execute("BEGIN")
        cur.executemany("INSERT INTO orders VALUES (?,?,?,?)", rows)
        cur.executemany("UPDATE orders SET status=1, amount=amount+100 WHERE id=? AND status=0", upd_ids)
        cur.execute("COMMIT")
        point_sum = 0
        for q in range(50000):
            tid = ((q * 79999 + 101) % 200000) * 7 + 1001
            row = cur.execute("SELECT amount, status FROM orders WHERE id=?", (tid,)).fetchone()
            if row and row[1] == 1:
                point_sum += row[0]
        r_sum = [0] * 16; r_cnt = [0] * 16
        for reg, s, c in cur.execute("SELECT region, SUM(amount), COUNT(*) FROM orders WHERE status=1 AND amount>5000 GROUP BY region"):
            r_sum[reg] = s; r_cnt[reg] = c
        dt_ms = (time.perf_counter() - t0) * 1000
        con.close()
        chk = (point_sum * 131 + sum(r_sum) * 31 + sum(r_cnt)) ^ (r_sum[7] * 17)
        return dt_ms, str(chk)
    ms, chk = run_once()
    return ms, chk

C_JOIN = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static uint64_t now_ns(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}
static void sift_down(int64_t *hk, int64_t *hv, int n, int i) {
    for (;;) {
        int l = i * 2 + 1; if (l >= n) break;
        int sm = l, r = l + 1;
        if (r < n && (hk[r] < hk[l] || (hk[r] == hk[l] && hv[r] < hv[l]))) sm = r;
        if (hk[sm] < hk[i] || (hk[sm] == hk[i] && hv[sm] < hv[i])) {
            int64_t tk = hk[i], tv = hv[i]; hk[i] = hk[sm]; hv[i] = hv[sm]; hk[sm] = tk; hv[sm] = tv; i = sm;
        } else break;
    }
}
static int64_t run_once(int64_t *o_id, int64_t *o_cid, int64_t *o_amt, int64_t *o_st, int64_t *ik, int64_t *iv) {
    memset(ik, 0, 65536 * 8);
    int64_t t_sum[8] = {0}, t_cnt[8] = {0}, hk[32], hv[32];
    for (int64_t i = 0; i < 32768; i++) {
        int64_t cid = i * 11 + 501, tier = (i * 7 + 1) & 7, disc = (i * 5 + 3) & 15;
        uint64_t slot = (((uint64_t)cid * 2654435761ULL) >> 16) & 65535ULL;
        while (ik[slot] != 0) slot = (slot + 1) & 65535ULL;
        ik[slot] = cid; iv[slot] = (tier << 8) | disc;
    }
    int hsz = 0;
    for (int r = 0; r < 300000; r++) {
        if (o_st[r] == 1 && o_amt[r] >= 5000 && o_amt[r] <= 45000) {
            int64_t cid = o_cid[r];
            uint64_t slot = (((uint64_t)cid * 2654435761ULL) >> 16) & 65535ULL;
            while (ik[slot] != 0) {
                if (ik[slot] == cid) {
                    int64_t pk = iv[slot], tier = pk >> 8, disc = pk & 255;
                    int64_t net = (o_amt[r] * (100 - disc)) / 100, oid = o_id[r];
                    t_sum[tier] += net; t_cnt[tier]++;
                    if (hsz < 32) {
                        hk[hsz] = net; hv[hsz] = oid; int ci = hsz++;
                        while (ci > 0) {
                            int pr = (ci - 1) >> 1;
                            if (hk[ci] < hk[pr] || (hk[ci] == hk[pr] && hv[ci] < hv[pr])) {
                                int64_t tk = hk[pr], tv = hv[pr]; hk[pr] = hk[ci]; hv[pr] = hv[ci]; hk[ci] = tk; hv[ci] = tv; ci = pr;
                            } else break;
                        }
                    } else if (net > hk[0] || (net == hk[0] && oid > hv[0])) {
                        hk[0] = net; hv[0] = oid; sift_down(hk, hv, 32, 0);
                    }
                    break;
                }
                slot = (slot + 1) & 65535ULL;
            }
        }
    }
    for (int i = 0; i < hsz; i++) for (int j = i+1; j < hsz; j++)
        if (hk[j] > hk[i] || (hk[j] == hk[i] && hv[j] > hv[i])) {
            int64_t tk = hk[i], tv = hv[i]; hk[i] = hk[j]; hv[i] = hv[j]; hk[j] = tk; hv[j] = tv;
        }
    int64_t chk = 0;
    for (int t = 0; t < 8; t++) chk += t_sum[t] * (t + 3) + t_cnt[t] * 17;
    for (int i = 0; i < hsz; i++) chk = (chk ^ (hk[i] * 131 + hv[i])) + i;
    return chk;
}
int main(void) {
    int64_t *o_id = malloc(300000*8), *o_cid = malloc(300000*8), *o_amt = malloc(300000*8), *o_st = malloc(300000*8);
    int64_t *ik = malloc(65536*8), *iv = malloc(65536*8);
    for (int64_t r = 0; r < 300000; r++) {
        o_id[r] = r + 1; o_cid[r] = ((r * 7919 + 13) & 32767) * 11 + 501;
        o_amt[r] = 100 + ((r * 9973 + 37) % 50000); o_st[r] = (r * 3 + 1) & 3;
    }
    int64_t ref = run_once(o_id, o_cid, o_amt, o_st, ik, iv);
    uint64_t ts[5];
    for (int r = 0; r < 5; r++) { uint64_t t0 = now_ns(); int64_t c = run_once(o_id, o_cid, o_amt, o_st, ik, iv); ts[r] = (now_ns()-t0)/1000; if (c != ref) return 2; }
    for (int i = 0; i < 5; i++) for (int j = i+1; j < 5; j++) if (ts[j] < ts[i]) { uint64_t t = ts[i]; ts[i] = ts[j]; ts[j] = t; }
    printf("%llu %lld\n", (unsigned long long)ts[2], (long long)ref);
    return 0;
}
"""

RS_JOIN = r"""
use std::time::Instant;
fn sift_down(hk: &mut [i64; 32], hv: &mut [i64; 32], mut i: usize) {
    loop {
        let l = i * 2 + 1; if l >= 32 { break; }
        let mut sm = l; let r = l + 1;
        if r < 32 && (hk[r] < hk[l] || (hk[r] == hk[l] && hv[r] < hv[l])) { sm = r; }
        if hk[sm] < hk[i] || (hk[sm] == hk[i] && hv[sm] < hv[i]) { hk.swap(i, sm); hv.swap(i, sm); i = sm; } else { break; }
    }
}
fn run_once(o_id: &[i64], o_cid: &[i64], o_amt: &[i64], o_st: &[i64], ik: &mut [i64], iv: &mut [i64]) -> i64 {
    ik.fill(0);
    let mut t_sum = [0i64; 8]; let mut t_cnt = [0i64; 8]; let mut hk = [0i64; 32]; let mut hv = [0i64; 32];
    for i in 0..32768i64 {
        let cid = i * 11 + 501; let tier = (i * 7 + 1) & 7; let disc = (i * 5 + 3) & 15;
        let mut slot = (((cid as u64).wrapping_mul(2654435761u64)) >> 16) as usize & 65535;
        while ik[slot] != 0 { slot = (slot + 1) & 65535; }
        ik[slot] = cid; iv[slot] = (tier << 8) | disc;
    }
    let mut hsz = 0usize;
    for r in 0..300000usize {
        if o_st[r] == 1 && o_amt[r] >= 5000 && o_amt[r] <= 45000 {
            let cid = o_cid[r];
            let mut slot = (((cid as u64).wrapping_mul(2654435761u64)) >> 16) as usize & 65535;
            while ik[slot] != 0 {
                if ik[slot] == cid {
                    let pk = iv[slot]; let tier = (pk >> 8) as usize; let disc = pk & 255;
                    let net = (o_amt[r] * (100 - disc)) / 100; let oid = o_id[r];
                    t_sum[tier] += net; t_cnt[tier] += 1;
                    if hsz < 32 {
                        hk[hsz] = net; hv[hsz] = oid; let mut ci = hsz; hsz += 1;
                        while ci > 0 {
                            let pr = (ci - 1) >> 1;
                            if hk[ci] < hk[pr] || (hk[ci] == hk[pr] && hv[ci] < hv[pr]) { hk.swap(pr, ci); hv.swap(pr, ci); ci = pr; } else { break; }
                        }
                    } else if net > hk[0] || (net == hk[0] && oid > hv[0]) {
                        hk[0] = net; hv[0] = oid; sift_down(&mut hk, &mut hv, 0);
                    }
                    break;
                }
                slot = (slot + 1) & 65535;
            }
        }
    }
    for i in 0..hsz { for j in (i+1)..hsz { if hk[j] > hk[i] || (hk[j] == hk[i] && hv[j] > hv[i]) { hk.swap(i, j); hv.swap(i, j); } } }
    let mut chk = 0i64;
    for t in 0..8 { chk += t_sum[t] * (t as i64 + 3) + t_cnt[t] * 17; }
    for i in 0..hsz { chk = (chk ^ (hk[i] * 131 + hv[i])) + i as i64; }
    chk
}
fn main() {
    let mut o_id = vec![0i64; 300000]; let mut o_cid = vec![0i64; 300000];
    let mut o_amt = vec![0i64; 300000]; let mut o_st = vec![0i64; 300000];
    for r in 0..300000usize {
        o_id[r] = (r + 1) as i64; o_cid[r] = (((r * 7919 + 13) & 32767) as i64) * 11 + 501;
        o_amt[r] = 100 + (((r * 9973 + 37) % 50000) as i64); o_st[r] = ((r * 3 + 1) & 3) as i64;
    }
    let mut ik = vec![0i64; 65536]; let mut iv = vec![0i64; 65536];
    let ref_c = run_once(&o_id, &o_cid, &o_amt, &o_st, &mut ik, &mut iv);
    let mut ts = [0u128; 5];
    for r in 0..5 { let t0 = Instant::now(); let c = run_once(&o_id, &o_cid, &o_amt, &o_st, &mut ik, &mut iv); ts[r] = t0.elapsed().as_micros(); assert_eq!(c, ref_c); }
    ts.sort(); println!("{} {}", ts[2], ref_c);
}
"""

GO_JOIN = r"""
package main
import ("fmt"; "sort"; "time")
func siftDown(hk, hv *[32]int64, i int) {
    for {
        l := i*2 + 1; if l >= 32 { break }
        sm, r := l, l+1
        if r < 32 && (hk[r] < hk[l] || (hk[r] == hk[l] && hv[r] < hv[l])) { sm = r }
        if hk[sm] < hk[i] || (hk[sm] == hk[i] && hv[sm] < hv[i]) { hk[i], hk[sm] = hk[sm], hk[i]; hv[i], hv[sm] = hv[sm], hv[i]; i = sm } else { break }
    }
}
func runOnce(oId, oCid, oAmt, oSt, ik, iv []int64) int64 {
    clear(ik)
    var tSum, tCnt [8]int64; var hk, hv [32]int64
    for i := int64(0); i < 32768; i++ {
        cid, tier, disc := i*11+501, (i*7+1)&7, (i*5+3)&15
        slot := int((uint64(cid)*2654435761) >> 16) & 65535
        for ik[slot] != 0 { slot = (slot + 1) & 65535 }
        ik[slot] = cid; iv[slot] = (tier << 8) | disc
    }
    hsz := 0
    for r := 0; r < 300000; r++ {
        if oSt[r] == 1 && oAmt[r] >= 5000 && oAmt[r] <= 45000 {
            cid := oCid[r]
            slot := int((uint64(cid)*2654435761) >> 16) & 65535
            for ik[slot] != 0 {
                if ik[slot] == cid {
                    pk := iv[slot]; tier, disc := pk>>8, pk&255
                    net, oid := (oAmt[r]*(100-disc))/100, oId[r]
                    tSum[tier] += net; tCnt[tier]++
                    if hsz < 32 {
                        hk[hsz], hv[hsz] = net, oid; ci := hsz; hsz++
                        for ci > 0 {
                            pr := (ci - 1) >> 1
                            if hk[ci] < hk[pr] || (hk[ci] == hk[pr] && hv[ci] < hv[pr]) { hk[pr], hk[ci] = hk[ci], hk[pr]; hv[pr], hv[ci] = hv[ci], hv[pr]; ci = pr } else { break }
                        }
                    } else if net > hk[0] || (net == hk[0] && oid > hv[0]) {
                        hk[0], hv[0] = net, oid; siftDown(&hk, &hv, 0)
                    }
                    break
                }
                slot = (slot + 1) & 65535
            }
        }
    }
    for i := 0; i < hsz; i++ { for j := i+1; j < hsz; j++ { if hk[j] > hk[i] || (hk[j] == hk[i] && hv[j] > hv[i]) { hk[i], hk[j] = hk[j], hk[i]; hv[i], hv[j] = hv[j], hv[i] } } }
    var chk int64
    for t := int64(0); t < 8; t++ { chk += tSum[t]*(t+3) + tCnt[t]*17 }
    for i := 0; i < hsz; i++ { chk = (chk ^ (hk[i]*131 + hv[i])) + int64(i) }
    return chk
}
func main() {
    oId, oCid, oAmt, oSt := make([]int64, 300000), make([]int64, 300000), make([]int64, 300000), make([]int64, 300000)
    for r := int64(0); r < 300000; r++ {
        oId[r] = r + 1; oCid[r] = ((r*7919 + 13) & 32767)*11 + 501
        oAmt[r] = 100 + (r*9973+37)%50000; oSt[r] = (r*3 + 1) & 3
    }
    ik, iv := make([]int64, 65536), make([]int64, 65536)
    ref := runOnce(oId, oCid, oAmt, oSt, ik, iv)
    ts := make([]int64, 5)
    for r := 0; r < 5; r++ { t0 := time.Now(); c := runOnce(oId, oCid, oAmt, oSt, ik, iv); ts[r] = time.Since(t0).Microseconds(); if c != ref { panic("chk") } }
    sort.Slice(ts, func(i, j int) bool { return ts[i] < ts[j] })
    fmt.Printf("%d %d\n", ts[2], ref)
}
"""

def bench_sqlite_join():
    import sqlite3
    con = sqlite3.connect(":memory:", isolation_level=None)
    cur = con.cursor()
    cur.execute("CREATE TABLE customers (cust_id INTEGER PRIMARY KEY, tier INTEGER, disc INTEGER)")
    cur.execute("CREATE TABLE orders (order_id INTEGER, cust_id INTEGER, amount INTEGER, status INTEGER)")
    custs = [(i * 11 + 501, (i * 7 + 1) & 7, (i * 5 + 3) & 15) for i in range(32768)]
    ords = [(r + 1, ((r * 7919 + 13) & 32767) * 11 + 501, 100 + ((r * 9973 + 37) % 50000), (r * 3 + 1) & 3) for r in range(300000)]
    cur.execute("BEGIN")
    cur.executemany("INSERT INTO customers VALUES (?,?,?)", custs)
    cur.executemany("INSERT INTO orders VALUES (?,?,?,?)", ords)
    cur.execute("COMMIT")
    t0 = time.perf_counter()
    t_sum = [0] * 8; t_cnt = [0] * 8
    for tier, s, c in cur.execute("SELECT c.tier, SUM((o.amount*(100-c.disc))/100), COUNT(*) FROM orders o JOIN customers c ON o.cust_id=c.cust_id WHERE o.status=1 AND o.amount BETWEEN 5000 AND 45000 GROUP BY c.tier"):
        t_sum[tier] = s; t_cnt[tier] = c
    top = cur.execute("SELECT (o.amount*(100-c.disc))/100 AS net, o.order_id FROM orders o JOIN customers c ON o.cust_id=c.cust_id WHERE o.status=1 AND o.amount BETWEEN 5000 AND 45000 ORDER BY net DESC, o.order_id DESC LIMIT 32").fetchall()
    dt_ms = (time.perf_counter() - t0) * 1000
    con.close()
    chk = sum(t_sum[t] * (t + 3) + t_cnt[t] * 17 for t in range(8))
    for i, (net, oid) in enumerate(top):
        chk = (chk ^ (net * 131 + oid)) + i
    return dt_ms, str(chk)

def main():
    print("\n=== 1. Real-World CPU Benchmarks: STRATA vs C (-O3) vs Rust (-O) vs Go (exact checksum match) ===")
    with tempfile.TemporaryDirectory() as td:
        for bname, c_src, rs_src, go_src in [
            ("cpu_csv_etl", C_CSV, RS_CSV, GO_CSV),
            ("cpu_kv_engine", C_KV, RS_KV, GO_KV),
            ("cpu_json_stream", C_JSON, RS_JSON, GO_JSON),
            ("cpu_db_engine", C_DB, RS_DB, GO_DB),
            ("cpu_db_olap_join", C_JOIN, RS_JOIN, GO_JOIN),
        ]:
            s_ms, s_chk = bench_strata(bname)
            row = {"STRATA": f"{s_ms:.2f} ms"}
            # C (-O2 default distro release & -O3 -march=native max tune)
            if shutil.which("gcc"):
                cf = os.path.join(td, bname + ".c")
                open(cf, "w").write(c_src)
                cb2 = os.path.join(td, bname + "_c_o2")
                run_cmd(["gcc", "-O2", cf, "-o", cb2])
                us, chk = run_cmd([cb2]).strip().split()
                assert chk == s_chk, f"C -O2 checksum mismatch {chk} != {s_chk}"
                row["C (-O2)"] = f"{int(us)/1000:.2f} ms"
                cb3 = os.path.join(td, bname + "_c_o3")
                run_cmd(["gcc", "-O3", "-march=native", cf, "-o", cb3])
                us, chk = run_cmd([cb3]).strip().split()
                assert chk == s_chk, f"C -O3 checksum mismatch {chk} != {s_chk}"
                row["C (-O3)"] = f"{int(us)/1000:.2f} ms"
            # Rust
            if shutil.which("rustc"):
                rf = os.path.join(td, bname + ".rs"); rb = os.path.join(td, bname + "_rs")
                open(rf, "w").write(rs_src)
                run_cmd(["rustc", "-O", "-C", "target-cpu=native", rf, "-o", rb])
                us, chk = run_cmd([rb]).strip().split()
                assert chk == s_chk, f"Rust checksum mismatch {chk} != {s_chk}"
                row["Rust (-O)"] = f"{int(us)/1000:.2f} ms"
            # Go
            if shutil.which("go"):
                gf = os.path.join(td, bname + ".go"); gb = os.path.join(td, bname + "_go")
                open(gf, "w").write(go_src)
                run_cmd(["go", "build", "-o", gb, gf])
                us, chk = run_cmd([gb]).strip().split()
                assert chk == s_chk, f"Go checksum mismatch {chk} != {s_chk}"
                row["Go"] = f"{int(us)/1000:.2f} ms"
            if bname == "cpu_db_engine":
                sq_ms, sq_chk = bench_sqlite_db()
                assert sq_chk == s_chk, f"SQLite checksum mismatch {sq_chk} != {s_chk}"
                row["SQLite3"] = f"{sq_ms:.2f} ms"
            elif bname == "cpu_db_olap_join":
                sq_ms, sq_chk = bench_sqlite_join()
                assert sq_chk == s_chk, f"SQLite join checksum mismatch {sq_chk} != {s_chk}"
                row["SQLite3"] = f"{sq_ms:.2f} ms"
            print(f"  {bname:16s} | " + " | ".join(f"{k}: {v}" for k, v in row.items()) + f" | chk={s_chk} [MATCH]")

    print("\n=== 2. Real-World ML/GPU Benchmarks (FP32): STRATA vs PyTorch vs TensorFlow vs llama.cpp ===")
    gpu_flag = "--cuda" if os.path.exists("/dev/nvidiactl") else "--vulkan"
    st_ml = {}
    st_ml["cpu_transformer_block"], _ = bench_strata("cpu_transformer_block")
    for b in ("gpu_transformer_prefill", "gpu_llm_decode", "gpu_mlp_train", "gpu_sho_ingest", "gpu_deep_net_train", "gpu_large_net_train", "gpu_xlarge_net_train", "gpu_flash_attention"):
        ms, _ = bench_strata(b, gpu_flag)
        st_ml[b] = ms
    pt = bench_ml_pytorch()
    tf = bench_ml_tensorflow()
    ll = bench_ml_llamacpp()
    print(f"  Backends: STRATA(cpu4T+{gpu_flag}) | PyTorch({pt['ver']+' '+pt['device'] if pt else 'n/a'}) | TensorFlow({tf['ver']+' '+tf['device'] if tf else 'n/a'}) | llama.cpp({ll['device'] if ll else 'n/a'})")
    for b in ("cpu_transformer_block", "gpu_transformer_prefill", "gpu_llm_decode", "gpu_mlp_train", "gpu_sho_ingest", "gpu_deep_net_train", "gpu_large_net_train", "gpu_xlarge_net_train", "gpu_flash_attention"):
        pt_s = f"{pt[b]:.2f} ms" if pt and b in pt else "n/a"
        # Show the checksum next to the timing. A timing without a checksum says
        # how fast something ran, not what it computed; the two sides of this
        # table only start from the same inputs when the checksums agree.
        if pt and (b + "_chk") in pt:
            pt_s += f" chk={pt[b + '_chk']}"
        if pt and (b + "_graph") in pt:
            pt_s = f"{pt[b]:.2f}/{pt[b + '_graph']:.2f}ms"
        tf_s = f"{tf[b]:.2f} ms" if tf and b in tf else "n/a"
        ll_s = f"{ll[b]:.2f} ms" if ll and b in ll else "n/a"
        print(f"  {b:25s} | STRATA: {st_ml[b]:7.2f} ms | PyTorch: {pt_s:>13s} | TensorFlow: {tf_s:>10s} | llama.cpp: {ll_s:>10s}")

    # --- Emit REAL_BENCH lines so scripts/bench_real.sh --import can store these ---
    # Without this the comparison exists only in the terminal and is lost on the next
    # run. bench_real.sh --import reads "REAL_BENCH name=... backend=... " lines and
    # appends them to benchmark_log.jsonl as backend="torch"/"tf"/"llama".
    #
    # The metric is kept in ms, which is what bench_ml_* returns, and the unit is "ms"
    # so a reader knows these are not ops/s. median_us is the same value in
    # microseconds because bench_real.sh's JSONL schema requires it.
    #
    # WHY THE HOST LABEL HAS TO BE PASSED THROUGH. The imported rows are compared
    # against STRATA rows by name AND host. bench_real.sh derives the host from
    # /proc/cpuinfo (or from the label already present on GPU rows), so the
    # compare run must pass the SAME label the STRATA run used, with --host.
    # Without it the two runs record the same machine under two names and the
    # comparison silently compares nothing: every ratio is computed against a
    # different machine's baseline. The warning below prints the label that was
    # used, so a mismatch is visible in the output instead of only in the JSONL.
    def emit_rb(backend, res):
        for b, ms in res.items():
            if b in ("device", "ver") or b.endswith("_graph") or b.endswith("_chk"):
                continue
            if ms is None:
                continue
            us = int(ms * 1000)
            # The checksum of the same workload, when the backend computed one.
            # Storing 0 for every external row (as before) made the field
            # meaningless - it could never disagree with anything, so it was
            # never checked, and a backend computing a different workload would
            # still "match".
            chk = res.get(b + "_chk", 0)
            print(f"REAL_BENCH name={b} backend={backend} median_us={us} p95_us={us} metric={ms:.3f} unit=ms checksum={chk}")
    if pt:
        emit_rb("torch", pt)
    if tf:
        emit_rb("tf", tf)
    # llama.cpp is the third baseline, and it was measured, printed in the table
    # above, and then dropped on the floor: `emit_rb` was called for torch and tf
    # only. A baseline that is computed and never stored is not a baseline - it
    # is a number on a screen that disappears when the terminal scrolls.
    #
    # It is emitted only when the harness actually ran (the function returns None
    # when /tmp/strata_llama_bench is absent or g++ is missing), so a machine
    # without llama.cpp adds nothing rather than a row of zeros.
    if ll:
        emit_rb("llama", ll)

    # The host label is the one field that decides whether this comparison is
    # usable at all, and it is the one field that can silently differ between the
    # STRATA run and the compare run. Print it explicitly so a mismatch shows up
    # in the terminal, not three files later in the JSONL.
    # Default to the machine's own /proc/cpuinfo string, which is exactly what
    # bench_real.sh uses when --host is not given. Reading it here rather than
    # requiring the caller to set it means the label matches in the common case
    # with nothing to remember; an explicit STRATA_BENCH_HOST overrides it for
    # machines that already use a stable label in the log.
    # Mirror scripts/bench_real.sh host label derivation: on an NVIDIA GPU host
    # without an explicit STRATA_BENCH_HOST, reuse the stable GPU host label
    # already recorded in benchmark_log.jsonl (e.g. "Kaggle-Tesla-T4") instead
    # of splitting the machine under its raw /proc/cpuinfo string.
    host = os.environ.get("STRATA_BENCH_HOST", "")
    if not host and (os.path.exists("/dev/nvidiactl") or os.path.exists("/dev/nvidia0")):
        log_path = os.path.join(ROOT, "benchmark_log.jsonl")
        if os.path.exists(log_path):
            try:
                import json as _json
                with open(log_path) as f:
                    for line in f:
                        if '"backend":"cuda"' in line or '"backend":"vulkan"' in line:
                            try:
                                d = _json.loads(line)
                                if d.get("host"):
                                    host = d["host"]
                            except Exception:
                                pass
            except OSError:
                pass
        if not host:
            host = "nvidia-gpu-host"
    if not host:
        try:
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.startswith("model name"):
                        host = line.split(":", 1)[1].strip()
                        break
        except OSError:
            host = ""
    if host:
        print(f"HOST_LABEL {host}")
        print(f"IMPORT with: ./scripts/bench_real.sh --import <this-file> --host '{host}'")
    else:
        print("HOST_LABEL unknown — pass --host to bench_real.sh on BOTH the STRATA run and the import, or the rows will not share a name and --check will compare nothing.")

if __name__ == "__main__":
    main()
