# Wave 6B · economic dispatch

Synthetic USD, not observed profits or customer savings. Fresh demand and rate combinations on reused OSM geographies. [Contract](../../bench/economics/README.md) · [Manifest](../../wave6b.json) · [Decisions and ledgers](raw.jsonl) · [Development example](example.json).

0 invalid or missing trials. No aggregate score for incomplete methods. Day-weighted average USD contribution. All other totals across 72 episodes.

| Policy | USD/day | Internal | External | Declined | Canceled | Fees USD | Paid h | km | Changes | p95 / max ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| road | 1574.59 | 4738 | 209 | 410 | 322 | 2823.07 | 179.66 | 36059.57 | 1690 | 6.150 / 8.073 |
| myopic | 1517.42 | 4155 | 369 | 825 | 330 | 4593.87 | 129.65 | 38169.23 | 0 | 0.085 / 0.265 |
| champion | 1632.62 | 4478 | 336 | 531 | 334 | 4001.51 | 128.13 | 35274.60 | 711 | 7.277 / 9.510 |

| Profile | Method | USD/day | Fulfilled | Low margin | Negative episodes |
|---|---|---:|---:|---:|---:|
| urgent | road | 2400.50 | 86.17% | 88.33% | 0 |
| urgent | myopic | 2303.10 | 81.72% | 72.00% | 0 |
| urgent | champion | 2492.02 | 87.23% | 78.33% | 0 |
| dense | road | 972.24 | 89.53% | 89.04% | 0 |
| dense | myopic | 949.65 | 80.85% | 80.42% | 0 |
| dense | champion | 1011.16 | 85.45% | 84.50% | 0 |
| expensive | road | 1351.04 | 85.59% | 87.50% | 0 |
| expensive | myopic | 1299.51 | 76.40% | 69.32% | 0 |
| expensive | champion | 1394.69 | 81.61% | 74.24% | 0 |

## Paired effects

Champion minus comparator. Bootstrap resamples 24 day means (all seeds together), 10,000 draws. Win/tie/loss by day. Stress figures are fixed-decision rescoring, not new pricing or behavioral trials.

- road, overall: +58.03 USD/day [+40.42, +78.37], W/T/L [22, 0, 2], completed/day -1.85

- road, urgent: +91.52 USD/day [+47.83, +136.48], W/T/L [7, 0, 1], completed/day +0.83

- road, dense: +38.93 USD/day [+20.67, +58.01], W/T/L [7, 0, 1], completed/day -3.25

- road, expensive: +43.65 USD/day [+30.85, +58.04], W/T/L [8, 0, 0], completed/day -3.12

Contribution lift vs road under −20% / +20% line-item error (USD/day):
- vehicle: +56.07 / +60.00
- labor: +53.30 / +62.76
- fee: +61.30 / +54.76
- penalty: +58.21 / +57.86
- disruption: +52.29 / +63.78
- earned: +55.41 / +60.65

- myopic, overall: +115.21 USD/day [+88.54, +142.78], W/T/L [24, 0, 0], completed/day +4.03

- myopic, urgent: +188.92 USD/day [+156.16, +219.70], W/T/L [8, 0, 0], completed/day +4.33

- myopic, dense: +61.51 USD/day [+42.00, +80.04], W/T/L [8, 0, 0], completed/day +3.67

- myopic, expensive: +95.18 USD/day [+65.30, +132.49], W/T/L [8, 0, 0], completed/day +4.08

Contribution lift vs myopic under −20% / +20% line-item error (USD/day):
- vehicle: +110.06 / +120.36
- labor: +115.13 / +115.28
- fee: +113.56 / +116.85
- penalty: +113.24 / +117.17
- disruption: +118.21 / +112.20
- earned: +98.00 / +132.42

Service flags versus the preselected control on this panel: ['dense_service 0.8545 < 0.8553', 'low_service 0.8164 < 0.8464']

Offline audit: `python3 bench/economics/final.py audit` (no solver calls). [Full summary](summary.json) · [Journal](issued.jsonl) · [Metadata](meta.json). No reruns of issued keys.

Road data © OpenStreetMap contributors via Geofabrik, [ODbL 1.0](https://www.openstreetmap.org/copyright).
