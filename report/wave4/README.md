# Solomon 100 · Wave 4

18 sealed maps, three paired seeds per map. Vehicles first; distance only breaks fleet ties. Absolute 1e-9 tolerance for schedules and display ties. Incomplete methods receive no aggregate score.

| Method | Valid | Vehicles | BKS fleet matches | Matched gap % | Mean / max ms |
|---|---:|---:|---:|---:|---:|
| baseline | 54/54 | 447 | 12 | 54.08889472133097 | 0.282 / 0.493 |
| champion | 54/54 | 374 | 46 | 1.8031068616755181 | 970.009 / 970.053 |

Comparator minus champion. Bootstrap percentile intervals resample 18 maps, retaining all seeds (10,000 samples). Distance differences are conditional on equal vehicle counts.

- baseline: {"pairs": 54, "wtl": [54, 0, 0], "equal_fleet_n": 12, "saved": 73, "mean_saved": 1.3518518518518519, "ci95": [0.9074074074074076, 1.7777777777777777], "equal_fleet_mean_saved": 444.2244825679234, "distance_ci95": [352.96526920487076, 502.1137343751964]}

| Map | Control | Champion W/T/L | Missing | Vehicles saved by seed |
|---|---|---|---:|---|
| C103 | baseline | [3, 0, 0] | 0 | [3, 3, 3] |
| C104 | baseline | [3, 0, 0] | 0 | [0, 0, 0] |
| C106 | baseline | [3, 0, 0] | 0 | [1, 1, 1] |
| C203 | baseline | [3, 0, 0] | 0 | [2, 2, 2] |
| C204 | baseline | [3, 0, 0] | 0 | [1, 1, 1] |
| C206 | baseline | [3, 0, 0] | 0 | [1, 1, 1] |
| R103 | baseline | [3, 0, 0] | 0 | [2, 2, 2] |
| R104 | baseline | [3, 0, 0] | 0 | [3, 3, 3] |
| R106 | baseline | [3, 0, 0] | 0 | [2, 2, 2] |
| R203 | baseline | [3, 0, 0] | 0 | [0, 0, 0] |
| R204 | baseline | [3, 0, 0] | 0 | [2, 1, 1] |
| R206 | baseline | [3, 0, 0] | 0 | [0, 0, 0] |
| RC103 | baseline | [3, 0, 0] | 0 | [2, 2, 2] |
| RC104 | baseline | [3, 0, 0] | 0 | [2, 2, 2] |
| RC106 | baseline | [3, 0, 0] | 0 | [2, 2, 2] |
| RC203 | baseline | [3, 0, 0] | 0 | [1, 1, 1] |
| RC204 | baseline | [3, 0, 0] | 0 | [0, 0, 0] |
| RC206 | baseline | [3, 0, 0] | 0 | [1, 1, 1] |

0 missing/rejected records; see [summary](summary.json). [Routes](routes.svg) · [Timeline](timeline.svg) · [Raw schedules](raw.jsonl).

PyVRP 0.14.1 uses distances and times scaled by 10^6, a fixed cost exceeding the fleet times depot horizon, and a 950 ms stop request. This integer approximation is not the SINTEF double objective. Only independently replayed results count. If the development probe failed, no comparator is ranked.

Offline audit: `python3 bench/tw_report.py` from the repository root verifies saved schedules, hashes and timing, and rebuilds the summaries. Never repeat an issued trial. See [protocol](../../.auto/prompt.md) for recovery.
