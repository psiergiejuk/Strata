import sys

N = 10_000_000
temp = [0] * N
limit = [0] * N

for i in range(N):
    temp[i] = i * 2
    limit[i] = 15_000_000

alarms = 0
for i in range(N):
    if temp[i] > limit[i]:
        alarms += 1

sys.exit(alarms & 0xFF)
