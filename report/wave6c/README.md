# Wave 6C · service qualification first

Promotion candidate: all sealed service gates passed and the robust lower 95% bound is positive.

Synthetic demand and prices on reused directed roads, not customer savings. [Protocol](../../bench/service/README.md) · [Manifest](../../wave6c.json) · [Evidence](raw.jsonl) · [Audit data](summary.json).

Frozen run #398; 0 missing or invalid trials. All main gates are relative to matched road plus the absolute floors. No sealed tuning.

## Sealed comparison

|Method|Gate failures|Completed|Urgent|Dense|Expensive|Low|Excl. requests|Declines|Mandatory completed / canceled|
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
|road|none|5028|83.36%|90.18%|87.01%|87.67%|93.29%|481|623 / 25|
|economic|completed 4977 < 5028; dense_service 0.881890 < 0.891837; expensive_service 0.856851 < 0.860143; low_service 0.833727 < 0.866675|4977|84.03%|88.19%|85.69%|83.37%|92.01%|531|623 / 25|
|myopic|completed 4662 < 5028; urgent_service 0.776050 < 0.823593; dense_service 0.823622 < 0.891837; expensive_service 0.815951 < 0.860143; low_service 0.777778 < 0.866675|4662|77.60%|82.36%|81.60%|77.78%|86.65%|837|618 / 30|
|hybrid|completed 4929 < 5028; expensive_service 0.831288 < 0.860143; low_service 0.856974 < 0.866675|4929|82.74%|89.61%|83.13%|85.70%|92.13%|561|621 / 27|
|winner|none|5061|84.76%|90.39%|87.12%|87.19%|93.66%|450|623 / 25|

|Method|Nominal|No churn|No OT|Neither|Robust [95% CI]|Δ completed/day|Days down: completed / nominal|
|---|---:|---:|---:|---:|---:|---:|---:|
|road|+0.00|+0.00|+0.00|+0.00|+0.00 [+0.00, +0.00]|+0.00|0 / 0|
|economic|+54.20|+24.68|+39.98|+10.45|+10.45 [-1.59, +23.65]|-0.71|13 / 2|
|myopic|-76.69|-117.92|-92.98|-134.21|-134.21 [-155.87, -115.85]|-5.08|24 / 21|
|hybrid|-71.45|-112.69|-75.42|-116.66|-116.66 [-137.50, -97.75]|-1.38|16 / 21|
|winner|+15.74|+14.87|+16.43|+15.56|+14.87 [+1.97, +28.11]|+0.46|3 / 8|

![Fixed controls and winner](tradeoff.svg)

|Method|Low done/offered|Mid|High|Courier USD|Truck h / OT h|km|Changes|p95 / max ms|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|road|2225/2538|1338/1515|1465/1737|2582.69|1712.06 / 162.35|36468.16|1625|6.237 / 8.763|
|economic|2116/2538|1342/1515|1519/1737|4113.87|1665.50 / 127.66|35563.14|655|7.248 / 10.270|
|myopic|1974/2538|1275/1515|1413/1737|5264.58|1692.26 / 121.21|38224.93|0|0.084 / 0.766|
|hybrid|2175/2538|1290/1515|1464/1737|7277.58|1728.75 / 153.26|39543.31|0|0.087 / 0.180|
|winner|2213/2538|1345/1515|1503/1737|3230.83|1711.59 / 163.83|36632.58|1575|13.655 / 17.841|

### Frozen winner by profile (USD/day vs road)

- urgent: robust +43.03 [+6.38, +79.15], nominal +43.03; completions/day +1.12, down on 1 days.
- dense: robust +1.27 [-2.16, +3.77], nominal +1.96; completions/day +0.17, down on 0 days.
- expensive: robust -0.95 [-5.96, +4.09], nominal +2.24; completions/day +0.08, down on 2 days.

## Committed workload — separate diagnostic, all offers mandatory

|Method|Gate failures|Completed|Urgent|Dense|Expensive|Low|Excl. requests|Declines|Mandatory completed / canceled|
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
|road|none|2669|96.12%|90.85%|94.27%|92.83%|100.00%|0|2669 / 178|
|economic|none|2698|96.23%|93.48%|94.59%|94.51%|100.00%|0|2698 / 149|
|myopic|expensive_service 0.929936 < 0.932675|2679|96.86%|92.43%|92.99%|93.59%|100.00%|0|2679 / 168|
|hybrid|completed 2658 < 2669; urgent_service 0.949686 < 0.951216; expensive_service 0.920382 < 0.932675|2658|94.97%|93.06%|92.04%|94.28%|100.00%|0|2658 / 189|
|winner|completed 2662 < 2669|2662|95.81%|90.33%|94.37%|92.37%|100.00%|0|2662 / 185|
|outsource|none|2847|100.00%|100.00%|100.00%|100.00%|100.00%|0|2847 / 0|

|Method|Nominal|No churn|No OT|Neither|Robust [95% CI]|Δ completed/day|Days down: completed / nominal|
|---|---:|---:|---:|---:|---:|---:|---:|
|road|+0.00|+0.00|+0.00|+0.00|+0.00 [+0.00, +0.00]|+0.00|0 / 0|
|economic|+32.69|+11.10|+2.92|-18.66|-18.66 [-29.42, -8.50]|+0.81|2 / 2|
|myopic|-64.59|-102.14|-98.52|-136.08|-136.08 [-168.68, -103.54]|+0.28|4 / 10|
|hybrid|-88.92|-126.47|-140.79|-178.34|-178.34 [-219.22, -138.67]|-0.31|6 / 10|
|winner|-1.74|-2.90|-2.00|-3.16|-3.16 [-8.21, +0.61]|-0.19|4 / 7|
|outsource|-624.02|-661.57|-708.32|-745.88|-745.88 [-811.54, -679.64]|+4.94|0 / 12|

|Method|Low done/offered|Mid|High|Courier USD|Truck h / OT h|km|Changes|p95 / max ms|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|road|1217/1311|673/711|779/825|4403.84|844.07 / 91.84|18079.09|760|6.492 / 8.777|
|economic|1239/1311|678/711|781/825|6316.48|797.47 / 59.88|16930.67|395|7.820 / 10.705|
|myopic|1227/1311|666/711|786/825|8890.35|824.24 / 57.28|18891.01|0|0.082 / 0.133|
|hybrid|1236/1311|648/711|774/825|10821.63|798.22 / 38.73|17523.29|0|0.090 / 0.172|
|winner|1211/1311|672/711|779/825|4414.36|844.78 / 91.53|18120.55|729|13.789 / 19.190|
|outsource|1311/1311|711/711|825/825|42552.54|305.22 / 0.80|7090.15|0|0.075 / 0.119|

### Frozen winner by profile (USD/day vs road)

- urgent: robust -9.13 [-24.15, -1.18], nominal -8.60; completions/day -0.25, down on 1 days.
- dense: robust -4.59 [-9.50, -0.46], nominal -1.23; completions/day -0.42, down on 3 days.
- expensive: robust +3.47 [-0.49, +7.44], nominal +4.61; completions/day +0.08, down on 0 days.

Day-clustered percentile intervals: 10,000 draws within profiles, all seeds together; minimum recomputed after aggregation. Price views revalue the same decisions. Day-level regressions, margin-band declines and all control profile effects are in [summary.json](summary.json).

The [development example](example.json) contains the preselected day, decisions, executed vehicle events and reconciled ledgers. [Development controls](development.json) include failed qualifications. [Issued keys](issued.jsonl) · [Hashes](meta.json). Offline audit: `python3 bench/service/final.py audit`.

Road data © OpenStreetMap contributors via Geofabrik, [ODbL 1.0](https://www.openstreetmap.org/copyright).
