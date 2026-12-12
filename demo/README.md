# Tourmill Playground

Interactive capacitated vehicle routing on synthetic, integer coordinates. The UI and local server live here; the solver is the repository’s unchanged release CLI.

## Launch

From the **Tourmill worktree root**, with Node 24.2+ (including npm), Rust stable via rustup, and a POSIX shell:

```sh
cd demo && npm ci && npm start
```

Open **http://127.0.0.1:4173/**. Use this exact address, not `localhost`: the server checks both host and origin. Stop with Ctrl+C. `npm start` rebuilds both the locked Rust binary (`demo/target`) and the production Vite app (`demo/dist`). No runtime downloads, accounts, remote tiles or external services. If port 4173 is occupied, close the previous preview first.

## Explore

- Hold **Space** with the map or page focused, or hold **Before** with mouse, touch or keyboard. Release to return to **After**. Both plans come from one CLI invocation.
- Drag a customer or the depot. Only release submits an edit. Click a node to edit coordinates or demand, or remove a delivery. Alternatively expand a vehicle and activate an ordered stop or the depot. Demand must be 1 through capacity; the depot always has zero demand.
- The circled **+** tool adds a delivery (demand 1) at a click or tap. With the map focused, Enter adds at center in this mode. Drag empty space to pan; the hand tool pans even over stops. Use wheel or +/− to zoom, arrows to pan, Home to fit, Escape to dismiss. Use the toolbar or Ctrl/Cmd+Z and Shift+Ctrl/Cmd+Z for undo and redo.
- Select a vehicle or route to fit it and see visit order. **Replay** moves markers along the displayed paths at illustrative speed. It is route playback, not optimization history. Reduced motion uses discrete steps.
- Change settings with Enter or blur. The four presets and seed regenerate coordinates and demands; changing delivery count retains existing points where possible. The solver chooses fleet size. Vehicle colors are matched by customer overlap and may repeat for large fleets; IDs and selection distinguish them.
- **Share** copies a versioned fragment with all points, demands and settings, not the output or view. Open it on a machine running this demo. Editing clears the old fragment. Reset restores the default 100-stop input and clears history. Cancel rolls back pending edits to the last accepted solve.
- **Time vs. distance** runs five independent solves of the current input with the same seed. Select a measured row to load that captured result without another solve. Changes cancel the experiment. Nothing is saved to the benchmark archive.

## What is measured

`src/lib.rs` uses `std::time::Instant` even for a move budget. The ordinary `wasm32-unknown-unknown` browser target lacks this clock. Rather than change or copy the solver, `server.ts` starts a separate native process using `execFile`, fixed executable, validated seed and `--ms` budget, and sanitized numeric stdin. It serves only the built app on IPv4 loopback. Requests are same-origin JSON, capped at 24 KiB, two concurrent solves, 3.5 seconds per child and 64 KiB of output. Disconnecting cancels the child.

`solver.ts` implements the typed adapter and checks both plans: depot legs, unique and complete delivery coverage, loads, and a sum of **individually rounded Euclidean edges**, including departure and return. It rejects mismatches with the final Rust cost. Units are synthetic, not road distances. The initial solution is Rust’s construction plan, not a random shuffle. Savings are relative to initial cost, not a guarantee of optimality.

**Solve time** is the CLI’s measured nanoseconds around `observed`, converted to ms. Budget is a target, not elapsed time: Rust reserves headroom. **End to end** measures scheduling through receipt and validation, including any short settings debounce, process startup and HTTP, not painting. Wall-clock runs can differ despite identical inputs. No intermediate search scores are inferred.

## Checks

From `demo/`, `npm test` builds the release CLI and runs Node unit tests and a real loopback integration test with generated inputs. `npm run build` type-checks the app, server and tests, then builds the UI. `npm run format` formats the sources. To preview UI changes while the local server runs, rebuild and reload. No research artifacts or benchmark commands are needed.
