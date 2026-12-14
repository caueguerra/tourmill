# Dispatch latency: same decisions, less work

The optional [fast Rust binary](../../src/fast_dispatch/) accepts the Wave 6C numeric snapshot format. It is separate from the frozen service binary. Replay uses incremental matrix encoding directly; the Playground, Replay solver pins, SDK and historical evaluators do **not** switch to a different policy or worker.

## Incremental insertion labels

[The label evaluator](../../src/fast_dispatch/labels.rs) handles both full slot scans and best-per-truck cache misses. A forward pass stores departure time, distance and available capacity at each future insertion cut, starting after the locked cargo. A backward pass propagates the latest feasible arrival through directed legs, service, depot returns and reloads. Bounds round outwards, so a close call still gets an exact check. Unchanged driver schedules reuse their labels; a change in any stop or trip boundary invalidates them. Large IDs and long routes use exact manifest comparison instead of a packed key.

The build is linear in route length. Screening each cut takes constant time. For surviving cuts, only the affected suffix is replayed, preserving the exact order of floating-point additions and stable ties. An all-feasible scan can still be quadratic. The immutable reference `route` remains the oracle for [differential tests](../../src/fast_dispatch/tests.rs).

In a separate native-only comparison against the pre-label fast binary in `results.json`, the two persistent workers alternated order six times on each of 356 identical fresh fixture snapshots. All 2,136 pairs matched on every non-timing response byte. Mean native latency fell from 2.43 to 1.92 ms (standard), 6.15 to 4.62 ms (larger), and 0.34 to 0.31 ms (single arrivals). This includes native initialization, not Python or process lifecycle. The machine was busy: two process-per-day comparisons timed out during shutdown and a separate full benchmark stopped on the stock process watchdog. No timeout was relaxed, and no incomplete run is included in these estimates.

## Earlier end-to-end measurements (before insertion labels)

Mean wall-clock milliseconds per batch, including startup, teardown and final accounting amortized over the day. Speedup is a ratio of total elapsed times, not an average of individual speedups. [Recorded results](results.json) include per-day times, per-stage means, p95, binary hashes and encoder measurements.

| Synthetic workload | Batches per arm incl. repeats | Stock one-shot | Fast one-shot | Fast worker | Stock / worker |
|---|---:|---:|---:|---:|---:|
| Standard: 6–8 trucks, 9 batches | 324 | 17.36 | 11.15 | 3.68 | 4.72× |
| Larger: 12–16 trucks, 18 batches | 216 | 31.21 | 18.02 | 6.51 | 4.80× |
| Supplemental: 4 trucks, 44 single arrivals | 528 | 12.00 | 10.79 | 0.80 | 14.95× |

**The 10× target was reached only on the single-arrival diagnostic.** It was added after the initial two workloads to test sensitivity to process overhead. In that case the stock process/transport portion alone averaged 9.99 ms; the stock native calculation averaged 1.15 ms. On the larger workload search still dominates the optimized path. The smallest and largest speedups are not interchangeable. There is no claim of improved route quality or a general production speedup.

Measurements: Apple M5 Pro, macOS 27.2.1 arm64, Python 3.12.6, Rust 1.100.1, release builds, serial execution on a shared machine, no core pinning. Three repetitions in rotating order for each fixture. The standard set uses 12 fresh synthetic days across four reused OSM geographies and three profiles. The four larger days interleave two independent demand streams at the same depot, doubling the fleet and remapping orders by release. The four supplemental days start with 20 orders and release another 44 individually at four-minute intervals. No old campaign episodes or historical dispatch evaluations are used. These are **latency** measurements, not new holdout evidence. Roads © OpenStreetMap contributors, [ODbL 1.0](https://www.openstreetmap.org/copyright), [provenance](../../bench/road/README.md).

All 1,068 batch observations per arm (356 distinct snapshots) matched the reference byte-for-byte on input and on output excluding only timing. The runner also checks disruption IDs, vehicle execution and full reconciled day ledgers. Every arm independently advances its own state. A mismatch, failed process, illegal action or late result fails the run; no retries. Search remains single-threaded with the same 90 ms internal cutoff and strict 100 ms native limit. As with any time-budgeted search, if one version hits a cutoff, identical output is not guaranteed. These tests establish parity on the measured workloads, not every possible future input.

`mean_ms` includes one new worker per day, all snapshots, and the physical and cash ledger. `batch_p95_ms` times individual reveal-through-apply calls and excludes day setup and finalization. `native` is decode through decision, `initialize` and `search` split it for fast modes. `transport` is the residual of the process exchange minus native time; it includes serialization, pipe and scheduling overhead and, for one-shot, process lifecycle. Trace comparisons, fixture generation, reading matrices from disk and compilation are excluded. Raw `runs` timings are ns; the checked-in summary keeps `day_ms` in fixture-major, repeat-minor order.

## Run from repository root

POSIX, Python 3.10+ and current stable Rust. No third-party packages. Cargo is offline. The benchmark verifies the reference sources and builds both binaries in `src/fast_dispatch/target` before timing.

```sh
python3 -B benchmarks/dispatch/benchmark.py --output /tmp/tourmill-latency.json
python3 -B benchmarks/dispatch/encode_replay.py > /tmp/tourmill-encoding.json
python3 -B -m unittest discover -s benchmarks/dispatch
python3 -B -m unittest discover -s tools/replay/tests
cargo test --release --offline --locked --manifest-path src/fast_dispatch/Cargo.toml
cargo clippy --release --offline --locked --manifest-path src/fast_dispatch/Cargo.toml --all-targets -- -D warnings
```

The [encoder microbenchmark](encode_replay.py) compares the previous Replay encoder to the new one on identical directed arcs, checking every byte and ID list. Five runs, median total encoding time per day. The 64-stop / 32-batch case improved from 9.84 to 1.60 ms per day (6.17×). Larger encoder-only fixtures exceed the Replay importer's limit of 64 orders/day and are stress tests only. This is not the same baseline as the service benchmark, whose serializer already packs whole rows.

## Fast path and integration

- The [build overlay](../../src/fast_dispatch/build.rs) operates only in Cargo's output directory. It shares the seeded road construction while keeping the two overflow policies separate. Unique source seams fail closed on drift. The [slot cache](../../src/fast_dispatch/slots.rs) stores per-driver choices for one snapshot, compares complete keys, bypasses oversized keys and preserves stable tie order. Full scans still use the complete sorted alternatives. [Beam expansion](../../src/fast_dispatch/beam.rs) ranks children in original order, recomputes the changed driver's route and sums in original floating-point order before cloning only survivors. Search rounds, width, and seeds are unchanged.
- [Replay encoding](../../tools/replay/road.py) extends directed rows only as IDs become visible. The cache belongs to one state and assumes its arc values are immutable. Prefix changes, lookup replacement and failed extensions cause rebuilds. No unreleased vertices are accessed. A complete matrix remains on the wire.
- One-shot: `src/fast_dispatch/target/release/fast_dispatch candidate` reads one service payload to EOF. Persistent: append `--worker`. The worker writes `READY` followed by a newline once. Each input and output is framed by a little-endian u32 byte length. Send one complete snapshot at a time, max 16 MiB. Responses are at most 1 MiB and begin with elapsed ns, followed by the unchanged action and manifest lines and `END`. `profile` instead of `candidate` adds initialization ns after elapsed ns. Use trusted native snapshots only; the frozen parser assumes well-formed input. No job or routing state is reused between frames.
- The [Python worker client](worker.py) enforces bounded I/O and kills/reaps on failure. Startup has a 3 s deadline. One-shot has a 150 ms post-READY watchdog; each persistent exchange has one 150 ms deadline including the write. Use `with Worker(binary) as worker:` and `worker.request(payload)`; the caller must decode, check the native time and verify decisions. [The benchmark](benchmark.py) demonstrates this end to end.
