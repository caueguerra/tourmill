# Dynamic dispatch · Wave 5

24 fresh simulated days × three policy seeds. No missing or invalid episode is scored. No method-level score for incomplete panels.

| Policy | Valid | Offered | Accepted | Rejected | Delivered | Canceled after admission | Churn | Truck-days | Distance | p50 / p95 / max ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| insertion | 72/72 | 6090 | 4119 | 1971 | 4059 | 60 | 0 | 504 | 152290.67 | 0.034 / 0.054 / 0.186 |
| replan | 72/72 | 6090 | 4471 | 1619 | 4412 | 59 | 4749 | 504 | 144399.18 | 0.262 / 0.519 / 1.916 |
| champion | 72/72 | 6090 | 4684 | 1406 | 4616 | 68 | 2265 | 504 | 142613.16 | 1.264 / 2.127 / 5.157 |

0 failures or missing episodes. [Summary, per-day comparisons and errors](summary.json) · [Raw decisions](raw.jsonl) · [Journal](issued.jsonl) · [Development replay](../../replay/README.md).

Paired effects per day (champion minus control); 95% percentile intervals resample 24 independent days keeping all three policy seeds together, 10,000 draws. Wins compare rejections, then churn, then distance. Deliveries below refer only to dynamic offers.

## Versus insertion · W/T/L [72, 0, 0]

- accepted: +7.847 [+6.375, +9.403]
- completed: +7.736 [+6.292, +9.264]
- disrupted_stops: +31.458 [+28.014, +34.611]
- distance: -134.410 [-170.834, -101.683]
- active_vehicles: +0.000 [+0.000, +0.000]

## Versus replan · W/T/L [66, 0, 6]

- accepted: +2.958 [+2.153, +3.861]
- completed: +2.833 [+2.014, +3.708]
- disrupted_stops: -34.500 [-38.556, -30.486]
- distance: -24.806 [-40.884, -8.383]
- active_vehicles: +0.000 [+0.000, +0.000]

Offline: `python3 bench/dynamic/final.py audit` replays archived decisions only. Never rerun an issued key. See [protocol](../../.auto/prompt.md).
