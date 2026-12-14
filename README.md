# Tourmill

A single-threaded Rust solver for capacitated routing, time windows and dynamic delivery dispatch.

[Dispatch performance and opt-in worker](benchmarks/dispatch/README.md) · [Wave 6C service results](report/wave6c/README.md) · [Wave 6B economic results](report/wave6b/README.md). The research campaign is paused at attempt #400.

## Wave 6A · static road dispatch

On 24 fresh synthetic demand days in Luxembourg City and Vaduz, each with three policy seeds, the new policy completed **5,606 incoming deliveries** versus **5,548** for the road-adapted Wave 5 control. Both used 492 active truck-days. The new policy drove 371 km farther and disrupted 176 more stops across the panel. All 2,160 decisions across three policies passed verification under 100 ms.

[Findings and limitations](report/wave6/CLOSEOUT.md) · [Per-area results](report/wave6/README.md) · [Development replay](report/wave6/development-replay.json) · [Road data and build instructions](bench/road/README.md)

Static roads © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0, via Geofabrik. The benchmark does not model live traffic. `python3 bench/road/final.py audit` verifies saved decisions offline without issuing new trials.

## Wave 5 · dynamic dispatch

On 24 synthetic holdout days × three policy seeds, Tourmill accepted **4,684 of 6,090** new requests and delivered **4,616** after cancellations. That’s 557 more deliveries than cheapest insertion and 204 more than constrained replanning, with the same 504 active truck-days. The tradeoff: 2,265 disrupted stops versus zero for insertion and 4,749 for replanning. All 2,160 decisions across the three policies passed the simulator; the champion’s slowest decision took 5.16 ms against a 100 ms limit.

[Wave 5 report](report/wave5/README.md) · [Protocol](.auto/archive/wave5/prompt.md) · [Offline Playground replay and schema](replay/README.md) · [Frozen manifest](wave5.json)

`python3 bench/dynamic/final.py audit` verifies saved decisions without running a policy. Build `dispatch` with `cargo build --release --locked`; `python3 bench/dynamic/checks.py` checks the physical model, causality and development replay. The separate `dispatch policy` and `dispatch replan` entry points consume numeric snapshots from the simulator, not a live API. No prior CLI format changed.

## Wave 4 · Solomon 100 with time windows

On 18 held-out maps with three seeds each, `tourmill-wave4-champion` used **374 vehicles** versus **447** for the initial insertion baseline. It matched the published fleet on 46/54 trials. Those 46 averaged a 1.80% distance gap. All Tourmill solutions passed independent schedule verification within one second.

The later [PyVRP comparison](report/wave4/pyvrp/README.md) used 394 vehicles. PyVRP traveled 6.60 units less on average in the 34 pairs with equal fleets. The comparison uses scaled integers internally and a different stopping margin; see the [Wave 4 closeout](report/wave4/CLOSEOUT.md) for the protocol and original comparator exclusion.

[Route comparison](report/wave4/routes.svg) · [Vehicle timeline](report/wave4/timeline.svg) · [Original report](report/wave4/README.md) · [Solomon manifest](wave4.json)

Audit saved results with `python3 bench/tw_report.py` and `python3 bench/tw_supplement.py audit`. Neither command runs a solver. All four evaluation panels are spent.

## Wave 3 · short deadlines

`tourmill-wave3-champion` averaged **1.2093%** gap at 100 ms on 20 new maps, versus 1.3529% for margin-adapted Wave 2. All 300 Wave 3 holdout solves passed. Four HGS deadline misses remain unscored. See the [audit and methods](report/wave3/CLOSEOUT.md), [five-deadline frontier](report/wave3/README.md) and [route comparisons](report/wave3/routes.svg). Do not replay this holdout.

## Wave 2 · 20 fresh maps × three paired seeds

`tourmill-wave2-champion` averaged **0.7731% above BKS**, compared with **0.8434%** for `tourmill-champion` on the same maps. Wave 2 won 17 of 20 map means. Its paired gain was 0.0703 percentage points (95% map bootstrap interval 0.0074–0.1336), below the 0.10-point threshold for automatic continuation. Wave 3 proceeded under separate authorization. Both prior holdouts are now spent.

All 180 results passed independent verification, including PyVRP 0.11.3. Its stop margin and a severe singleton-route outlier matter for interpretation. See the [Wave 2 report](report/wave2/README.md) for all methods, per-map W/T/L, timing, uncertainty and route plots. Recheck the [archived trials](report/wave2/raw.jsonl) without rerunning the benchmark: `python3 bench/audit2.py`.

## Wave 1 · original result

On the 12 held-out maps × three paired seeds, the champion averaged **1.0587% above published best known**, versus 5.3524% for Clarke–Wright + intra-route 2-opt. Worst individual gaps were 3.2011% and 8.6749% respectively. The champion won all 36 comparisons against the baseline; it did not reach the 1% stretch goal. The slowest champion solve took 962.68 ms or less. All 72 outputs were independently verified. The comparisons are paired on maps and seeds; these are 12 layouts, not 36 independent layouts. BKS is not necessarily optimal.

The development best was 0.6623%; the unchanged final replication was 0.6635%. The development score reflects selection across attempts. Do not use these holdout results to tune the next solver and then call them unseen. Freeze a fresh independent test set for future claims. PyVRP was not installed and no external solver comparison is claimed.

- [Holdout means, worst gaps and per-map results](report/summary.json): `summary` in baseline, champion order. Each row is ID, baseline mean gap %, champion mean gap %, wins, ties, losses for the champion over the three seeds.
- [Raw routes, times, costs and seeds](report/holdout.json) in baseline, champion order. [SVGs](report/) show the first precommitted seed per map, left baseline and right champion.
- [Experiment log](.auto/log.jsonl), [playbook](.auto/prompt.md), [manifest](manifest.json), [source rules](https://galgos.inf.puc-rio.br/cvrplib/en/cvrp).

## Running locally

Use Rust with Clippy and Python 3.10+. On Homebrew, add `/opt/homebrew/opt/rustup/bin` and `~/.cargo/bin` to PATH if needed. The solver has no third-party dependencies. Build with `cargo build --release --locked`. Run `./.auto/checks.sh` for reference validation, negative tests, release tests and Clippy. The native research session is capped: do not run more attempts on this split.

`target/release/tourmill vrptw SEED` reads `fleet capacity node_count` followed by rows of `x y demand ready due service`, depot first. Use Solomon-scale nonnegative integer inputs. Stops are numbered by row starting at zero. The one-second budget includes preprocessing. After `READY`, the header contains elapsed ns, time to first feasible solution in ns, move count and `-1` (distance is independently verified); each following route starts and ends with `0`, followed by `END` on its own line.

`target/release/tourmill SEED --ms 1000` reads capacity followed by `x y demand` triples from stdin, depot first (demand 0), then customers in ID order. Use valid X-scale integer data only, with positive demands no larger than capacity. Output: `READY`, elapsed nanoseconds, candidate count, first and best incumbent times in nanoseconds, cost, zero-delimited routes, `INITIAL`, construction routes and `END`. The immutable caller times `solve`, including preprocessing, without parsing or serialization. `bench/measure.py` enforces the one-second cutoff plus a separate subprocess hang watchdog. One solver thread, not CPU affinity pinning.

For deterministic CVRP debugging, substitute `--moves N` for `--ms 1000` using the same stdin format. The move limit is an upper bound on counted candidate steps, not a timing surrogate. Data access is restricted by design: the solver receives the problem struct, seed and budget, not file metadata or reference tours. There is no security sandbox.

## Research history

The public history preserves the file tree of every research revision. Author and committer email normalization changed commit IDs. For SHA references embedded in the original logs and reports, use the [research-to-public revision map](report/revisions.tsv) or the matching `tourmill-*` tags. The published Wave 4 champion is the frozen solver, not the later reporting and comparator changes.

## Wave 1 revisions

`tourmill-baseline` is the first passing revision. `tourmill-champion` marks the cap with solver code from #42. The one-shot holdout script used release binaries saved under `target/results/` by SHA-256 of the respective `src/lib.rs`. Build artifacts are ignored; the full holdout outputs are committed. Do not rerun holdout for selection. The benchmark, seeds, input data, executable wrapper, verification and scoring were unchanged from baseline through the cap.
