# Tourmill Playground

Interactive capacitated vehicle routing on synthetic, integer coordinates. The UI and local server live here; the solver is the repository’s unchanged release CLI.

## Launch

From the **Tourmill worktree root**, with Node 24.2+ (including npm), Rust stable via rustup, and a POSIX shell:

```sh
cd demo && npm ci && npm start
```

Open **http://127.0.0.1:4173/**. Use this exact address, not `localhost`: the server checks both host and origin. Stop with Ctrl+C. `npm start` rebuilds both the locked Rust binary (`demo/target`) and the production Vite app (`demo/dist`). No runtime downloads, accounts, remote tiles or external services. If port 4173 is occupied, close the previous preview first.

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

From `demo/`, `npm test` builds the release CLI and runs Node unit tests and a real loopback integration test with generated inputs. `npm run build` type-checks the app, server and tests, then builds the UI. `npm run format` formats the sources. To preview UI changes while the local server runs, rebuild and reload. No research artifacts or benchmark commands are needed.
