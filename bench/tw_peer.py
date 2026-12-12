"""Pinned, fleet-first PyVRP approximation for the Wave 4 supplement."""
from importlib.metadata import version
import sys
from time import perf_counter_ns as now

import numpy as np
import pyvrp as p

SCALE = 1_000_000


def model(rows, fleet, capacity):
    xy = np.array([r[:2] for r in rows], dtype=np.int64)
    dx = xy[:, 0, None] - xy[:, 0]
    dy = xy[:, 1, None] - xy[:, 1]
    dist = np.rint(np.sqrt(dx * dx + dy * dy) * SCALE).astype(np.int64)
    locations = [p.Location(x, y) for x, y, *_ in rows]
    # PyVRP penalises each unit of excess load. Keep those units comparable
    # to scaled distance and time, without changing any feasible load ratio.
    clients = [
        p.Client(i, delivery=[q * SCALE], tw_early=a * SCALE,
                 tw_late=b * SCALE, service_duration=t * SCALE)
        for i, (_, _, q, a, b, t) in enumerate(rows) if i
    ]
    start, end = (t * SCALE for t in rows[0][3:5])
    depot = p.Depot(0, tw_early=start, tw_late=end)
    # Total travel cannot exceed the sum of all available vehicle horizons.
    fixed = fleet * (end - start) + 1
    truck = p.VehicleType(num_available=fleet, capacity=[capacity * SCALE],
                          tw_early=start, tw_late=end, fixed_cost=fixed)
    data = p.ProblemData(locations, clients, [depot], [truck], [dist], [dist])
    return data, fixed


def main():
    if version('pyvrp') != '0.14.1':
        raise ValueError('expected PyVRP 0.14.1')
    seed = int(sys.argv[1])
    fleet, cap, n = map(int, sys.stdin.readline().split())
    rows = [list(map(int, sys.stdin.readline().split())) for _ in range(n)]
    print('READY', flush=True)
    start = now()
    data, fixed = model(rows, fleet, cap)
    res = p.solve(data, lambda *_: now() - start >= 950_000_000,
                  seed=seed, collect_stats=False)
    routes = [[a.idx + 1 for a in r if a.is_client()] for r in res.best.routes()]
    ns = now() - start
    if not res.best.is_feasible():
        raise ValueError(f'infeasible: excess load {res.best.excess_load()}, '
                         f'time warp {res.best.time_warp()}, missing {res.best.num_missing_clients()}')
    if res.cost() != fixed * len(routes) + res.best.distance():
        raise ValueError('fleet-first objective mismatch')
    print(ns, 0, 0, int(res.best.distance()))
    for r in routes:
        print(0, *r, 0)
    print('END')


if __name__ == '__main__':
    main()
