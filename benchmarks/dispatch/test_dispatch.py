"""Integration checks for the actual binaries; no saved research inputs."""
import unittest

if __package__:
    from . import benchmark as bench
else:
    import benchmark as bench


class DispatchParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binaries = bench.build()

    def test_worker_resets_across_snapshots_and_fleets(self):
        frames = []
        for i, cohort in enumerate(['standard', 'large', 'trickle']):
            obj, roads, seed = bench.fixture(i, cohort)
            ac = bench.Account(obj, roads)
            ac.reveal(obj['events'][0])
            data = bench.payload(ac, seed, [])
            self.assertEqual(data, bench.Encoder(roads).encode(ac, seed, []))
            frames.append((data, len(ac.state.trucks)))
        with bench.Worker(self.binaries['fast']) as worker:
            for data, fleet in [*frames, frames[0]]:
                original = bench.run_once(self.binaries['stock'], 'candidate', data)
                new = worker.request(data)
                self.assertEqual(bench.decode(original, fleet, False)[2:], bench.decode(new, fleet, False)[2:])

    def test_full_day_including_history_and_cancellations(self):
        case = bench.fixture(31, 'standard')
        original, _ = bench.execute(case, 'stock', self.binaries)
        for variant in ['fast', 'worker']:
            trial, _ = bench.execute(case, variant, self.binaries)
            bench.verify(original, trial)

    def test_late_or_malformed_response_is_not_a_sample(self):
        valid = b'1000 300\nI\nE\nD\n0 1 0\nEND\n'
        for bad in (valid.replace(b'1000', b'100000000'), valid.replace(b'300', b'1200'),
                    valid.replace(b'0 1 0', b'0 1 0 99'), valid.replace(b'E', b'X', 1), valid[:-4]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                bench.decode(bad, 1, True)


if __name__ == '__main__':
    unittest.main()
