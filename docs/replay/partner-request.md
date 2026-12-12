# Design partner request · one-depot parts delivery shadow pilot

**Question:** For the orders you had already promised, could an existing van plausibly have replaced a courier without missing another commitment, and at what additional cost? This is a private feasibility study, not a savings guarantee, driver evaluation or live dispatch instruction.

### Smallest useful sample

Start with one complete ordinary depot-day containing at least one courier booking and the competing van work, including cancellations, exceptions and returns. Do not select only successful deliveries. If it reconciles, agree on a consecutive operating week including a peak day before viewing results. Please identify an operations owner to check custody and a finance owner to confirm which costs are actually variable.

Use the [fictional layout](templates/) and [field definitions](README.md). Replace all order, driver and location references with short random codes **before** making the export. Keep the crosswalk with you. No names, addresses, phone numbers, VINs, plates, product details, GPS tracks, free text or invoice scans. A coded dataset can still be sensitive.

- One UTC shift and depot, van codes, common capacity, reload time, initial departure manifests and actual measured van distance and departure-to-return duty for each van, including idle vans.
- For every order: day and code, when known and released, promised start window, units and the service estimate then available. Time-ordered releases and cancellation requests. Actual release-time assignment, driver and manifest position. Do not substitute a final route.
- Directed travel milliseconds and corresponding route millimeters between every pair of codes and the depot, prepared on your side. No coordinates required. Identify known traffic, breaks, special handling or driver restrictions that would make this model unsuitable.
- Courier eligibility, booking limits, contemporaneous quotes with validity, ETA and cancellation terms; separate actual outcomes, service starts, cancellations, paid invoices and independent daily totals. Identify missing evidence explicitly. We will not treat missing bills as free service.
- Confirm cents per incremental km, nonsunk labor, overtime threshold and replacement rate, missed-service penalties and optional change cost. Agree on conservative and optimistic alternatives before scoring.

### Permission and handling

No transfer is requested until written authorization, a named custodian, access list, approved encrypted location and deletion date are agreed. Prefer running on your device. No email attachments, shared public links, cloud uploads or source-control commits. Keep inputs, decisions and reports together in a restricted encrypted folder outside the code checkout; disable sync and indexing. Review only with approved participants. Stop on unintended identifying fields and arrange removal or a corrected export.

Proposed default: delete on withdrawal or within 14 days of review, no later than 30 days from receipt unless explicitly renewed. The custodian removes inputs, intermediate decisions, reports, exports and temporary copies, empties trash, requests deletion or documented expiry of any approved backups and verifies the working folder is gone. Confirm deletion date and scope in writing without retaining order data. The tool does not automatically delete files. If these terms conflict with retention obligations, resolve them before receipt.

### Agreed go/no-go test

First require full order, invoice and van-day coverage, reconciled daily counts and charges, no unexplained custody or service discrepancies, and replay distance and duty within 10% per van-day. Review unfavorable days too. If the historical screen passes, log suggestions **before outcomes** alongside normal dispatch for a preselected week. Drivers continue using the existing process. The dispatcher checks actual availability, loading, quote validity and appointment feasibility at decision time and records vetoes.

Proceed to a separate review only if there are zero new missed promises, unserved orders or custody violations, the conservative incremental cost difference stays positive after vetoes, and operations and finance can reproduce it. Otherwise stop or revise the scope. No annual extrapolation or realized-savings claim from a shadow run.
