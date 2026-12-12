import csv
import math
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import tourmill as tm


class Contracts(unittest.TestCase):
    def test_shared_fixture(self):
        with (Path(__file__).resolve().parents[3] / 'sdk/tests/parity.csv').open() as f:
            for row in csv.DictReader(f):
                customer, x, y, demand, ready, due, service, rounded = (
                    int(row[k]) for k in ('id', 'x', 'y', 'demand', 'ready', 'due', 'service', 'rounded'))
                a = tm.solve(tm.Capacity((0, 0), 3, [tm.Customer(customer, (x, y), demand)]), moves=500)
                self.assertEqual(a.distance, rounded)
                self.assertIsNone(a.routes[0].schedule)
                self.assertEqual(a.routes[0].ids, [0, customer, 0])
                stop = tm.Stop(customer, (x, y), demand, ready, due, service)
                t = tm.solve_timed(tm.Timed((0, 0), 0, 20, 3, 1, [stop]), seed=7, budget_ms=75)
                self.assertAlmostEqual(t.distance, float(row['unrounded']))
                self.assertEqual(t.fleet, 1)
                route = t.routes[0]
                self.assertEqual(route.ids, a.routes[0].ids)
                self.assertEqual(route.load, demand)
                v = route.schedule[1]
                self.assertAlmostEqual(v.arrival, math.hypot(x, y))
                self.assertAlmostEqual(v.wait, ready - v.arrival)
                self.assertEqual((v.start, v.departure, v.slack), (due, due + service, 0))
                self.assertLessEqual(route.schedule[-1].arrival, 20)

    def test_errors(self):
        c = tm.Customer(1, (2, 2), 1)
        for customers in [[], [None], [c, c], [c] * 100_000,
                          [tm.Customer(True, (1, 1), 1)], [tm.Customer(1, (1,), 1)],
                          [tm.Customer(2**80, (0, 0), 1)], [tm.Customer(0, (1, 1), 1)],
                          [tm.Customer(1, (-2**100, 1), 1)], [tm.Customer(1, (2, 2), 3)]]:
            with self.assertRaises(tm.InvalidInput):
                tm.solve(tm.Capacity((0, 0), 2, customers))
        for options in [dict(moves=-1), dict(seed=2**64), dict(budget_ms=0),
                        dict(moves=0, budget_ms=100), dict(moves=10**30)]:
            with self.assertRaises(tm.InvalidInput):
                tm.solve(tm.Capacity((0, 0), 2, [c]), **options)
        p = tm.Timed((0, 0), 0, 9, 3, 1, [tm.Stop(1, (1, 1), 1, 5, 5, 3)])
        with self.assertRaises(tm.NoIncumbent):
            tm.solve_timed(p)
        with self.assertRaises(tm.SearchTimeout):
            tm.solve_timed(p, budget_ms=30)
        for x in [float('nan'), float('inf'), 1e300]:
            p.stops[0].xy = (x, 1)
            with self.assertRaises(tm.InvalidInput):
                tm.solve_timed(p)

    def test_dispatch(self):
        jobs = [tm.Request(tm.Stop(i, (x, 0), 1, release, due, 1), release)
                for i, x, release, due in [(41, 8, 5, 50), (93, 3, 8, 30), (11, 3, 8, 29)]]
        t = tm.Truck(41, 13, 'travel', [41], [[]])
        s = tm.Snapshot(8, (0, 0), 70, 6, 2, jobs, [t], [], [93, 11], [41])
        d = tm.decide(s, seed=8)
        self.assertEqual((d.accepted, d.rejected, d.loads), ([93], [11], [1]))
        self.assertEqual(d.plan, [[[], [93]]])
        self.assertEqual(d.distance, 14)
        self.assertEqual(t.trips, [[]])
        s.new.append(11)
        with self.assertRaises(tm.InvalidInput):
            tm.decide(s)
        s.new.pop()
        s.pending, s.canceled = [41], []
        s.trucks.append(tm.Truck(0, 8, 'none', [], [[], [41]]))
        with self.assertRaises(tm.InvalidInput):
            tm.decide(s)
        s.trucks.pop()
        t.trips = [[41]]
        for lock in ['service', 'unknown', 'none']:
            t.lock = lock
            with self.assertRaises(tm.InvalidInput):
                tm.decide(s)

    def test_concurrent_isolation(self):
        def run(i):
            p = tm.Timed((0, 0), 0, 100, 3, 1, [tm.Stop(i, (i, 0), 1, 0, 50, 1)])
            a = tm.solve_timed(p, seed=i, budget_ms=70)
            p.stops.clear()
            return a.routes[0].ids, a.distance

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(run, range(1, 13))),
                             [([0, i, 0], 2 * i) for i in range(1, 13)])


if __name__ == '__main__':
    unittest.main()
