# Wave 6A closeout

[Results and paired intervals](README.md) · [Frozen manifest](../../wave6.json) · [Method, attribution and build](../../bench/road/README.md) · [Development replay](development-replay.json)

**More deliveries, at a cost.** At identical fleet size and hard deadlines, the new policy completed 58 more dynamic deliveries than the road-adapted Wave 5 policy. Across 6,666 offers per policy, it accepted 57 more and had one fewer post-admission cancellation. It won 42 of 72 paired trials by the rejection-first score. Per simulated day, the mean gain was 0.806 completed jobs (95% paired bootstrap interval 0.181 to 1.500), with 5.16 km more driving and 2.44 more disrupted stops. The churn interval includes zero. The gain did not come from deploying additional trucks.

The development areas were Washington, DC and Bremen. On unseen Vaduz days the champion gained 42 completions, averaging +1.167 per day [0.083, 2.306], and drove farther. In Luxembourg City it gained 16, averaging +0.444 [−0.111, 1.111], with significantly more disrupted stops. Reduced customer waiting transferred to both areas; better stability did not. The pooled result describes these 24 synthetic days, not a claim about all cities or actual customer behavior. Bootstrap units are days, not individual seeds or cities.

The first passing control was #252. Competing continuations, charging directed return delay, relocating unladen work and cross-driver regret helped development. The final changes included equivalent caching and additional tests; #297 was the last accepted revision. Replicates #298–300 reproduced 1,854 development completions versus 1,830 for adapted Wave 5. One failed Clippy check counted toward the 50 attempts. No prior holdout was used. Research stopped at #300.

All 216 issued keys matched unique records in order. Offline replay of all 2,160 decisions reproduced the summary and report byte for byte. No failures or deadline misses. From the repository root use `python3 bench/road/final.py audit` only. The holdout is spent. The preselected Bremen replay (`dev-02`, seed 3217) stores WGS84 longitude/latitude in degrees, edge durations in milliseconds, simulated time in minutes, and distances in meters. Its 159 paths were checked for endpoint and accumulated time consistency. It is not a live API.

Road data and geometry © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), via Geofabrik, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). No turn-restriction relations, live traffic, or real orders are modeled.
