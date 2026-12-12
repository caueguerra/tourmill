# Tourmill Playground

Explore two editable routing problems, two dispatch recordings and a synthetic economic dispatch day. All runtime data, fonts and solvers are local. The native economic policy runs only on **Apply**, not when viewing the example or repricing a fixed ledger.

## Launch

From the **Tourmill worktree root**, with Node 24.2+ (including npm), Rust stable via rustup, and a POSIX shell:

```sh
cd demo && npm ci && npm start
```

Open **http://127.0.0.1:4173/**. Use this exact address, not `localhost`: the server checks both host and origin. Stop with Ctrl+C. `npm start` rebuilds both the locked Rust binary (`demo/target`) and the production Vite app (`demo/dist`). No runtime downloads, accounts, remote tiles or external services. If another worktree already uses port 4173, leave it running and use a separate port. For example, from the worktree root:

```sh
cd demo && npm ci && TOURMILL_DEMO_PORT=4174 npm start
```

## Economics · 30-second walkthrough

From the worktree root, with Node 24.2+, npm, Rust stable via rustup, a POSIX shell and Python 3.10+ (standard library only), launch this preview alongside the earlier demos:

```sh
cd demo && npm ci && TOURMILL_DEMO_PORT=4176 npm start
```

[Open Economics at minute 159](http://127.0.0.1:4176/#econ) (or [default port 4173](http://127.0.0.1:4173/#econ)). The development example is `econ-dev-04`, dense profile, seed `10831`. All amounts are **synthetic USD**. This is one hypothetical day, not a pricing trial.

1. At minute 159, select **#128** (mandatory, courier), **#129** (no quote) and **#130** (declined). Compare delivery windows, margins, deadlines and the three finite slots. **Before decision** hides the batch outcomes; **Reveal decision** shows the actual partition. Inspect a van for locked actions and depot commitments. Navigate batches with the previous arrow and **Next batch**. The recorded actions have no rationale attached.
2. Choose **Re-run dispatch → Half price → Apply**. The frozen candidate gets the changed quotes *before* deciding. In the tested run #130 switched to a courier. Select that change to revisit its batch. **Day summary** compares assignments, realized outcomes and invoices, including any changes in service. **Recording** is a scenario reference, not policy lift. Selecting Candidate, Road-first or Immediate cost under **Compare with** runs two complete, independent days under identical adjusted terms. The last policy is the `myopic` control. Wall time and occasionally decisions can vary under load; elapsed time covers the entire request and verification, while each batch reports its own native decision time.
3. **Reset → Reprice decisions → No overtime or disruption charges** changes the recorded contribution from $1,031.90 to $1,143.03 without changing a single assignment. Repricing uses only recorded execution. This example has zero disruptions, so a different disruption rate alone cannot change its bill. No future invoices or cancellations appear on a pending order. The day-end view explicitly shows realized outcomes separately.

Use Tab, Enter/Space on buttons, and arrow keys on sliders. **Share** stores only version, fixture ID, batch clock/reveal state, mode and bounded settings in the fragment. [Example half-price scenario](http://127.0.0.1:4176/#econ.v1.econ-dev-04.rerun.159.shown.candidate.recorded.50.65.3600.275). Reopening restores the assumptions, not a prior native result: press Apply to execute. Reset restores the original recording. Changing settings, switching modes, canceling or resetting invalidates any pending response.

### Economic accounting and execution

- The read-only example and Washington, DC directed table are bundled in the lazy Economics module. The schematic shows stop order, not street paths, scale or real-time vehicle positions. The day is not Bremen. Road inputs © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) via Geofabrik, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Demand, fees and costs are synthetic. No outside courier API or real customer data.
- `economics.ts` independently checks the ledger against the original events, manifests, action partitions and executed legs. Net = earned margins (including initial deliveries) minus vehicle cost, overtime, courier invoices, decline penalties and disruption charges. Each truck’s millimeters × cents/km ÷ 1,000,000 and overtime milliseconds × cents/hour ÷ 3,600,000 round **separately**, half up. Normal wages through minute 165 are sunk. A cancellation before courier pickup voids the invoice; at/after pickup the fee remains due. Internal service transfers freight at start, canceled onboard freight stays until unload. Only completions earn margin. Fulfillment includes cancellations in the denominator; low margin means at most $12.50. Fleet costs are not per-order marginal costs.
- `npm run economics` builds the isolated release `economic_dispatch` under `demo/target/economics`. `economic_bridge.py` reads only the fixed development example and DC table, uses the frozen `Account` oracle, and sends released-only numeric snapshots to a fresh process per batch. No research runners or finalizers are imported. The nine original events, capacities, windows and seed schedule are unchanged. Quotes scale from 10–300% with half-up cents; missing quotes stay missing. Vehicle, overtime and disruption rates are bounded at $5/km, $150/hour and $50/stop. The server uses the same loopback, origin, body and concurrency restrictions, an 8-second day watchdog, bounded output and cancellation of the bridge’s entire process group.
- If Python or the isolated economics binary is unavailable, the example and repricing still work. Fix prerequisites and restart `npm start`. For an explicit offline fallback after `npm run build`, use `TOURMILL_REPLAY_ONLY=1 TOURMILL_DEMO_PORT=4176 node server.ts` from `demo/`. No UI policy substitutes for a missing solver. `npm test` needs all native prerequisites and checks the real endpoint, same-price controls, changed fees, cancellations, invalid inputs and exact recorded parity.

## Bremen · 30-second walkthrough

If the earlier previews are still running, launch from the worktree root with:

```sh
cd demo && npm ci && TOURMILL_DEMO_PORT=4175 npm start
```

[Open Bremen at minute 119](http://127.0.0.1:4175/#dispatch.road-v1.bremen.dev-02.119.pending) (or [default port 4173](http://127.0.0.1:4173/#dispatch.road-v1.bremen.dev-02.119.pending)). **Dispatch replay** defaults to **Bremen · street routes**. The landing page without a fragment is still Capacity.

1. The day is paused. Truck **T2** is returning to the depot when 13 orders arrive. Its thick line is the drive already underway. Dashed lines are plans, not guarantees.
2. **Reveal decision**. Eleven orders were accepted, two were rejected. Order **#93** moved from T1 to T2. Toggle **Previous plan** and **Revised plan**: the next deliveries change, but the truck positions and committed drives do not. Requested cancellations are only effective when marked canceled. The recording supplies no reasons for rejection.
3. **Follow T2** and press **Play**. It finishes its drive, reloads for five minutes, then heads out for #93, #102 and #111. Pause, choose **Fleet view** and scrub back to 119. **Share** preserves the recording, clock and comparison state. **Synthetic · straight lines** opens the earlier Cartesian example.

### Source, timing and limits

- Recorded simulation `dev-02`, seed 3217. The build lazily bundles the single [development recording](../report/wave6/development-replay.json). No solver or map service runs for replay. Real street geometry © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), via [Geofabrik](https://download.geofabrik.de/), extract dated 2026-12-11. See the [road model](../bench/road/README.md). The map uses a north-up local equirectangular projection centered near the depot. There is no tiled basemap. The scale is local and approximate.
- Orders are synthetic. Speeds are modeled and static. This is not navigation or live traffic: no turn-restriction relations, intersection delays or live dispatch. Simulated minutes, recorded decision milliseconds, travel meters and per-edge milliseconds are distinct. Playback finds the active directed edge by cumulative duration. Partial distance uses the traversed edges; complete legs use recorded meters. Waiting excludes depot turnaround. Day totals are reconciled to the fixture.
- Only executed actions supply motion. Old plans use previously revealed directed paths; if a path is unavailable the affected forecast is truncated, not reversed, drawn straight or guessed. Truck details still show the recorded stop sequence. Pending and previous views already reflect effective cancellations. Canceled freight remains onboard until unload. The recorded latency does not advance the simulated clock.
- At the end of Bremen only, expand **Hypothetical operating cost**. The arithmetic is distance in km × non-labor vehicle rate plus active trucks × full simulated day in hours × driver wage. Defaults are editable illustrations, not observed prices, route savings or a comparison. Full-day pay includes waiting and idle time; no separate labor time is added.

## Synthetic dispatch · 30-second walkthrough

[Open dev-03 at minute 105](http://127.0.0.1:4173/#dispatch.dev-03.105.pending) (or [port 4174](http://127.0.0.1:4174/#dispatch.dev-03.105.pending)). Select **Synthetic · straight lines** in Dispatch replay to open this paused decision. This is a recording, not a live API.

1. Thirteen orders just arrived. Choose **T0** in the fleet timeline: it's already returning to the depot. The thick segment is locked. Check the queued reload, including **#40**. The previous plan already excludes canceled order #10.
2. **Reveal decision**. Eleven offers were accepted and two rejected. Select **#40** and toggle **Previous plan / Revised plan**. T4 takes #40 after its depot return; T0 now heads to the depot after #37. The trucks stay at the same physical positions throughout the comparison. Only changed routes are emphasized. The fixture contains verdicts, not rejection reasons.
3. Press **Play**, then **Next event**. Or choose **Start of day** and play at 20 simulated minutes per second. Select any past feed entry to revisit it. On phones use the Decision, Day so far and Event feed tabs. **Share** captures the recording, exact clock and reveal/comparison state, not playback speed, selection or zoom.

Use Tab and Enter on buttons, Space to play/pause away from controls, arrows or Home/End on the clock, Escape to pause and clear selection. Drag to pan; zoom with +/− or the wheel. **Fleet** folds the timeline. Reduced motion advances in discrete steps. The clock is elapsed `hh:mm:ss`; time labels are simulated minutes. Decision latency is recorded wall time in milliseconds, not truck waiting time. Scrubbing and continuous playback show decisions through that time; previous/next event steps pause before the verdict.

### How to read the recording

- Muted solid traces and checks are executed history and completed stops. Solid emphasized legs and outlined timeline blocks are committed actions; dashed paths are the current forecast, not the eventual drive. Diamonds mark new work, crosses rejected or canceled work, and dotted rings disrupted stops. Inspect a truck for service or travel locks, onboard units and later depot manifests. IDs T0–T5 are recorded truck indices, never inferred.
- `recording.ts` validates the single build-time import of `../replay/dispatch-v1.json` and its local schema. `replay.ts` derives each snapshot from the absolute cursor. Initial and previous sequences are expanded from the recorded trip order, without optimization; revised forecasts use the recorded schedule. Past motion and completion come from `executed` only. Coordinates are Cartesian, including negatives and fractions, with one distance unit per simulated minute. The six-minute depot turnaround is distinct from instantaneous unload/load. Freight in service is handed off at service start; delivery counts at finish. Canceled freight stays aboard until unload.
- Totals distinguish initial work from incoming orders. A cancellation request is not necessarily effective. The day-end summary is checked against `stats` and `completed_ids`. This is only the development recording `dev-03`, seed 1009. No speculative requests, live injection, street geometry, traffic or driver integration. A real deployment would need authenticated, ordered events and snapshots, actual vehicle telemetry, a dispatch decision endpoint that respects locks and manifests, and revision acknowledgements/recovery. No such services run here.

## Time windows · 30-second walkthrough

1. Switch from **Capacity** to **Time windows**. **Morning rounds** opens on Stop 2. Click a delivery on the map, in a vehicle’s ordered list or on a schedule segment to link the three views. Select Stop 2 again.
2. Scrub the clock to minute 76, then 92. On the original schedule the vehicle waits, then services the same location. Pale bars are travel, hatched bars waiting, and solid bars service. Play, pause, change speed (simulated minutes per second), or restart with the clock controls. Keyboard users can tab to the scrubber and use arrows or Home/End. Reduced motion uses discrete steps.
3. Move the green band from **86–124** to **230–268** minutes, or enter those values under **Allowed start** and press **Apply**. Dragging previews the old visit order locally, including downstream deadlines and depot closing. The diamond is the last verified service start. Release to solve. Drag either handle to change just one bound. Focus the band or a handle and press Left/Right for one minute, Shift+Left/Right for ten.
4. Compare **Previous plan** with **Updated plan**. In a local run Stop 2 moved from V01 to V05, starting at 234.3 minutes. Vehicle IDs are matched by stop overlap, not driver identities. Undo/redo restores the exact accepted schedules without another solve. Revert discards a pending or failed edit. Share preserves the input (`#tw2`), not comparisons, clock position or solver output. Reopening runs a fresh solve. Old `#v1` links still open Capacity mode. Each mode retains its own edits while switching; changing a timed preset or resetting starts a fresh schedule history.

### Schedule model and limitations

These are synthetic static schedules, not live dispatch. **Morning rounds**, **Midday express** and **Harbor shifts** derive appointments from known feasible tours; none use benchmark inputs. One Euclidean travel unit equals one simulated minute. The playback clock counts from depot opening. The axis and appointment fields use scenario minutes (all presets open at minute zero). Slack is latest allowed start minus actual start, not guaranteed downstream flexibility. The due time constrains **start**, not finish. Every trip returns to the depot. The shared clock moves markers along each leg, holds during waits and service, and retires markers on return. On phones the schedule rows scroll and the schedule and inspector fold independently.

The time-window editor changes delivery windows only; locations, demands, service durations, depot hours, fleet limit, truck capacity and seed come from the preset or validated fragment. Inputs allow 1–100 deliveries, coordinates 0–200, 1–25 trucks of capacity 1–250, integer times within 0–1,440, service 0–90, seed 0–999,999,999 and total demand within fleet capacity. The depot has no load or service. `POST /solve/windows` uses the same loopback restrictions as Capacity, with fixed arguments `vrptw SEED`. Rust has a fixed one-second budget. There is no initial plan, claimed distance, optimization history or budget experiment. A 204 means the CLI explicitly reported no feasible incumbent within its budget, **not** proof of infeasibility. Bad inputs, timeouts and process failures are separate errors. A failed first solve can be reset; later failures retain the last plan as previous only.

`schedule.ts` independently verifies coverage, loads, fleet size, unrounded `Math.hypot` travel, waiting, service starts and depot returns (absolute tolerance 1e-9). Distances exclude waiting and service; only the presentation rounds. Solve time comes from the native header. HTTP time covers the browser round trip including the solve, not the edit debounce. A changed scenario is compared with its prior accepted schedule, not scored as a search improvement. Wall-clock outcomes can vary.

## Capacity mode

- Hold **Space** with the map or page focused, or hold **Before** with mouse, touch or keyboard. Release to return to **After**. Both plans come from one CLI invocation.
- Drag a customer or the depot. Only release submits an edit. Click a node to edit coordinates or demand, or remove a delivery. Alternatively expand a vehicle and activate an ordered stop or the depot. Demand must be 1 through capacity; the depot always has zero demand.
- The circled **+** tool adds a delivery (demand 1) at a click or tap. With the map focused, Enter adds at center in this mode. Drag empty space to pan; the hand tool pans even over stops. Use wheel or +/− to zoom, arrows to pan, Home to fit, Escape to dismiss. Use the toolbar or Ctrl/Cmd+Z and Shift+Ctrl/Cmd+Z for undo and redo.
- Select a vehicle or route to fit it and see visit order. **Replay** moves markers along the displayed paths at illustrative speed. It is route playback, not optimization history. Reduced motion uses discrete steps.
- Change settings with Enter or blur. The four presets and seed regenerate coordinates and demands; changing delivery count retains existing points where possible. The solver chooses fleet size. Vehicle colors are matched by customer overlap and may repeat for large fleets; IDs and selection distinguish them.
- **Share** copies a versioned fragment with all points, demands and settings, not the output or view. Open it on a machine running this demo. Editing clears the old fragment. Reset restores the default 100-stop input and clears history. Cancel rolls back pending edits to the last accepted solve.
- **Time vs. distance** runs five independent solves of the current input with the same seed. Select a measured row to load that captured result without another solve. Changes cancel the experiment. Nothing is saved to the benchmark archive.

## Capacity measurements

`src/lib.rs` uses `std::time::Instant` even for a move budget. The ordinary `wasm32-unknown-unknown` browser target lacks this clock. Rather than change or copy the solver, `server.ts` starts a separate native process using `execFile`, fixed executable, validated seed and `--ms` budget, and sanitized numeric stdin. It serves only the built app on IPv4 loopback. Requests are same-origin JSON, capped at 24 KiB, two concurrent solves, 3.5 seconds per child and 64 KiB of output. Disconnecting cancels the child.

`solver.ts` implements the typed adapter and checks both plans: depot legs, unique and complete delivery coverage, loads, and a sum of **individually rounded Euclidean edges**, including departure and return. It rejects mismatches with the final Rust cost. Units are synthetic, not road distances. The initial solution is Rust’s construction plan, not a random shuffle. Savings are relative to initial cost, not a guarantee of optimality.

**Solve time** is the CLI’s measured nanoseconds around `observed`, converted to ms. Budget is a target, not elapsed time: Rust reserves headroom. **End to end** measures scheduling through receipt and validation, including any short settings debounce, process startup and HTTP, not painting. Wall-clock runs can differ despite identical inputs. No intermediate search scores are inferred.

## Checks

From `demo/`, `npm test` builds the release CLI and runs Node unit tests, replay validation against dev-02 and dev-03 and real loopback integration tests with generated inputs. `npm run build` type-checks the app, server and tests, then builds the UI. `npm run format` formats the sources. To preview UI changes while the local server runs, rebuild and reload. No research artifacts or benchmark commands are needed.
