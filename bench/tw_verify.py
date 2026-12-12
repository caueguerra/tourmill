"""Independent Solomon 100 verifier. Time tolerance is absolute, in input units."""
import hashlib
import math
from pathlib import Path

EPS = 1e-9


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse(path):
    lines = path.read_text().splitlines()
    require(lines[0].strip().upper() == path.stem.upper(), 'name mismatch')
    rows = [list(map(int, line.split())) for line in lines if line.strip() and line.strip()[0].isdigit()]
    fleet, capacity = rows.pop(0)
    require(fleet > 0 and capacity > 0 and len(rows) == 101, 'not Solomon 100')
    for i, row in enumerate(rows):
        ident, _, _, qty, ready, due, service = row
        require(ident == i and 0 <= ready <= due and service >= 0, 'invalid window/ID')
        require(0 <= qty <= capacity and (i != 0 or qty == service == 0), 'load/depot')
    return fleet, capacity, [r[1:] for r in rows]


def load(row):
    p = Path('solomon') / (row['id'] + '.txt')
    require(sha(p) == row['sha256'], 'instance modified')
    return parse(p)


def schedule(nodes, route, capacity):
    require(len(route) >= 3 and route[0] == route[-1] == 0, 'empty route or depot endpoints')
    require(all(type(u) is int and 0 < u < len(nodes) for u in route[1:-1]), 'invalid customer ID')
    clock = nodes[0][3]
    events, demand = [], 0
    for a, b in zip(route, route[1:]):
        x, y, q, ready, due, service = nodes[b]
        travel = math.hypot(nodes[a][0] - x, nodes[a][1] - y)
        arrival = clock + travel
        start = max(ready, arrival)
        require(start <= due + EPS, f'late at {b}: {start} > {due}')
        demand += q
        require(demand <= capacity, 'over capacity')
        clock = start + service
        events.append(dict(stop=b, travel=travel, arrival=arrival, wait=start-arrival,
                           start=start, depart=clock, load=demand))
    return events


def verify(problem, routes):
    fleet, cap, nodes = problem
    require(0 < len(routes) <= fleet, 'empty solution or excess fleet')
    schedules = [schedule(nodes, r, cap) for r in routes]
    require(sorted(u for r in routes for u in r[1:-1]) == list(range(1, len(nodes))), 'coverage')
    return dict(vehicles=len(routes), routes=routes, schedules=schedules,
                distance=math.fsum(e['travel'] for s in schedules for e in s),
                waiting=math.fsum(e['wait'] for s in schedules for e in s))


def tests():
    # Depart at 2, arrive at 7, wait until 8, finish at 12 (after due),
    # meet second window exactly, and return at 18.
    nodes = [[0,0,0,2,18,0],[3,4,2,8,8,4],[3,4,2,0,12,1]]
    good = [[0,1,2,0]]
    result = verify((2,4,nodes), good)
    require(result['waiting'] == 1 and result['distance'] == 10, 'distance and wait')
    require(result['schedules'][0][0]['depart'] == 12, 'service finish')
    bad_depot = [[0,0,0,2,17,0], *nodes[1:]]
    for f,c,ns,r in [(2,4,bad_depot,good),(2,3,nodes,good),(1,4,nodes,[[0,1,0],[0,2,0]]),
                      (2,4,nodes,[[0,1,0],[0,1,0]]),(2,4,nodes,[[0,1,0]]),
                      (2,4,nodes,[[0,3,0]]),(2,4,nodes,[[1,2,0]]),(2,4,nodes,[[0,0]]),
                      (2,4,nodes,[[0,1,0,2,0]]),(2,4,nodes,[]),
                      (2,4,[*nodes,[3,4,0,0,14,2]],[[0,1,3,2,0]])]:
        try:
            verify((f,c,ns),r)
        except ValueError:
            continue
        raise AssertionError(r)
    require(verify((1,1,[[0,0,0,0,10,0],[1,1,1,0,5,0]]),[[0,1,0]])['distance'] == 2*math.sqrt(2), 'rounding')

if __name__ == '__main__':
    tests()
