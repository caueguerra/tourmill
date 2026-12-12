# Wave 6A · static road dispatch

© OpenStreetMap contributors, ODbL 1.0; Geofabrik 2026-12-11 extracts · [License](https://www.openstreetmap.org/copyright) · [Rebuild and limits](../../bench/road/README.md)

Synthetic demand, not measured customer activity. All times in the latency columns are milliseconds. Drive/wait are seconds. Each area has 12 days × 3 seeds. Incomplete panels have no score.

## all

| Policy | Offers | Accepted | Rejected | Delivered | Canceled | Changes | Truck-days | Meters | Drive / wait | p50 / p95 / max | Misses |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| insertion | 6666 | 5145 | 1521 | 5082 | 63 | 0 | 492 | 44254115.2 | 4205945.4 / 38357.1 | 0.07 / 0.13 / 0.28 | 0 |
| wave5 | 6666 | 5609 | 1057 | 5548 | 61 | 1823 | 492 | 38890866.1 | 3779490.6 / 146005.0 | 1.44 / 2.64 / 5.03 | 0 |
| champion | 6666 | 5666 | 1000 | 5606 | 60 | 1999 | 492 | 39262152.7 | 3813333.6 / 80533.4 | 3.75 / 7.16 / 10.08 | 0 |

Champion minus control, paired mean per day [day-clustered bootstrap 95% interval]. W/T/L compares rejection, churn, then meters.

### vs insertion: [72, 0, 0]

- accepted: +7.236 [+6.181, +8.236]
- completed: +7.278 [+6.278, +8.208]
- canceled_after_accept: -0.042 [-0.250, +0.181]
- disrupted_stops: +27.764 [+24.500, +31.153]
- meters: -69332.812 [-81823.812, -58078.318]
- drive_seconds: -5452.941 [-6573.767, -4437.075]
- wait_seconds: +585.782 [+225.189, +953.599]
- active_vehicles: +0.000 [+0.000, +0.000]

### vs wave5: [42, 0, 30]

- accepted: +0.792 [+0.167, +1.458]
- completed: +0.806 [+0.181, +1.500]
- canceled_after_accept: -0.014 [-0.153, +0.125]
- disrupted_stops: +2.444 [-0.708, +5.569]
- meters: +5156.758 [+774.363, +9867.018]
- drive_seconds: +470.042 [+46.126, +945.742]
- wait_seconds: -909.327 [-1352.281, -543.024]
- active_vehicles: +0.000 [+0.000, +0.000]

## luxembourg

| Policy | Offers | Accepted | Rejected | Delivered | Canceled | Changes | Truck-days | Meters | Drive / wait | p50 / p95 / max | Misses |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| insertion | 3300 | 2649 | 651 | 2628 | 21 | 0 | 246 | 23458461.7 | 2060817.4 / 28120.0 | 0.07 / 0.13 / 0.28 | 0 |
| wave5 | 3300 | 2848 | 452 | 2830 | 18 | 913 | 246 | 20828156.2 | 1863015.3 / 45328.0 | 1.52 / 2.64 / 4.55 | 0 |
| champion | 3300 | 2862 | 438 | 2846 | 16 | 1113 | 246 | 20902521.7 | 1867802.8 / 29831.5 | 3.91 / 7.24 / 10.08 | 0 |

Champion minus control, paired mean per day [day-clustered bootstrap 95% interval]. W/T/L compares rejection, churn, then meters.

### vs insertion: [36, 0, 0]

- accepted: +5.917 [+4.806, +6.889]
- completed: +6.056 [+4.889, +7.028]
- canceled_after_accept: -0.139 [-0.361, +0.028]
- disrupted_stops: +30.917 [+27.111, +34.889]
- meters: -70998.334 [-87094.815, -55953.487]
- drive_seconds: -5361.517 [-6744.409, -4055.130]
- wait_seconds: +47.542 [-291.196, +377.994]
- active_vehicles: +0.000 [+0.000, +0.000]

### vs wave5: [20, 0, 16]

- accepted: +0.389 [-0.139, +1.000]
- completed: +0.444 [-0.111, +1.111]
- canceled_after_accept: -0.056 [-0.222, +0.083]
- disrupted_stops: +5.556 [+1.500, +9.722]
- meters: +2065.708 [-2515.320, +6668.633]
- drive_seconds: +132.988 [-244.372, +517.099]
- wait_seconds: -430.458 [-654.947, -204.500]
- active_vehicles: +0.000 [+0.000, +0.000]

## vaduz

| Policy | Offers | Accepted | Rejected | Delivered | Canceled | Changes | Truck-days | Meters | Drive / wait | p50 / p95 / max | Misses |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| insertion | 3366 | 2496 | 870 | 2454 | 42 | 0 | 246 | 20795653.5 | 2145127.9 / 10237.1 | 0.07 / 0.13 / 0.17 | 0 |
| wave5 | 3366 | 2761 | 605 | 2718 | 43 | 910 | 246 | 18062710.0 | 1916475.3 / 100677.0 | 1.36 / 2.62 / 5.03 | 0 |
| champion | 3366 | 2804 | 562 | 2760 | 44 | 886 | 246 | 18359631.1 | 1945530.8 / 50701.9 | 3.62 / 7.15 / 9.16 | 0 |

Champion minus control, paired mean per day [day-clustered bootstrap 95% interval]. W/T/L compares rejection, churn, then meters.

### vs insertion: [36, 0, 0]

- accepted: +8.556 [+7.056, +9.889]
- completed: +8.500 [+7.111, +9.722]
- canceled_after_accept: +0.056 [-0.278, +0.472]
- disrupted_stops: +24.611 [+19.917, +29.639]
- meters: -67667.291 [-87372.880, -51894.327]
- drive_seconds: -5544.365 [-7382.177, -4039.839]
- wait_seconds: +1124.022 [+649.985, +1637.708]
- active_vehicles: +0.000 [+0.000, +0.000]

### vs wave5: [22, 0, 14]

- accepted: +1.194 [+0.083, +2.306]
- completed: +1.167 [+0.083, +2.306]
- canceled_after_accept: +0.028 [-0.194, +0.278]
- disrupted_stops: -0.667 [-4.972, +3.250]
- meters: +8247.809 [+1267.619, +15780.773]
- drive_seconds: +807.096 [+77.424, +1590.916]
- wait_seconds: -1388.197 [-2130.165, -778.206]
- active_vehicles: +0.000 [+0.000, +0.000]

0 rejected/missing episodes. See [summary](summary.json), [journal](issued.jsonl), [raw decisions](raw.jsonl), [development replay](development-replay.json).
Offline verification: `python3 bench/road/final.py audit`. Never reissue a journaled key. No Wave 7.
