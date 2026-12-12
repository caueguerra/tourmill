# PyVRP 0.14.1 · supplemental comparison

This comparison was run **after** the original Wave 4 evaluation, with no changes to Tourmill and no retries of its trials. The control is a particular integer PyVRP configuration, not an exact implementation of the SINTEF floating-point problem. All distances and schedules below were independently recomputed in double precision. [Combined statistics by map](summary.json) · [Peer-only results](raw.jsonl) · [Issued keys](issued.jsonl) · [Hashes](meta.json)

| 54 trials per method | Vehicles | Reference fleet matches | Mean / max solve ms |
|---|---:|---:|---:|
| Tourmill #197 | 374 | 46 | 970.01 / 970.05 |
| PyVRP 0.14.1 | 394 | 29 | 951.09 / 951.70 |

**Fleet:** Tourmill saved 20 vehicles, or 0.370 per trial (95% interval 0.167–0.574). **Equal-fleet distance:** on 34 common-fleet trials, PyVRP was shorter by 6.60 distance units on average (95% interval 0.60–13.63). The methods matched the published fleet on different subsets, so comparing their conditional reference gaps directly would be misleading.

The champion won 25, tied 18 and lost 11 seed pairs. Ties use 1e-9 distance tolerance after a fleet tie. Intervals use 10,000 bootstrap samples of the 18 maps with all three seeds together; the distance statistic is conditional on fleet ties. None of the 54 peer-only trials failed or exceeded the one-second limit. This comparison pairs identical inputs and seeds, not simultaneous executions or identical search time.

## What changed

The [original probe](original-probe.jsonl) rejected C107. A development diagnostic reproduced an infeasible result with 50 units of excess load and zero time warp. Distance and time were in millionths, but the load penalty applied to unscaled demand units. Scaling **both** demand and capacity by the same factor retained the exact capacity constraint while making violations meaningful on the solver's cost scale. Both original seeds on all 12 [development maps](development.jsonl) passed the repaired adapter before it saw the holdout.

The adapter uses NumPy 2.5.5 and PyVRP 0.14.1. All times, service durations and distances use scale 1,000,000; Euclidean edges are rounded to the nearest scaled integer. Every active vehicle incurs a fixed cost one scaled unit above the full available fleet's summed depot horizons. Thus, among feasible solutions one fewer vehicle dominates any possible travel saving. The adapter checks the scaled objective and distance; the external verifier checks the unrounded schedule and true costs. Fleet cap, depot opening and closing and customer windows come from the raw instance. PyVRP is asked to stop at 950 ms to allow iteration completion. Model construction, search and route extraction are timed; input parsing, imports and independent verification are excluded. Thread counts are limited to one. No solutions, names or reference data were supplied to the solver.

## Reproducibility

Use `python3 bench/tw_supplement.py audit` from the repository root to regenerate `summary.json` from the original and supplemental evidence. The command defaults to audit; no solver runs. For the adapter regression tests, install `pyvrp==0.14.1` and `numpy==2.5.5` in an isolated Python 3.12 environment and run `python bench/test_tw_peer.py`. The one-time collector uses `target/fastpy/bin/python`. Its `start` mode refuses existing evidence; `continue-unissued` is only for a verified interrupted run with matching metadata. Neither is needed here.

## Per-map outcomes

W/T/L and vehicle savings favor Tourmill. Each row covers three paired seeds.

| Map | W/T/L | Vehicles saved |
|---|---:|---:|
| C103 | 0/3/0 | 0 |
| C104 | 0/3/0 | 0 |
| C106 | 0/3/0 | 0 |
| C203 | 0/3/0 | 0 |
| C204 | 0/3/0 | 0 |
| C206 | 0/3/0 | 0 |
| R103 | 3/0/0 | 3 |
| R104 | 2/0/1 | 0 |
| R106 | 3/0/0 | 3 |
| R203 | 3/0/0 | 2 |
| R204 | 1/0/2 | 1 |
| R206 | 1/0/2 | 0 |
| RC103 | 3/0/0 | 2 |
| RC104 | 0/0/3 | 0 |
| RC106 | 3/0/0 | 3 |
| RC203 | 3/0/0 | 3 |
| RC204 | 0/0/3 | 0 |
| RC206 | 3/0/0 | 3 |
