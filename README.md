# Tourmill

A single-threaded Rust CVRP solver and a frozen CVRPLIB X experiment. **Stopped after 50 logged attempts.** All Git history and tags are local.

## Result

On the 12 held-out maps × three paired seeds, the champion averaged **1.0587% above published best known**, versus 5.3524% for Clarke–Wright + intra-route 2-opt. Worst individual gaps were 3.2011% and 8.6749% respectively. The champion won all 36 comparisons against the baseline; it did not reach the 1% stretch goal. The slowest champion solve took 962.68 ms or less. All 72 outputs were independently verified. The comparisons are paired on maps and seeds; these are 12 layouts, not 36 independent layouts. BKS is not necessarily optimal.

The development best was 0.6623%; the unchanged final replication was 0.6635%. The development score reflects selection across attempts. Do not use these holdout results to tune the next solver and then call them unseen. Freeze a fresh independent test set for future claims. PyVRP was not installed and no external solver comparison is claimed.

- [Holdout means, worst gaps and per-map results](report/summary.json): `summary` in baseline, champion order. Each row is ID, baseline mean gap %, champion mean gap %, wins, ties, losses for the champion over the three seeds.
- [Raw routes, times, costs and seeds](report/holdout.json) in baseline, champion order. [SVGs](report/) show the first precommitted seed per map, left baseline and right champion.
- [Experiment log](.auto/log.jsonl), [playbook](.auto/prompt.md), [manifest](manifest.json), [source rules](https://galgos.inf.puc-rio.br/cvrplib/en/cvrp).

## Running locally

Use Rust with Clippy and Python 3.10+. On Homebrew, add `/opt/homebrew/opt/rustup/bin` and `~/.cargo/bin` to PATH if needed. The solver has no third-party dependencies. Build with `cargo build --release --locked`. Run `./.auto/checks.sh` for reference validation, negative tests, release tests and Clippy. The native research session is capped: do not run more attempts on this split.

`target/release/tourmill SEED --ms 1000` reads capacity followed by `x y demand` triples from stdin, depot first (demand 0), then customers in ID order. Use valid X-scale integer data only, with positive demands no larger than capacity. Output: `READY`, elapsed nanoseconds and candidate count, one zero-delimited route per line, `END`. The immutable caller times `solve`, including preprocessing, without parsing or serialization. `bench/measure.py` enforces the one-second cutoff plus a separate subprocess hang watchdog. One solver thread, not CPU affinity pinning.

For deterministic debugging, substitute `--moves N` or use `python3 bench/measure.py X-n101-k25 100000` after building. The move limit is an upper bound on counted candidate steps, not a timing surrogate. Data access is restricted by design: the solver receives the problem struct, seed and budget, not file metadata or reference tours. There is no security sandbox.

## Revisions

`tourmill-baseline` is the first passing revision. `tourmill-champion` marks the cap with solver code from #42. The one-shot holdout script used release binaries saved under `target/results/` by SHA-256 of the respective `src/lib.rs`. Build artifacts are ignored; the full holdout outputs are committed. Do not rerun holdout for selection. The benchmark, seeds, input data, executable wrapper, verification and scoring were unchanged from baseline through the cap.
