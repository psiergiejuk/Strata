const N = 10000000;
const temp = new Float64Array(N);
const limit = new Float64Array(N);

for (let i = 0; i < N; i++) {
  temp[i] = i * 2;
  limit[i] = 15000000;
}

let alarms = 0;
for (let i = 0; i < N; i++) {
  if (temp[i] > limit[i]) {
    alarms++;
  }
}

process.exit(alarms & 0xff);
