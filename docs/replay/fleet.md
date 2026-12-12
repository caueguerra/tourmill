# Staffed reserve decision memo · replay-v2

**Synthetic demonstration — not customer savings.** The decision is about one staffed vehicle **per shift**. In this pilot one shift is a scheduled depot-day; the demonstration uses short 90-minute parts runs, not full-day market prices. No annualization. For one local command see the [quickstart](README.md).

## Reproduce and examine

Run from the checkout root with Python 3.10+ with `venv` and an installed recent stable Rust/Cargo. Tested CPython 3.12.6 and Rust 1.100.1 on macOS arm64. No pip or network required. Choose fresh private paths for every output:

```sh
P=tools/replay/pilot
W=tools/replay/.local/my-fleet
sh "$P" fleet example "$W"
sh "$P" fleet validate "$W/input"
sh "$P" fleet replay "$W/input" "$W/second-run"
sh "$P" fleet report "$W/input" "$W/results/decisions.json" "$W/regenerated"
diff -qr "$W/results" "$W/regenerated"
sh "$P" fleet example --optional
```

`example` generates new fictional records. No customer history or research data is bundled. Use the generated `input/` as an exact, working template; never copy private data to Git. `validate` runs historical and physical checks, not hypothetical policy rollouts. Exit 0 = success, 1 = evidence exceptions during validation, 2 = invalid input, unsupported schema or execution failure. An emitted memo can be **withheld** even with exit 0. Integrations must check `summary.headline`, `reason`, service flags and each scenario's `blocked_days`. Unsupported or deteriorated arms are diagnostic, not scored wins.

`report` needs no binary. It rebuilds all arms from saved decisions, independently replays plans and recomputes bills. Exact input hashes, simulator/module hashes, frozen engine source pins, seed rule and scenario keys must match. Unlike v1, rate changes can affect decisions: edit a **copy** of the config and use `fleet replay` for a new run. Do not edit evidence to simulate prices. Fingerprints detect drift, not forgery. Keep trusted input and output directories together. Native calls have wall cutoffs and can vary; exact reproducibility is from the saved decisions.

### Files to review

- `report.html`: single offline memo, no scripts or remote assets. Includes evidence coverage, risk conditions, price switches, service beside cost, invoice verification, waterfall and adverse or unused days.
- `days.csv` and `orders.csv`: long format for the nominal arms, keyed by UTC day, run and (for orders) ID. `N` = roster in `fleet.csv`; `_plus` adds the reserve and `_minus` removes a qualifying idle vehicle. `active` means the reserve actually traveled. Count invoices once, **not** across repeated comparison rows. All monetary columns are cents; time offsets use `_min` or `_ms`, distances `mm`. A blank is unavailable or not applicable. A recorded zero is not a missing invoice.
- `report.json`: observed data, initial loads, actual assignments, joined quote/invoice, per-arm logs, per-van bills, service and cash, day sensitivities, switches and aggregate gates. `decisions.json`: nominal and reoptimized variants with seeds, remaining slots, accepted internal, outside and refused IDs, driver-ordered manifests and diagnostic labels. The simulation logs use shift-relative ms. Matrix endpoints and action times are verifiable against the input. `fixed_*` reuses the corresponding nominal actions. A declined **optional offer** is distinct from an unserved **obligation**.

## Minimum input and compatibility

Start with the [v1 CSV conventions](README.md#v1-input-contract), not a v1 conversion. One depot, integer USD cents, UTC date, minutes or milliseconds from shift start, one shared capacity and hard return horizon, directed time and matching path length in ms/mm. Keep v1 `orders`, `fleet`, `events`, `arcs`, `assignments`, `outcomes`, `invoices` and `controls` layouts except for the explicit extensions below. No mixing books or changing units. Maximum 11 starting vans (reserve ID `zz_RESERVE` is reserved), 64 jobs/day, 31 days. Every morning load is committed and leaves before later decisions. Preserve full days, including failures. Never infer a quote from a bill.

| File | V2 contract |
|---|---|
| `config.json` | `version: replay-v2`; `book: committed` by default. Keep `synthetic`, `timezone: UTC`, `currency: USD`, `time_unit: ms`, `distance_unit: mm`, `start_utc_min`, `shift_min`, `capacity`, `reload_min`, `courier_slots`, `seed` under v1 bounds. Require `slots_rule: daily`, `invoice_rule: pickup`, `wage_rule: sunk_until`. `cutoff_min` and `sunk_until_min` are offsets within shift, **not** total duty. `rates` = `per_km`, `overtime_hour`, `change`, `unserved`, `late`. `reserve` = `vehicle`, `driver`, `overhead` per charged shift. Integer cents 0–100,000,000; driver and van strictly positive. These are hypothetical staffing assumptions, not recorded costs. No other fields. |
| `quotes.csv` | `day,id,known_min,expires_min,eligible,pickup_min,start_min,capacity,fee`. One binding quote or explicit unavailability per positive release. `eligible=0` requires last four fields blank. A missing or stale row is an evidence gap, **not** proof of unavailability. Known no earlier than order knowledge; known ≤ release ≤ expiry for visibility. Pickup no earlier than release/quote knowledge; start no earlier than pickup. Positive capacity ≤10000, fee 1–1,000,000,000 cents. Cutoff, capacity, road, window and completion feasibility are checked separately. |
| `activity.csv` | `day,van,distance_mm,duty_ms,last_return_ms`. Actual distance, v1 measured trip duty for reconciliation, and last depot return from shift start for wages. Idle = explicit zeros. Duty ≤ last return ≤ shift close. |
| `invoices.csv` | Same header. Completed booking: full billed `fee`, zero `cancel_fee`. Canceled before pickup: explicit zeros. Canceled from pickup until service: zero `fee`, full quote in `cancel_fee`. No duplicate charge. Record what actually happened even if it blocks reconciliation. |
| Optional only: `offers.csv` | Require `book: optional` and `day,id,tier,known_min,margin,decline_penalty` for **every** positive release, even previously declined offers. At least one `optional` tier. Known between order knowledge and release inclusive. `optional`: explicit margin net of product cost but **before** dispatch expenses, and penalty if declined (0–1,000,000,000 cents). `committed`: both amounts blank, not an estimate of zero margin. No optional file permitted in committed mode. |
| Optional only: assignments, outcomes and controls | Include previously declined offers as orders with events and complete matrix rows. `declined` action and outcome with blank driver/sequence/service time only for optional offers. Extend controls with `optional_offered,declined` after `changes` from a separate full offer log. No inferred demand. Check the export against that log: matching self-reported counts cannot prove completeness. |

An unsupported term, missing mandatory schema field, missing margin or missing offer classification fails closed. Incomplete records, conflicting control counts, invoices, appointments, driver mismatches, missing quote history and >10% per-van distance/duty/last-return residuals block the headline. Missing actual bills are unknown; the observed total is suppressed. Recorded actions and bills are reconciled **before** pricing alternatives. No invoices, later assignments, cancellations or optional offers leak to the solver. Actual occupancy never replaces a simulated position after divergence.

## What the adapter does and does not support

The [adapter](../../tools/replay/economic.py) builds the actual pinned `src/economics/Cargo.toml` with `cargo build --offline --locked --release`, isolated under `tools/replay/.local/economics-build`. It checks the economics sources from `9b982df` and the shared road sources. V1 uses only its original road build; previous v1 release decision fingerprints are explicitly recognized. Neither path calls the Euclidean SDK, research runners or a future engine.

| Mismatch | Explicit behavior |
|---|---|
| V1 ETA and flat cancellation charge vs fixed depot handoff | No automatic conversion. V2 needs the binding pickup and service times. At booking, require valid quote, enough capacity, pickup by cutoff and service no earlier than pickup plus directed travel or opening, start by due, finish by shift close. Cancellation strictly before pickup voids the charge; at pickup full fee is owed. Service start wins ties with cancellation. |
| Research slots per batch vs daily contract | Pass the remaining daily balance as the maximum for **this** decision. Each booking consumes one immediately; never reset or refund at cancellation. Zero slots disables eligibility. Native engine does not forecast a future batch budget. Per-batch replenishment contracts are unsupported. |
| Guaranteed mandatory recourse in 6B | Native code may assert even on a temporary plan with all mandatory orders removed. Before each call require a feasible outside option for **every** new committed job and enough remaining slots for all of them. Otherwise no 6B call: run a labeled Wave 6A insertion diagnostic with mandatory jobs first, check remaining feasible courier slots and record explicit unserved work. The affected comparison is withheld, not ranked or dropped. No fake quote, penalty or implicit decline. |
| V1 trip-duty pay vs sunk shift | V2 bills incremental labor per van from `sunk_until_min` to its last executed return, floored at zero. This includes intervening idle and turnaround, **not** another charge for driving. Staffed reserve base pay covers only the sunk interval. Timed duty is a check, not an additional bill. |

Every mode has its own state. The common physical verifier checks loads, releases, depot trips, service-start deadlines, returns, committed travel/service locks and canceled cargo through unload. New decisions must partition the batch exactly once; only optional offers may be declined. A second pass verifies executed arcs, actual final handoffs, booking balances, cancellation billing and cost conservation. Cancellation-only batches advance and filter commitments without a new offer decision. The incumbent appends its recorded release manifests and books its recorded carriers under the same physical and quote rules. No historical corrections to hypothetical routes.

The numeric header extends the v1 directed snapshot with cents/km, overtime cents/hour, sunk boundary, change charge, cutoff and remaining slots. Per new ID: margin, penalty, mandatory and eligibility flags, fee, expiry, pickup, start, capacity. Non-applicable fields are disabled placeholders; committed margins are constant across legal choices and omitted from cash. Only the revealed directed ms/mm squares follow the newline. Verify `READY`, elapsed below 100 ms, `I/E/D`, truck-indexed trips and `END`. One seed per batch. A native internal deadline fallback cannot be distinguished from a normal valid answer. Invalid or late replies abort rather than become cost wins.

- **Road** uses the frozen Wave 6A road choice with 6B outside fallback. **Myopic** compares immediate marginal van expense against a feasible carrier, mandatory first, ties favor internal. **Candidate** is frozen Wave 6B; it also prices flexibility and changes. These heuristic plan values are not executed bills or optimality guarantees.
- **N+1** adds one empty identically capable staffed van from the same depot at opening. **N−1** is a conservative capacity diagnostic: preselect the lexically last empty morning van only if at least one other remains. Recorded work, missing activity or any distance disqualifies removal. No avoided fixed wage/lease credit is assumed. A period total requires eligible removal on every day.

## Decision arithmetic

Vehicle and incremental labor round independently per driver/day, half up to cents. Add outside invoices once, service and decline penalties, and disruption per surviving old-work driver/successor change. Optional earned margin is credited once per completed optional offer. Committed book compares cost only. In the mixed book, show committed fee changes separately from optional earned margin less optional external fees and decline charges; do not allocate shared routes arbitrarily. Low-margin service counts optional margins ≤1250 cents and uses **all** those offers including cancellations as denominator. Every daily comparison requires no new lost completion (including individual IDs), no fewer committed, optional or low-margin completions, no late or unserved modeled work, and supported terms. Both fleet arms must also pass against incumbent replay. A cheaper policy doing less is not evidence of savings.

For the same 6B policy let `B = variable cost(N) − variable cost(N+1) + optional earned(N+1) − optional earned(N)`. Sum over all days, including negative and idle days. Break-even is the highest whole-cent staffed charge `floor(sum(B) / charged_days)`; negative means even a zero fixed fee would not work. Use all scheduled shifts or only reserve travel days; no active-day threshold when unused. Net = `sum(B) − charged_days × (vehicle + driver + overhead)`. The staffing charge is evaluated after routing, not fed into 6B. On-use is conditional pricing for the same dispatch, **not** an oracle choosing good days in advance. No free availability or avoided-spend credit.

The bounded quote grid is 80/90/100/110/120% (each fee half up). For each point reprice nominal decisions **and** rerun both candidate fleets using altered quotes. Repeat with zero disruption and zero incremental overtime rates at nominal prices. These are prospective, not observed terms. Historical invoices are immutable. A sign flip or blocked sensitivity yields “sensitive”; only adjacent tested brackets are shown, never an interpolated or monotone threshold. No annualization, forecast, confidence interval or commercial validation.

## Checks

```sh
export PATH="/opt/homebrew/opt/rustup/bin:$PATH" # if using Homebrew rustup
tools/replay/.venv/bin/python -EBs -m unittest discover -s tools/replay/tests -v
```

[Hand checks](../../tools/replay/tests/test_fleet.py): on day one a morning lock prevents the current van collecting B. The $34 carrier can be replaced by a 6 km reserve trip at $0.50/km. Break-even $31; after $25 staffing, $6 better. With a $10 quote the same trip loses $18. A $1 quote leaves the reserve idle; scheduled cost remains $25. The tests also cover quote switches, service vetoes, pickup ties, zero remaining slots, missing evidence, future-data isolation, saved decisions and both CLI versions. No spent research scenarios are used.
