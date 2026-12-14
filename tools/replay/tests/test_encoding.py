"""Synthetic replay wire checks; no native build or external data needed."""
import struct
import subprocess
import sys
import unittest
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import road
from inputs import DEPOT, MIN, Invalid
from simulation import State


def day(offset=0):
    jobs = {}
    for key, minute in [('Z', 1), ('A', 2), ('M', 2), ('future', 20)]:
        at = minute * MIN
        jobs[key] = dict(release=at, open=at, due=240*MIN, service=2*MIN, qty=1)
    # Distinct directed values, including distances above signed int32.
    arcs = {pair: (0x1020304+i+offset, 0xfffffffe-i-offset)
            for i, pair in enumerate(permutations([DEPOT, *jobs], 2))}
    return SimpleNamespace(jobs=jobs, arcs=arcs, fleet={'V': []}, sources={('fleet', 'V'): 'fixture'},
                           cfg=dict(shift_min=300, reload_min=5, capacity=18, courier_slots=0))


def matrix(arcs, ids):
    return b''.join((0 if a == b else arcs[a, b][unit]).to_bytes(4, 'little')
                    for unit in (0, 1) for a in ids for b in ids)


class Encoding(unittest.TestCase):
    def setUp(self):
        self.day = day()
        self.state = State(self.day)
        self.calls = []

        def lookup(a, b):
            self.calls.append((a, b))
            return self.day.arcs[a, b]

        self.state.arc = lookup

    def test_released_pairs_once_in_both_directions(self):
        s = self.state
        for minute, new in [(0, []), (1, ['Z']), (2, ['A', 'M']), (3, [])]:
            with self.subTest(minute=minute):
                s.now = minute*MIN
                s.known.update((i, self.day.jobs[i]) for i in new)
                raw, ids = road.encode(s, new, 7)
                self.assertEqual(ids, [DEPOT, *s.known])
                self.assertEqual(raw.split(b'\n', 1)[1], matrix(self.day.arcs, ids))
                # Cumulative calls: no diagonal, future ID, or repeated pair.
                self.assertCountEqual(self.calls, permutations(ids, 2))

    def test_repeat_rebuilds_header_not_rows(self):
        s = self.state
        s.now = MIN
        s.known['Z'] = self.day.jobs['Z']
        raw, ids = road.encode(s, ['Z'], 7)
        rows = matrix(self.day.arcs, [DEPOT, 'Z'])
        self.assertEqual(raw, b'7 1.0 300 5 18 1 2 0 0 0 0 300 0 0 0 0 1.0 1.0 240.0 2.0 1 '
                              b'1 1 0 0 1.0 0 0 0 0 1 0\n' + rows)
        ids.clear()
        self.calls.clear()
        s.now = 2*MIN
        s.canceled.add('Z')
        s.trucks[0].lock, s.trucks[0].ready = 'travel', 3*MIN
        raw, ids = road.encode(s, [], 9)
        self.assertEqual(ids, [DEPOT, 'Z'])
        self.assertEqual(raw, b'9 2.0 300 5 18 1 2 0 0 0 0 300 0 0 0 0 1.0 1.0 240.0 2.0 1 '
                              b'0 1 1 0 8.0 0 1 3.0 0 1 0\n' + rows)
        self.assertEqual(self.calls, [])

    def test_reorder_replace_shrink_and_regrow(self):
        s = self.state
        s.now = 2*MIN
        for keys in ('ZA', 'AZ', 'AM', 'A', 'AZM', ''):
            with self.subTest(keys=keys):
                s.known = {key: self.day.jobs[key] for key in keys}
                raw, ids = road.encode(s, [], 1)
                self.assertEqual(ids, [DEPOT, *keys])
                self.assertEqual(raw.split(b'\n', 1)[1], matrix(self.day.arcs, ids))

    def test_same_ids_separate_days_and_replaced_lookup(self):
        other = day(offset=100)
        s, t = self.state, State(other)
        for state, fixture in [(s, self.day), (t, other), (s, self.day)]:
            state.now = MIN
            state.known['Z'] = fixture.jobs['Z']
            raw, ids = road.encode(state, ['Z'], 1)
            self.assertEqual(raw.split(b'\n', 1)[1], matrix(fixture.arcs, ids))
        s.arc = t.arc
        self.assertEqual(road.encode(s, [], 1), road.encode(t, [], 1))

    def test_failed_extension_does_not_poison_retry(self):
        s = self.state
        s.now = MIN
        s.known['Z'] = self.day.jobs['Z']
        road.encode(s, ['Z'], 1)
        s.now = 2*MIN
        s.known['A'] = self.day.jobs['A']
        pair = ('A', 'Z')  # last row, after both old rows have been extended
        original = self.day.arcs.pop(pair)
        with self.assertRaises(KeyError):
            road.encode(s, ['A'], 2)
        self.day.arcs[pair] = (1, 2**32)
        with self.assertRaises(struct.error):
            road.encode(s, ['A'], 2)
        self.day.arcs[pair] = original
        self.calls.clear()
        raw, ids = road.encode(s, ['A'], 2)
        self.assertCountEqual(self.calls, permutations(ids, 2))
        self.assertEqual(raw.split(b'\n', 1)[1], matrix(self.day.arcs, ids))

    def test_warm_decisions_still_fail_closed(self):
        s = self.state
        s.now = MIN
        s.known['Z'] = self.day.jobs['Z']
        raw, _ = road.encode(s, ['Z'], 1)
        for error in (subprocess.TimeoutExpired('exe', 3), subprocess.CalledProcessError(1, 'exe')):
            with patch('road.subprocess.run', side_effect=error) as run:
                with self.assertRaisesRegex(Invalid, 'road decision failed; no substitute routes'):
                    road.decide('exe', 'policy', s, ['Z'], 1)
                run.assert_called_once_with(['exe', 'policy'], input=raw, capture_output=True, timeout=3, check=True)
        with patch('road.subprocess.run') as run:
            run.return_value.stdout = b'READY\n100000000\nA 1\nR\n0 1 0\nEND\n'
            with self.assertRaisesRegex(Invalid, 'native deadline exceeded'):
                road.decide('exe', 'insertion', s, ['Z'], 1)


if __name__ == '__main__':
    unittest.main()
