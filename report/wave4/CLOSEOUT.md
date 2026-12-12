# Wave 4 closeout · Solomon 100

[Original paired report](README.md) · [Route map](routes.svg) · [Vehicle timeline](timeline.svg) · [External comparison](pyvrp/README.md) · [Frozen protocol](../../wave4.json)

Tourmill used **374 vehicles across 54 trials**, down from the I1 baseline's 447. The champion used fewer vehicles on 42 trials, tied on fleet and reduced distance on the other 12, and won all 54 under the vehicles-first rule. The mean reduction was 1.352 vehicles per trial (95% map-bootstrap interval 0.907–1.778). When the two methods used the same fleet, the mean distance reduction was 444.22 (95% interval 352.97–502.11). The baseline stops after construction, so this measures the value of adding search, not a comparison at equal consumed CPU time.

## Protocol and provenance

- 18 previously sealed 100-customer instances across C1, C2, R1, R2, RC1 and RC2, three fixed seeds per map. No dropped trials or deadline exceptions. This panel is now spent.
- Binary64 Euclidean travel; wait until opening, start service by the due time, then finish service and return by depot closing. Schedule tolerance 1e-9. The independent Python verifier checks every customer, load, fleet and depot endpoints. Time includes construction and preprocessing after parsing, excludes output and verification, and must be below one second. One solver thread, serial trials.
- The champion matched the [SINTEF hierarchical reference](https://www.sintef.no/projectweb/top/vrptw/100-customers/) fleet on 46/54 trials. Its mean signed distance gap on **only those 46** was 1.8031%. The reference sums to 366 vehicles with the same multiplicities. The distance comparison is not a fleet penalty or a proof of optimality.
- The 50 native attempts (#151–200) retained 32 results including the baseline, discarded 17 and rejected one on paired replay. The development selection rule was `V + D/(D+R)` across 24 trials: first minimize vehicles, then distance. `tourmill-wave4-baseline` is #151. `tourmill-wave4-champion` at the cap contains #197's selected solver. All three terminal replications used 177 vehicles and matched 21/24 fleets, with distances from 25,802.62 to 25,816.82. Small differences in wall-clock distance are noisy.
- Time-aware relocation, guided one- and two-stop ejections, and repeated removal attempts reduced fleet size. Regret repair, time-space reconstruction and synchronized repairs shortened routes. Removing the infeasible annealing phase tied its result; the additional cleanup, not that phase, explained its apparent gain.

## Audit without rerunning solvers

`python3 bench/tw_report.py` replays the archived [108 results](raw.jsonl) against raw Solomon inputs, verifies their schedules, and regenerates the original report and SVGs. The [journal](issued.jsonl) has 108 unique keys matching results in order. [Metadata](meta.json) records the script and binary hashes **at the original freeze**, before the later adapter repair. Use the champion tag for those script versions. `python3 bench/tw_supplement.py audit` validates the separate PyVRP evidence and computes the combined [statistics](pyvrp/summary.json). No optional solver packages are needed for either audit. Do not launch the original evaluator or issue more trials.

The original development qualification of PyVRP failed on C107 and the original holdout run correctly excluded it. The later supplemental comparison preserved that failure and all archived Tourmill results, and ran only the previously unissued external solver keys. It is not part of the original selection protocol.
