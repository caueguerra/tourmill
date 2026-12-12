"""Optional matched capacity-only check. No rankings, no offline episodes."""
import json
import math
from importlib.metadata import version
from time import perf_counter_ns as clock

import pyvrp
from pyvrp.stop import MaxRuntime
import tourmill as tm
from latency import ROWS, DEPOT, CAP, SEED, problem, verify

BUDGET_MS = 50


def remaining(start):
    # Both starts precede any problem-dependent work. Round down to whole ms.
    ms = (BUDGET_MS*1_000_000 - (clock()-start)) // 1_000_000
    if ms <= 0:
        raise TimeoutError('model construction exhausted budget')
    return ms


def tourmill(start, seed):
    p = problem(tm)
    ms = remaining(start)
    s = tm.solve(p, seed=seed, budget_ms=ms)
    return [r.ids for r in s.routes], s.distance, ms


def external(start, seed):
    m = pyvrp.Model()
    points = [DEPOT] + [xy for _, xy, _ in ROWS]
    locations = [m.add_location(*point) for point in points]
    m.add_depot(locations[0])
    for loc, (_, _, demand) in zip(locations[1:], ROWS):
        m.add_client(loc, delivery=demand, required=True)
    m.add_vehicle_type(num_available=len(ROWS), capacity=CAP, fixed_cost=0,
                       unit_distance_cost=1, unit_duration_cost=0)
    for i, a in enumerate(points):
        for j, b in enumerate(points):
            m.add_edge(locations[i], locations[j], distance=math.floor(math.dist(a, b)+.5))
    ms = remaining(start)
    stop = MaxRuntime(ms/1000)
    stop(math.inf)  # Start the PyVRP clock before model conversion/initialization.
    r = m.solve(stop=stop, seed=seed, display=False, collect_stats=False)
    if not r.is_feasible():
        raise ValueError('PyVRP returned no feasible solution')
    routes = []
    for route in r.best.routes():
        actions = list(route)
        if not (actions[0].is_depot() and actions[-1].is_depot()
                and all(a.is_client() for a in actions[1:-1])):
            raise ValueError('invalid activities')
        routes.append([0] + [ROWS[a.idx][0] for a in actions[1:-1]] + [0])
    return routes, r.cost(), ms


def main():
    if version('pyvrp') != '0.14.1':
        raise RuntimeError('use the pinned pyvrp==0.14.1')
    trials = []
    for idx in range(4):
        for fn in ((tourmill, external) if idx % 2 == 0 else (external, tourmill)):
            row = dict(method=fn.__name__, seed=SEED+idx)
            start = clock()
            try:
                routes, cost, ms = fn(start, row['seed'])
                row.update(stop_ms=ms, distance=verify(routes, cost), fleet=len(routes))
            except Exception as exc:
                row['rejected'] = repr(exc)
            elapsed = (clock()-start)/1e6
            row['elapsed_ms'] = elapsed
            if elapsed > BUDGET_MS:
                row.setdefault('rejected', 'over budget')
            trials.append(row)
    print(json.dumps(dict(pyvrp=version('pyvrp'), budget_ms=BUDGET_MS,
                          rejected=sum('rejected' in t for t in trials), trials=trials), indent=2))


if __name__ == '__main__':
    main()
