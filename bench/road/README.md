# Rebuilding Wave 6A

Road data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Extracts by [Geofabrik](https://download.geofabrik.de/), dated 2026-12-11 and retrieved 2026-12-12 UTC. The derived directed databases and road geometry are subject to ODbL. Demand and day scenarios are synthetic, not actual orders. Exact download URLs, source and matrix SHA-256, cached geometry hashes, sampling center, sample radius, graph and rejection counts, and cross-checks are in [sources.json](data/sources.json). Large original PBFs and engine caches stay in ignored target/road. The checked-in matrices suffice for policy and audit; replay creation needs the Bremen geometry cache. Dated mirrors can expire; do not substitute newer data for the archived experiment.

## Offline graph

OSRM was not installed and Docker was unavailable. `build.py` uses pyosmium 4.0.2 and SciPy 1.15.3 directed Dijkstra (NumPy 2.2.6, CPython 3.12.6, Darwin arm64). No routing service. From the worktree root, in a fresh checkout before research only:

```sh
uv venv target/road/env --python 3.12.6
uv pip install --python target/road/env/bin/python osmium==4.0.2 scipy==1.15.3 numpy==2.2.6
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 target/road/env/bin/python bench/road/build.py
target/road/env/bin/python bench/road/engine_checks.py
# To reproduce the manifest in a disposable copy with wave6.json absent:
python3 bench/road/days.py
```

Compare hashes to wave6.json before use. From cached PBFs the four-area table and geometry build took 39.77 s wall, 4,039,032,832 bytes peak process RSS on the original host. Cache ~634 MiB plus ~92 MiB PBFs; compact tables ~2.2 MiB. These are preprocessing costs, not included in decisions.

The motor profile whitelists mapped road types and access, skips private/restricted roads, driveways, parking aisles and emergency access. Includes public destination roads. Class speeds km/h: motorway 85, trunk 65, primary 45, secondary 40, tertiary 35, unclassified 30, residential 25, living street 10, service 15. Links capped at 35. Numeric tagged speeds (including mph, directional overrides) lower those caps. Respect one-way, reverse-only, implicit motorway and roundabout direction. This is a static node graph, not navigation: no turn relations, intersection delays, conditional restrictions, traffic, or guarantees beyond the extract and 4 km clipping buffer. Skip zero-length segments. Use haversine millimeters and per-edge integer milliseconds. Optimize travel time only; trace the same predecessor chain to sum length and independently check travel. No reverse substitution. A separate heap implementation checks four pairs per graph. Select only largest strongly connected component vertices; reject snaps over 125 m (local equirectangular), duplicates or disconnected endpoints. The first accepted sample is depot. No unreachability imputation. Matrix units are ms/mm; ledger clock is minutes, score uses meters, reporting drive/wait in seconds. Waiting is customer dwell before service or redirection; depot idle and reload excluded.

## Isolation and controls

Root API and earlier code untouched. `cargo build --locked --release --manifest-path src/road/Cargo.toml --target-dir target/road/build` creates the executable in `target/road/build/release/road_dispatch`. The root manifest's auto-discovered namesake only prints build instructions. The isolated build script overlays cost access on the hash-pinned Wave 5 Rust source at compile time. The time table replaces Euclidean time for all directions including depot, clustering and admission heuristics. Path length uses units of 300 meters inside the old mixed heuristic (18 km/h nominal conversion); actual meters are independently scored. On a symmetric fixture with equal numerical times and distance units, decisions must match legacy policy for the same seeds except clock-sensitive fallback. Insertion opens or inserts only on future trips; no voluntary reassignment. All timed methods receive identical released-only numeric snapshots, never table indices or geography. A fresh process per batch, no precomputation by solver between batches.

DC and Bremen for development; Luxembourg City and Vaduz held out, 12 days each. Days vary capacity pressure, reserves, bursts, windows and cancellations with fixed generation seeds. Initial routes use a polar partition then nearest by directed time; derive windows around feasible schedules and verify all returns. Unit-speed travel in the old ledger is replaced with directed road travel. Locked legs, handoff at service start, depot-only loading, five-minute turnaround, canceled onboard freight, old successor filtering and end-of-day reconciliation are retained. The shared simulator owns clock and commitments. A lagging result invalidates an entire panel. The old CLI regression suite uses synthetic checks and the old development fixture, not evaluation days.
