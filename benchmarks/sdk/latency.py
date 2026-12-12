"""Development microbenchmark. Run with installed wheel and a prebuilt latency example."""
import json
import math
import platform
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns as clock

ROOT = Path(__file__).resolve().parents[2]
SEED, MOVES, N = 7301, 2000, 101
ROWS = [(100 + 7*i, ((37*i+13) % 83 - 41, (19*i*i+5) % 79 - 39), 1+i % 3)
        for i in range(1, 19)]
DEPOT, CAP = (0, 0), 10


def problem(tm):
    return tm.Capacity(DEPOT, CAP, [tm.Customer(*row) for row in ROWS])


def verify(routes, reported):
    """Independent of both Rust verification and PyVRP's feasibility flag."""
    jobs = {i: (xy, q) for i, xy, q in ROWS}
    total = 0
    for ids in routes:
        if len(ids) < 3 or ids[0] or ids[-1]:
            raise ValueError('bad depot endpoints or empty route')
        prev, load = DEPOT, 0
        for i in ids[1:-1]:
            xy, q = jobs.pop(i)  # unknown, repeated or embedded depot fails
            load += q
            total += math.floor(math.dist(prev, xy) + 0.5)
            prev = xy
        total += math.floor(math.dist(prev, DEPOT) + 0.5)
        if load > CAP:
            raise ValueError('overload')
    if jobs or total != reported:
        raise ValueError(f'coverage/cost: {jobs=} {total=} {reported=}')
    return total


def summarize(times):
    warm = sorted(times[1:])
    return dict(cold_us=times[0]/1000, warm_trials=len(warm),
                p50_us=warm[math.ceil(.50*len(warm))-1]/1000,
                p95_us=warm[math.ceil(.95*len(warm))-1]/1000)


def main():
    start = clock()
    import tourmill as tm
    import_ms = (clock()-start)/1e6
    p = problem(tm)
    binary = ROOT / 'sdk/target/release/examples/latency'
    data = {}
    for mode in ('core', 'sdk'):
        result = json.loads(subprocess.check_output([binary, mode]))
        data[mode] = summarize(result['ns'])
        data[mode]['cost'] = result['cost']
    times = []
    for _ in range(N+1):
        start = clock()
        s = tm.solve(p, seed=SEED, moves=MOVES)
        times.append(clock()-start)
        cost = verify([r.ids for r in s.routes], s.distance)
        if cost != data['core']['cost'] or cost != data['sdk']['cost']:
            raise ValueError('fixed-work cost mismatch')
        del s
    data['python'] = dict(**summarize(times), cost=cost)
    print(json.dumps(dict(python=platform.python_version(), platform=platform.platform(),
                          rustc=subprocess.check_output(['rustc', '-V'], text=True).strip(),
                          seed=SEED, moves=MOVES, import_ms=import_ms, layers=data), indent=2))


if __name__ == '__main__':
    main()
