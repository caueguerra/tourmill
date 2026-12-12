# Tourmill SDK · 0.1.0-rc.1 · local only

Solve in-process from typed records. No research CLI, service, subprocess per call, network at solve time or hidden fleet state. **Local release candidate pending independent review.** Commands below start at the repository root. Tested on Apple Silicon macOS 27.2.1, Rust/Cargo 1.100.1, CPython 3.12.6, PyO3 0.27.2 and maturin 1.9.6. Other platforms/interpreters are not qualified.

## First route

Have a native build toolchain, `cargo` and `rustc` on PATH (Homebrew rustup here: `export PATH="/opt/homebrew/opt/rustup/bin:$PATH"`). The Rust SDK has its own manifest and lockfile and depends directly on the adjacent root library. Use an isolated target:

```sh
export CARGO_TARGET_DIR="$PWD/sdk/target"
cargo run --release --locked --manifest-path sdk/Cargo.toml --example capacity
```

From an existing Rust application, add `tourmill-sdk = { path = "/absolute/path/to/tourmill/sdk" }` under `[dependencies]`. No separate solver installation. For example:

```rust
use tourmill_sdk::{solve, Budget, Capacity, Customer, Error};
fn main() -> Result<(), Error> {
    let p = Capacity { depot: (0, 0), capacity: 3, customers: vec![
        Customer { id: 42, xy: (3, 4), demand: 2 },
    ]};
    let s = solve(&p, 7, Budget::Moves(5000))?;
    println!("{:?} distance {}", s.routes[0].ids, s.distance); // [0, 42, 0] 10
    Ok(())
}
```

For Python, use CPython with `venv`, pip and development headers. The script creates **two fresh environments** under `sdk/target/install.*`, installs the build tool, builds the locked release wheel and installs just that wheel with `--no-index --no-deps`. It changes to a temporary directory outside this checkout, checks for an import collision, checks the installed path and typing files, solves, runs tests and runs all Python examples. Initial build may download build dependencies. No wheel upload. Keep the printed environment or install the printed wheel into another clean environment for the same Python ABI/platform.

```sh
PYTHON=python3 bash bindings/python/install.sh
# Set PY to the absolute 'Installed Python' path printed at the end, e.g.:
PY=$(ls -td "$PWD"/sdk/target/install.*/clean | head -1)/bin/python
"$PY" -I - <<'PY'
from tourmill import Capacity, Customer, solve
p = Capacity((0, 0), 3, [Customer(42, (3, 4), 2)])
s = solve(p, seed=7, moves=5000)
print(s.routes[0].ids, s.distance)  # [0, 42, 0] 10.0
PY
```

The local distribution is `tourmill-local`, import `tourmill`. No runtime Python dependencies. `-I` avoids checkout/PYTHONPATH shadowing. Do not overlay another distribution providing `tourmill`. Inputs are borrowed in Rust; PyO3 copies bounded Python lists and tuple coordinates before releasing the GIL for validation, optimization and verification. Results are owned copies. Independent callers may run concurrently; don't mutate an input while submitting it.

## What v1 supports

| Call | Model and objective | Result | Examples |
|---|---|---|---|
| `solve` | Positive deliveries, free fleet; minimize sum of **individually rounded** Euclidean edges | `Solution`, no schedule; wall or move limit | [Rust](../../sdk/examples/capacity.rs) · [Python](../../bindings/python/examples/capacity.py) |
| `solve_timed` | At most `fleet` vehicles; seek fewer routes first, then shorter **unrounded** distance | `Solution` with schedules; wall only | [Rust](../../sdk/examples/timed.rs) · [Python](../../bindings/python/examples/timed.py) |
| `decide` | One online policy batch for a fixed, ordered fleet, multiple depot trips | `Decision` with admissions and replacement manifests; wall only | [Rust](../../sdk/examples/dispatch.rs) · [Python](../../bindings/python/examples/dispatch.py) |

```sh
for example in timed dispatch; do
  cargo run --release --locked --manifest-path sdk/Cargo.toml --example "$example"
  "$PY" -I "bindings/python/examples/$example.py"
done
```

These are heuristics, not optimality certificates. No traffic, roads, arbitrary matrices, heterogeneous fleets, breaks, pickups en route or hard real-time guarantees. Do not compare rounded and unrounded objectives as if equal.

### Inputs, clocks and verified output

- Depot `0` is supplied separately by coordinate, never in customer lists. Customer IDs are unique integers `1..=4294967295`. Input order maps them to dense native indices; results return the original IDs. Preserve order for replay. One capacity per vehicle/trip, `1..=5000`, and integer demand `1..=capacity`. Python uses plain lists and `(x, y)` tuples. Coordinates are Cartesian, finite within ±10000; capacity mode requires integers. No latitude/longitude conversion.
- Capacity: 1–256 customers. Timed: 1–100 stops and 1–100 vehicles, enough aggregate capacity. Dispatch: 0–128 known active jobs and 1–16 trucks. These are conservative **SDK** bounds, not claimed native maxima. They bound quadratic matrices/savings, cubic timed ejection candidates and dispatch beam copies. For example at 256 customers even 512 rounded edges of at most 28285 fit the core's `i32` cost; load products and softened insertion penalties also have headroom. See [validation](../../sdk/src/lib.rs) and [dispatch replay](../../sdk/src/dispatch.rs).
- All model times are finite minutes in `[0, 1000000]`. Timed and dispatch travel at one coordinate unit per minute. Start at depot opening for `Timed`; service starts at `max(arrival, ready)` and must be **at or before due**. Departure adds nonnegative service time. Return by depot close. Windows cannot be reversed. Checks allow absolute `1e-9` minute lateness. Static `routes` include depot endpoints, route load and distance; `fleet` counts used vehicles. `distance` is recomputed, coverage checked exactly once. For timed results `route.schedule` aligns with `route.ids` including both depot events. `slack` means local due minus service start (depot: close minus event time), clamped at zero for tolerance, **not** guaranteed delay available downstream. `None` means unsupported, not zero.
- Rust calls take a `u64` seed and explicit `Budget::WallMs(ms)` or `Budget::Moves(n)` for capacity; timed/dispatch take `budget_ms` directly. Python defaults to `seed=1`, `budget_ms=100`; capacity `moves=` replaces, never combines with, that wall limit. Move limits `0..=10000000` allow same-build fixed-work replay (zero still constructs); not a wall-time guarantee or a replay of timed search. Seed zero is accepted; the core normalizes its initial RNG state to at least one. A seed **does not** make wall-clock runs deterministic.
- Wall budgets are integer milliseconds `1..=10000`, dispatch minimum 9. Use more than 30 for timed: the native search reserves 30 ms, dispatch reserves 8 ms and capacity also reserves time. Cutoffs are sampled and work may finish early or run over. `elapsed` (Rust `Duration`) / `elapsed_ms` (Python float) measures SDK work including input validation, native conversion and replay, excluding Python marshalling. Time around the public call for end-to-end latency.

## Dispatch boundary

The caller advances real actions, builds a **post-cancellation** `Snapshot`, then calls `decide`. No historical actions are inferred. Each `Request` combines a `Stop` and `release <= now` and `release <= due`. Job IDs partition into `pending` (promised but not started), `new` (released exactly now), `canceled` (effective, including still-carried canceled goods), or in-service lock endpoints. Exclude completed/rejected jobs and unseen future offers. This narrow active set can differ from a research simulation's history and therefore its policy choices.

- `trucks` order is identity. `node` is the projected endpoint, not an interpolated GPS position. With `lock='none'`, `ready` is availability at depot (possibly completing turnaround) or arrival at a waiting onboard customer. With `travel` or `service`, `ready > now` is the committed action's finish. Travel to a customer requires that parcel aboard even if canceled; locked depot returns may carry only canceled goods. Service has already handed off the parcel; remove it from cargo and pending, retain its job until finish. Rust uses `Lock::{None,Travel,Service}`. The SDK checks consistency and a direct-travel lower bound, not the history or actual start of a locked drive.
- Intersect cancellation requests with still-pending work. Remove effective IDs from pending and all manifests, drop empty **later** trips and keep canceled physical inventory until unload. `onboard` includes that weight. Each truck must have `trips[0]`, exactly the remaining live cargo on that truck in proposed service order; no transfers. Later nonempty trips start and finish at depot. Use `[[]]` for idle. Manifest endpoints are **implicit**, unlike static route IDs. Commitments must already be feasible. Reload minutes follow return before another departure; a locked return gets reload added once, whereas an unlocked depot's `ready` already includes any turnaround.
- `accepted` and `rejected` partition the new batch. `plan[truck][trip]` replaces the forecast, not the action currently locked. `loads` are current physical loads; `fleet` includes idle trucks. `distance` is future unrounded travel from the projected anchors, not total day mileage. A feasible offer can be rejected. The API runs the policy, never the comparison control. Native deadline/consistency fallback returns the old filtered plan and rejects all new jobs without an observable reason. Do not label every rejection a timeout.

For a service or UI, version each snapshot in the caller, discard stale responses, and atomically persist the decision and its promises before dispatching. Execute committed actions, charge actual travel once, unload/reload and update the next snapshot yourself. The [two-event example](../../bindings/python/examples/dispatch.py) cancels a parcel during a locked drive and offers another delivery. The [offline replay](../../replay/README.md) describes recorded forecasts and execution, **not** a live request or a full-day SDK simulator.

## Errors and checks

| Rust `Error` | Python (`SolverError` base) | Meaning |
|---|---|---|
| `Invalid` | `InvalidInput` | Malformed, inconsistent or outside RC limits. Correct the input. |
| `Timeout` | `SearchTimeout` | No timed incumbent and the observed native search cutoff has elapsed. This is an elapsed-time classification, not a native reason code. |
| `NoIncumbent` | `NoIncumbent` | Timed construction returned no solution before that cutoff. Not proof of infeasibility. |
| `Verification` | `VerificationError` | Independent output checks failed. Do not dispatch. |
| `Internal` | `SolverError` | Native unwind intercepted. Stop and investigate; no protection from process abort/OOM. |

```sh
export CARGO_TARGET_DIR="$PWD/sdk/target" PYO3_PYTHON="$PY"
for manifest in sdk/Cargo.toml bindings/python/Cargo.toml; do
  cargo fmt --manifest-path "$manifest" --check
  cargo clippy --manifest-path "$manifest" --locked --all-targets -- -D warnings
done
cargo test --manifest-path sdk/Cargo.toml --release --locked
cargo test --manifest-path sdk/Cargo.toml --release --locked --doc
"$PY" -IB -m unittest discover -s bindings/python/tests -v
```

See [benchmark commands, actual timings and limitations](../../benchmarks/sdk/README.md). The optional pinned PyVRP comparison is separate from installation and covers static capacity only.

## Versioning and distribution

Rust `0.1.0-rc.1` corresponds to Python `0.1.0rc1`. Pin the checkout and lockfiles; pre-1.0 RCs may change incompatibly. Bump both together and rerun parity/verification before switching revisions. A stable v1 would require independent API and correctness review, a documented support matrix and major-version bumps for breaking changes. No compatibility promise for research formats.

Both crates set `publish = false`. Path-only dependencies require the full source layout, not a standalone registry release. A local wheel embeds the native code but **does not grant redistribution rights**. No repository license or root Cargo license declaration was found at `53889ab`. Obtain explicit rights and review dependency notices, packaging, platform tests and name availability before any distribution. No package names have been reserved. [Suggested root README text](root-readme-snippet.md) is separate.
