"""Regression tests for the PyVRP adapter, with no benchmark instances."""
import unittest

from tw_peer import SCALE, model, p


class ComparatorTest(unittest.TestCase):
    def setUp(self):
        self.rows = [[0, 0, 0, 2, 100, 0], [3, 4, 3, 8, 8, 4], [3, 4, 2, 0, 12, 2]]

    def test_scaled_capacity(self):
        data, _ = model(self.rows, 2, 4)
        overloaded = p.Solution(data, [[0, 1]])
        self.assertEqual(overloaded.excess_load(), [SCALE])
        self.assertFalse(overloaded.is_feasible())
        self.assertTrue(p.Solution(data, [[0], [1]]).is_feasible())

    def test_time_and_objective(self):
        data, fixed = model(self.rows, 2, 5)
        trip = p.Solution(data, [[0, 1]])
        self.assertTrue(trip.is_feasible())  # wait, start at due, finish after due
        self.assertFalse(p.Solution(data, [[1, 0]]).is_feasible())
        self.assertEqual(trip.distance(), 10 * SCALE)
        self.assertEqual(trip.fixed_vehicle_cost(), fixed)
        self.assertGreater(fixed, 2 * 98 * SCALE)
        self.assertEqual(p.Solution(data, [[0], [1]]).fixed_vehicle_cost(), 2 * fixed)

    def test_rounding_and_depot_close(self):
        data, _ = model([[0, 0, 0, 0, 2, 0], [1, 1, 1, 0, 2, 0]], 1, 1)
        trip = p.Solution(data, [[0]])
        self.assertEqual(trip.distance(), 2 * round(2 ** 0.5 * SCALE))
        self.assertFalse(trip.is_feasible())


if __name__ == '__main__':
    unittest.main()
