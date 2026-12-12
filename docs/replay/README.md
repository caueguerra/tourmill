# Tourmill Replay · private fleet and dispatch review

**Synthetic demonstration — not customer savings.** No live dispatch, accounts, server, database, telemetry, external routing or paid dependencies. Run locally from the checkout root with CPython 3.10+ and a recent installed stable Rust toolchain.

## V2 · Would a staffed reserve van pay?

```sh
sh tools/replay/pilot fleet example
```

Open the printed `report.html` offline. This creates 14 new fictional rush shifts (normal, peak, cancellations and costly couriers). **Committed book** is the default. Compare today's dispatch with the same fleet under alternatives, then compare N+1 against N under the **same** policy. Scheduled and pay-on-use staffing are separate prospective contracts. The nominal quote is not a universal threshold. Expand the switch table, daily losses and invoice trace before trusting a total.

[Full v2 schema, economics and acceptance checks](fleet.md) · [Partner checklist and deletion procedure](partner-request.md). Use `sh tools/replay/pilot fleet example --optional` only to demonstrate a separate book that explicitly records optional offers, including prior declines. `fleet validate`, `fleet replay` and `fleet report` require **replay-v2** inputs; they never convert v1 ETA, cancellation or labor fields into binding handoff terms. Use the generated `input/` as a synthetic template. Never put real inputs or reports in this checkout.

## V1 · Run a week of committed orders

The original commands below retain their replay-v1 contract and need no Wave 6B executable. They screen recoverable courier jobs at existing fleet size under ETA and paid-duty assumptions. V1 alone cannot identify a binding pickup or price a staffed reserve, or infer demand that was declined.

From the checkout root, with CPython 3.10+ (`venv`) and a recent installed stable Rust toolchain on PATH (tested 3.12.6 and 1.100.1, macOS arm64):

```sh
sh tools/replay/pilot example
```

Open the printed `report.html` locally. Expand any date to compare orders, invoices, van activity and day costs. Beside it are `report.json` (evidence, metrics, executed logs, day ledgers and totals), `orders.csv` (one row per day/order), and `decisions.json` (saved policy and insertion outputs). The sibling `input/` contains the fictional week. Nothing needs to be served. The launcher creates `tools/replay/.venv` without pip. Only Python's standard library is used. Builds use `cargo build --offline --locked --release --manifest-path src/road/Cargo.toml --target-dir tools/replay/.local/build` on the pinned dependency-free sources. Do not use the root binary or the Euclidean SDK.

For explicit paths and a repeatable audit, choose a fresh folder:

```sh
P=tools/replay/pilot
W=tools/replay/.local/my-week
sh "$P" --help
sh "$P" example "$W"
sh "$P" validate "$W/input"
sh "$P" replay "$W/input" "$W/new-run"
sh "$P" report "$W/input" "$W/results/decisions.json" "$W/check"
diff -qr "$W/results" "$W/check"
```

`validate` needs no Rust. It returns 0 for a reconciled import, 1 for evidence gaps, 2 for malformed/unsupported inputs. `replay` and `report` return 0 for a generated report, **including a withheld headline**: integrations must check `summary.headline` and `summary.reason`. Structural errors stop with 2, normally with file, CSV line (header is 1) and field, not sensitive values. No output directory is overwritten. `report` replays the saved manifests, not forecasts from `report.json`, verifies them again, recalculates the incumbent and costs and requires matching source inputs except for `config.json.rates`. Edit those rates to reprice in another new directory. Inputs and source fingerprints detect drift, not malicious tampering; store trusted originals and decisions together. Use the same replay code revision for byte-identical regeneration. No live binary is needed for `report`.

The default `example` path and build target are Git-ignored. For authorized, already anonymized records use an access-controlled encrypted folder **outside the checkout** for both input and output. Never copy a customer file to `templates`, research folders or Git. Outputs contain linkable IDs, times and economics: treat them like raw data. No addresses, contact details, names, GPS traces, plates, SKUs or free text. No one has been contacted. See the [one-page partner request and deletion procedure](partner-request.md).

## V1 input contract

[Copy the complete one-day synthetic bundle](templates/) as a layout reference. One UTF-8 config and ten CSVs, with the exact headers/order below; comma separated, no thousands separators, leading/trailing spaces or added columns. Use a single common depot and one shift per UTC date. Integer offsets are **from shift start**, not midnight; `_min` in minutes, `_ms` in milliseconds, `_mm` in millimeters. 60,000 ms/min, 3,600,000 ms/hour, 1,000,000 mm/km. UTC avoids local daylight-saving ambiguity. Money/rates are integer **USD cents** (no tax or exchange conversions). No blank numeric values except the explicit nullable fields below. The clock is a hard service-**start** window; an arrival before opening waits. Distances are independent of duration.

- [config.json](templates/config.json): constants `version=replay-v1`, `timezone=UTC`, `currency=USD`, `time_unit=ms`, `distance_unit=mm`. `synthetic` is a required boolean: keep true for all generated data. `start_utc_min` is UTC minutes after midnight (0–1439); `shift_min` is the depot return horizon (1–1440, no midnight crossing). `regular_min` is the paid duty allowance before overtime, per van/day, between 0 and shift length. `reload_min` 0–240. `capacity` 1–10,000 homogeneous units per van. `courier_slots` 0–1000 guaranteed bookings **per day**, one per order. `seed` 1–4294967295. `rates.low`, `.base`, `.high` each contain `per_km`, `per_hour`, `overtime_hour` (full replacement rate), `unserved`, `late`, `change`, each 0–100,000,000 cents. Scenarios vary cost rates only; they are not uncertainty intervals.
- Keys: `day` = `YYYY-MM-DD` in UTC, `id` = stable pseudonymous order ID within day, `van` = stable pseudonymous vehicle/driver slot within day. IDs match `[A-Za-z0-9][A-Za-z0-9_-]{0,39}`; `DEPOT` reserved. Never reuse a key on the same day. Sort vans and simultaneous orders lexically. Max 31 days, 64 orders/day, 12 vans/day, 16 MB per input file. No mixed depots or partial orders. Each order has its own matrix node.

| File | Fields and commitments |
|---|---|
| [orders.csv](templates/orders.csv) | `day,id,known_min,release_min,open_min,due_min,qty,service_min`. Known ≤ release ≤ due, open ≤ due. All within shift. Positive quantity ≤ capacity. Positive service **estimate known at release**, not actual dwell. Release is the decision time; no early dispatch even if known sooner. |
| [fleet.csv](templates/fleet.csv) | `day,van,initial_manifest`. Each van starts at the depot. Blank = idle, otherwise pipe-separated release-zero IDs in committed departure order, e.g. `A\|X`. Exactly one starting trip per active van; no unstarted future assignments here. Every release-zero job appears once. |
| [events.csv](templates/events.csv) | `day,at_min,event,id`. Exactly one `release` at each noninitial order's release. Optional single `cancel` strictly after release, including for initial work. Strict order: date, positive offset, cancellations before releases, then lexical ID. One decision per distinct date/time. |
| [arcs.csv](templates/arcs.csv) | `day,origin,dest,time_ms,distance_mm`. Every ordered pair of distinct IDs including `DEPOT`, diagonal implicit zero. Both integers 1–4294967294. Static shortest-time paths with that path's distance, not a separately optimized length. Directed time must satisfy triangle inequality (native removal assumption). No unreachable, copied reverse, interpolated or straight-line substitutes. |
| [assignments.csv](templates/assignments.csv) | `day,id,at_min,action,van,sequence`. One actual decision for each positive release at that time. `internal`: assigned van and contiguous 1-based position in **one new trip per van per batch**, appended after existing trips. `external` or `unserved`: both van and sequence empty. No retroactive reconstruction from final routes. |
| [quotes.csv](templates/quotes.csv) | `day,id,known_min,expires_min,eligible,eta_min,fee,cancel_fee`. At most one quote/order. Known no earlier than order knowledge. Eligible 0/1. Inclusive validity at release. Positive ETA minutes from booking to service. Only visible quotes are joined. Omit unavailable quotes; never backfill from invoice. |
| [outcomes.csv](templates/outcomes.csv) | `day,id,status,service_start_ms,van`. One actual `completed`, `canceled` or `unserved` per order. Recorded start offset required for a completion; blank otherwise. Record the assigned van for internal work (also if canceled), blank otherwise. Start after due counts as a miss, not an on-time delivery. |
| [invoices.csv](templates/invoices.csv) | `day,id,fee,cancel_fee`. One final statement per courier booking, including canceled bookings. Record explicit zeros only when documented. Missing row = unknown. Delivery fee and cancellation fee are separate from quote fields. |
| [activity.csv](templates/activity.csv) | `day,van,distance_mm,duty_ms`. Observed per-van executed travel and paid trip duty, including explicit zero rows for idle vans. Use the same duty definition below. |
| [controls.csv](templates/controls.csv) | `day,completed,canceled,unserved,external_spend,changes`. Independent daily totals from operations/accounts: mutually exclusive final counts, invoiced spend including cancellations, and recorded old-work driver/successor changes under the rule below. |

Use header-only CSVs for empty tables. Missing quote/assignment/outcome/invoice/activity/control files are treated as missing records (null hash), never placeholders for free coverage. A missing required order, fleet, matrix or event file stops the run. Fields, not customer values, are used for error messages. Inputs must be de-identified upstream; format checks cannot recognize names that resemble IDs.

## What v1 compares

1. **Observed.** Join the initial departures and release-time assignments with recorded outcomes, invoices, van activity and independent daily controls. This is the historical evidence, not a position feed. Internal costs use observed km and duty times at the same rates, not an accounting profit statement. Missing invoices give unknown spend, not zero. Coverage and exceptions are shown even when the observed operating total is suppressed.
2. **Incumbent replay.** Start from the same manifest and simulate the recorded commitments on the common clock. No final sequence lookahead. A recorded `unserved` remains unserved; an external booking has to pass the same fallback rules as every other policy. Unsupported/infeasible release commitments suppress that day's incumbent comparison. Inspect per-day model-minus-observed residuals and van pairs. A mismatch in counts, invoices/quotes, driver, outcomes, appointments, missing evidence, or a van's absolute distance or duty residual **over 10% of its recorded value** blocks the headline (zero must match exactly). This is a conservative screening rule, not a statistical guarantee. Validate against local operations before trusting even small residuals.
3. **Insertion and Tourmill.** Each starts independently and uses only its own executed history. [Adapter](../../tools/replay/road.py) checks the combined SHA-256 of Wave 6A sources at `2e293e2`, launches the isolated `road_dispatch insertion` or `road_dispatch policy` once per batch. Insertion tries cheapest feasible extra directed distance on future depot trips in order; the frozen policy can replan unloaded jobs and reorder live deliveries. Neither optimizes this cost model. No Wave 6B API or experiment driver. One seed: `seed + 104729 × batch_index` starting at zero each day. The 100 ms native wall budget can affect fresh runs; reject malformed/over-budget replies, never substitute another solver. Native internal fallback to an unchanged reject-all plan can be indistinguishable from a policy rejection. Replay saved decisions for deterministic audits. No multiple seed inference.
4. **Information barrier.** Numeric snapshot header: seed, now, close, reload, capacity, fleet, node count. Depot first, then only revealed orders in stable reveal order, each `[0,0,release,open,due,service,qty]` (unused coordinates). Length-prefixed new and effectively canceled internal ID lists. Per van: projected node, availability, physical load, lock code (0 none / 1 travel / 2 service), lock end, length-prefixed inventory, trip count and length-prefixed trips. Header times in minutes. Newline then two row-major directed squares, little-endian `u32` ms then mm. No raw identifiers, future size, later cancellations, actual dwell, assignments, invoices or quotes enter the native engine. Parse `READY`, nanoseconds, `A`/`R`, indexed manifests, `END`. Only then can a rejected order seek outside service.
5. **Custody and fallback.** Actions starting at or before a batch are committed first. A started leg ends at its original destination. Service hands off cargo at start and locks the van until finish. Cancel only unstarted work; canceled onboard freight still consumes capacity until depot unload. Trip 0 holds exactly the remaining live inventory of that van. Later trips load only at depot after turnaround. Every published plan is replayed against windows, return, custody, capacity and order coverage; final executed logs are audited again. The common outside option requires contemporaneous eligibility, an unused daily slot and `max(open, release + ETA) ≤ due`. Allocate by ID within a batch. No eligible option means explicit unserved work. A cancellation before modeled carrier service replaces the booking price with the cancellation charge; no slot refund. After service starts, no refund. Unserved decisions stay unserved. Carrier ETA fulfillment is **assumed**, not a prediction or a recorded success.

## V1 cost and service checks

Per van, sum departure-to-return duty (travel, customer waits and service). Exclude depot idle/reload; no extra drive-time wage. Split at `regular_min` per van/day; sum regular and OT durations separately. Apply the full respective rates; set regular rate to zero for sunk shift wages and use only incremental OT cost. This is **not** a paid-through-end-of-shift model. Use only variable vehicle cost per km. Round each day's distance, regular labor and overtime lines half up once to cents. Add each courier/cancel charge once, one penalty per unserved job or late start, and optional disruption cost. A change counts each previously pending order whose driver or next surviving old order differs between pre/post plans, ignoring new orders, trip boundaries and canceled work. Repeated changes can count again. Shared costs are day-level, not allocated to jobs.

Operating difference = simulated incumbent minus Tourmill. External spend avoided is one component, **not** a second credit. The waterfall must equal that difference. Recovery requires an incumbent courier completion becoming an internal completion. Cost per recovery is incremental internal (vehicle, labor, change) spending divided by recoveries if any. Break-even external reduction = incremental internal cost plus incremental service penalties. Positive means lower total cost; report higher-cost days too. Any lost completion, newly unserved order or worsened appointment suppresses a clean headline even if the modeled spend drops. Diagnostics remain visible to investigate. No annualization or claim of causal savings.

CSV `start`, `*_ms` and JSON action times are milliseconds from shift start; `null`/blank means unavailable or not applicable. `fee`, `cancel_fee`, `penalty` are job-level cents at base rates; per-mode `van` is the final assigned slot, initial decisions and subsequent changes are in `report.json`. `decisions.json` stores non-incumbent plans, admissions and dispositions; input hashes there normalize config excluding rates. `report.json.hashes` covers exact input bytes. The HTML has no scripts or remote resources, escapes fields, and the CSV neutralizes formula-leading text.

## Tests and hand checks

```sh
# After the example command; cargo must be on PATH for the binary integration test.
export PATH="/opt/homebrew/opt/rustup/bin:$PATH"
tools/replay/.venv/bin/python -EBs -m unittest discover -s tools/replay/tests -v
```

The [synthetic goldens](../../tools/replay/tests/test_pilot.py) include a locked outbound drive of 5 min, 2 min service, **7** min return and 5 min reload. Earliest next handoff is minute 24, not 22. A cancellation during the first drive leaves all four units aboard until minute 12. On Monday incumbent costs 600 + 560 + 3550 = 4710 cents vs Tourmill 900 + 600 + 360 + 1350 = 3210. Tuesday's 350-cent avoided booking instead adds 500 cents mileage and 400 cents labor, a 550-cent loss. The full week deliberately has a 0.5 km recorded/model residual. Tests include missing quotes/invoices, limited carriers, dual ledger checks, forged manifests, future-event isolation, export safety and exact regeneration.

**Unsupported in v1:** partial/optional orders, separate driver appointments or hard van affinity after release, preloaded rolling starts, retrospective manifest reshuffles, heterogeneous shifts, pickups, split shipments, traffic, live availability, breaks, multiple depots, route-dependent service times, changing quote menus, fixed-fleet expansion and carrier failure probabilities. Do not flatten these into a v1 bundle. Static tables and estimated service times need prospective validation; never dispatch from this report.
