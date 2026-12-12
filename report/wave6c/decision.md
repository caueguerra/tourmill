# Wave 6C decision record

**Main sealed panel: promotion candidate, not a production rollout.** All service gates passed. The selected policy completed 5,061 dynamic deliveries versus 5,028 for road. Low-margin fulfillment decreased from 87.67% to 87.19% (12 fewer deliveries), inside the one-point limit. Completion fell on three of 24 days. The four-view minimum was +$14.87 per simulated day (stratified 95% interval +$1.97 to +$28.11). Most of the gain came from urgent work; the expensive-courier profile's robust estimate was negative. These are synthetic outcomes, not measured customer savings.

**Committed workload: keep road as the safe reference.** The separate stress comparison had zero declines or broken promises, but 185 effective mandatory cancellations versus 178 for road. The resulting seven fewer completions and −$3.16/day robust estimate do not support promotion for all-mandatory workloads. This diagnostic was never blended into selection.

## Provenance

- The native log records exactly 50 attempts (#351–400), including six failed checks. #352 locked the road identity and hybrid75. #391 was the last strict improvement; #398 simplified it without changing decisions. All development decisions and ledgers matched #391's counterbalanced confirmation and #398–400 after excluding elapsed times.
- The local tag `tourmill-wave6c-champion` and per-attempt Git history remain in the research checkout. Git IDs in the journal and metadata refer to that local history, not to the single published snapshot. Verify the published files using the frozen hashes and `python3 bench/service/final.py audit` from the project root. The audit replays recorded actions only, without issuing any new trials.
- [Generated report](README.md) · [Protocol](../../bench/service/README.md) · [Tradeoff plot](tradeoff.svg) · [Reference actions](road-dev.json) · [Per-day effects and losses](summary.json).
