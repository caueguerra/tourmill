# Wave 2: paired generalization report

**Paused after attempt 100.** Wave 2 met the 0.85% holdout target. The paired gain is positive, but smaller than the practical threshold for automatically starting Wave 3. This is not a finding of no effect.

## Recovery and comparability

The trace for the prior turn reports an unexpected Pi provider interruption without automatic resume, after the native cap had logged #100. It does not identify a deeper cause. The native log had both segments and all 100 consecutive results, the tree was clean, and the output directory created before any final solve was absent. No prior evaluation process or committed output was found. The missing champion tag was created after matching the source across #93, #98, #99, #100 and HEAD to the archived run signatures. `bench/final2.py` was then run once, not retried. No development result or original tag was replaced.

The [frozen manifest](../../wave2.json) contains 20 previously unused X maps and three paired seeds each. Both prior split IDs were excluded. Selection used size, depot, customer spacing, stops per capacity and slack at the load bound, not measurements. All maps have equal weight. The 60 observations per solver are not 60 independent maps. The score is 100 × (verified integer distance − frozen BKS) / BKS; negative values are not clamped. The free fleet has no vehicle cost. BKS is a published reference, not necessarily the optimum.

## One-shot holdout

| Method | Mean gap (95% map bootstrap) | Median | Worst | Mean / max solve ms | Mean within-map seed variance (pp²) |
|---|---:|---:|---:|---:|---:|
| Wave 1 | 0.8434% [0.5798, 1.1195] | 0.7212% | 2.4773% | 962.31 / 962.76 | 0.0830 |
| Wave 2 | 0.7731% [0.5153, 1.0392] | 0.6734% | 2.0962% | 962.34 / 962.85 | 0.0595 |
| PyVRP 0.11.3 | 16.4217% [2.1724, 44.2883] | 2.8689% | 278.0195% | 908.05 / 935.31 | 0.1487 |

| Wave 2 versus | Mean gap reduction (percentage points) | Paired 95% CI (pp) | Map W/T/L | Seed-pair W/T/L |
|---|---:|---:|---:|---:|
| Wave 1 | 0.0703 | [0.0074, 0.1336] | 17/0/3 | 33/1/26 |
| PyVRP | 15.6486 | [1.4913, 43.5256] | 20/0/0 | 59/0/1 |

Intervals use 10,000 percentile bootstrap samples of 20 maps with replacement, keeping all paired seeds together (RNG seed 1977). Positive differences favor Wave 2. The paired interval, not overlap of separate mean intervals, estimates the improvement. These are descriptive intervals for this sample of X maps, not guarantees for other routing workloads. Map wins compare three-seed means; individual wins compare verified costs for one map and seed.

**Decision.** Before opening results, the recovery gate required a complete valid comparison, a paired interval above zero, a majority of map wins, and at least 0.10 percentage points of mean improvement over Wave 1. Only the effect-size requirement failed. The point estimate of 0.0703 pp is below the threshold; the interval spans it. No #101 was run. This holdout is spent and must not be reused as unseen evidence.

## Timing, exceptions and outliers

The frozen caller measured each single-threaded solve after input parsing, including preprocessing, with one second of wall time and a separate parent watchdog. Trials were sequential with rotating solver order, not CPU affinity pinned. Both Rust solvers reserve 35 ms and shift to closing work around 962 ms. PyVRP uses one available vehicle per customer to implement a free fleet, single-thread numerical library settings, and an absolute stop callback checked between iterations. Its timed region includes matrix construction, model setup and route extraction. A 962 ms PyVRP stop request failed the development deadline/completeness check at #51; that panel was not scored. The complete #52 development panel and holdout used a 900 ms request and the same strict 1,000 ms acceptance test. This costs PyVRP search time; the numbers compare these configurations, not intrinsic solver rankings.

All 180 holdout outputs passed, with no missing, infeasible or late solves. **PyVRP returned 375 singleton routes on X-n376-k94 on every seed**, costing 558,384 against 147,713. These are feasible but very poor and dominate its mean. No result was removed or retried. The median is more descriptive of typical performance. The saved output alone does not establish why PyVRP returned those routes.

## Development and provenance

The 50 Wave 2 attempts comprised 9 keeps, 39 discards and 2 rejected checks (#53 and #55, Clippy). The two-seed Wave 1 control was 0.8188% (#51). The final three unchanged-source panels averaged 0.6314% (0.6048%, 0.6356%, 0.6539%), above the 0.50% development target. #98 added only replay tests. Its lower score is not an algorithmic improvement. The last solver change (#93) did not repeat its small advantage over #78. More convincing paired gains came from #67 soft overload repair and #78 recombination between independent trajectories. The original Wave 1 holdout score of 1.0587% is not the comparator here.

| Local tag | Git revision | SHA-256 of archived release binary |
|---|---|---|
| `tourmill-champion` | `de0b8eb4a873de90aecf27e980d840048e97c32d` | `b5ad613386ca02a49570c543890f72542e6c70cc130c5ec8bd8984233d9c4984` |
| `tourmill-wave2-champion` | `38fa778f57539b55d4fac20954c9c4b98db521ef` | `c8bb349c5741c2fd1fa137429a7689fb6d629c41c3dc07ca520566ec6d6696bf` |

From the project root run `python3 bench/audit2.py` to reverify the archived [raw trials](raw.jsonl), [summary](summary.json), bootstrap intervals, per-map outcomes and SVG syntax **without running any solver**. See [experiment history](../../.auto/log.jsonl) and [one-shot evaluator](../../bench/final2.py). The SVGs compare the seed with the greatest absolute paired gap difference on each map, not a typical seed; all seeds count equally for scoring. Examples: [largest mean gain](X-n115-k10.svg), [largest mean regression](X-n491-k59.svg).

## Per-map results

Values are mean gaps to BKS (%). W/T/L columns are from Wave 2's perspective across all three seeds. Map links open the route comparisons.

| Map | Wave 1 | Wave 2 | PyVRP | vs W1 | vs PyVRP |
|---|---:|---:|---:|---:|---:|
| [X-n172-k51](X-n172-k51.svg) | 0.1579 | 0.1301 | 1.0466 | 1/0/2 | 3/0/0 |
| [X-n157-k13](X-n157-k13.svg) | 0.0138 | 0.0356 | 0.5807 | 1/1/1 | 3/0/0 |
| [X-n125-k30](X-n125-k30.svg) | 0.8288 | 0.5990 | 1.5070 | 2/0/1 | 3/0/0 |
| [X-n115-k10](X-n115-k10.svg) | 0.4053 | 0.0235 | 0.0706 | 3/0/0 | 2/0/1 |
| [X-n120-k6](X-n120-k6.svg) | 0.1725 | 0.1050 | 0.9976 | 2/0/1 | 3/0/0 |
| [X-n209-k16](X-n209-k16.svg) | 0.3219 | 0.3034 | 3.7241 | 1/0/2 | 3/0/0 |
| [X-n251-k28](X-n251-k28.svg) | 0.7764 | 0.6445 | 3.2770 | 2/0/1 | 3/0/0 |
| [X-n247-k50](X-n247-k50.svg) | 1.9263 | 1.5775 | 2.4718 | 2/0/1 | 3/0/0 |
| [X-n228-k23](X-n228-k23.svg) | 0.7459 | 0.7277 | 2.0705 | 2/0/1 | 3/0/0 |
| [X-n294-k50](X-n294-k50.svg) | 0.5965 | 0.5902 | 2.8859 | 2/0/1 | 3/0/0 |
| [X-n376-k94](X-n376-k94.svg) | 0.0291 | 0.0287 | 278.0195 | 2/0/1 | 3/0/0 |
| [X-n331-k15](X-n331-k15.svg) | 1.0310 | 0.9914 | 4.6932 | 1/0/2 | 3/0/0 |
| [X-n336-k84](X-n336-k84.svg) | 1.2846 | 1.1492 | 3.0587 | 2/0/1 | 3/0/0 |
| [X-n327-k20](X-n327-k20.svg) | 1.4686 | 1.3282 | 4.4990 | 2/0/1 | 3/0/0 |
| [X-n303-k21](X-n303-k21.svg) | 1.0582 | 0.9937 | 2.9889 | 1/0/2 | 3/0/0 |
| [X-n429-k61](X-n429-k61.svg) | 0.9117 | 0.8643 | 3.4464 | 2/0/1 | 3/0/0 |
| [X-n459-k26](X-n459-k26.svg) | 2.1942 | 2.0175 | 5.5470 | 2/0/1 | 3/0/0 |
| [X-n491-k59](X-n491-k59.svg) | 1.3362 | 1.5934 | 3.8992 | 0/0/3 | 3/0/0 |
| [X-n502-k39](X-n502-k39.svg) | 0.1936 | 0.1748 | 1.1373 | 2/0/1 | 3/0/0 |
| [X-n469-k138](X-n469-k138.svg) | 1.4152 | 1.5844 | 2.5124 | 1/0/2 | 3/0/0 |
