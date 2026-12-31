# Latency and memory report

Each candidate was interviewed in its own process (copilot mode, 10 questions, scripted answers).
Limits come from the problem statement: preparation 10 minutes, every other method 20 seconds, ranking 10 minutes.

| quantity | mean | max | limit |
|---|---|---|---|
| preparation (`start`) per candidate | 1.72 s | 2.48 s | 600 s |
| time per suggestion | 0.0000 s | 0.0001 s | 20 s |
| time per recorded answer | 0.059 s | 0.253 s | 20 s |
| `notes` | - | 0.0010 s | 20 s |
| `report` | - | 0.0240 s | 20 s |
| `rank` (15 reports) | 0.0282 s | 0.0282 s | 600 s |
| peak memory of a whole interview | - | 31 MiB | 30 GB machine |
| VRAM | - | 0 MiB | 16 GB |

GPU or model libraries loaded: none.
Machine: this development machine (Windows, no GPU); git process start-up dominates and is much cheaper on Linux.

## Per candidate

| candidate | start s | suggest max s | record max s | report s | peak MiB |
|---|---|---|---|---|---|
| candidate_01 | 1.69 | 0.0001 | 0.253 | 0.0233 | 31 |
| candidate_02 | 2.48 | 0.0000 | 0.242 | 0.0240 | 31 |
| candidate_03 | 1.70 | 0.0000 | 0.243 | 0.0163 | 31 |
| candidate_04 | 1.71 | 0.0000 | 0.247 | 0.0104 | 28 |
| candidate_05 | 1.65 | 0.0001 | 0.237 | 0.0202 | 30 |
| candidate_06 | 1.89 | 0.0001 | 0.240 | 0.0206 | 30 |
| candidate_07 | 1.59 | 0.0000 | 0.243 | 0.0076 | 28 |
| candidate_08 | 1.57 | 0.0001 | 0.232 | 0.0087 | 28 |
| candidate_09 | 1.58 | 0.0001 | 0.242 | 0.0061 | 28 |
| candidate_10 | 1.90 | 0.0001 | 0.244 | 0.0056 | 28 |
| candidate_11 | 1.55 | 0.0001 | 0.243 | 0.0070 | 28 |
| candidate_12 | 1.83 | 0.0001 | 0.252 | 0.0071 | 28 |
| candidate_13 | 1.56 | 0.0000 | 0.240 | 0.0063 | 28 |
| candidate_14 | 1.56 | 0.0001 | 0.247 | 0.0061 | 28 |
| candidate_15 | 1.55 | 0.0001 | 0.231 | 0.0056 | 28 |