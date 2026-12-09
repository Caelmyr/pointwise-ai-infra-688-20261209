from fractions import Fraction
import unittest

from aperture.curve import Calibration, fit
from aperture.exposures import ExposureRun, ProtocolError


def calibrate(rows, width=8):
    run = ExposureRun("control", 15, width)
    run.add(rows)
    return fit(run)


class TestModelReceipts(unittest.TestCase):
    def test_signed_and_interpolated_values_at_missing_stops(self):
        # TRAP-14
        result = calibrate([[2, -8, 1], [2, -2, 2], [6, 4, 1]])
        self.assertEqual(result.knots, ((2, Fraction(-4)), (6, Fraction(4))))
        self.assertEqual(result.values, (-4, -4, -4, -2, 0, 2, 4, 4, 4))
        self.assertEqual(result.loss, 24)

    def test_decreasing_observations_merge_to_equal_knots(self):
        result = calibrate([[0, 0, 1], [1, 4, 1], [2, 2, 1], [3, 2, 1], [4, 6, 1]])
        self.assertEqual(result.values[1:4], (Fraction(8, 3),) * 3)
        self.assertEqual(result.loss, Fraction(8, 3))
        self.assertEqual(result.samples, 5)
        self.assertEqual(result.weight, 5)

    def test_one_measured_code_extends_to_all_real_stops(self):
        result = calibrate([[2, 3, 1], [2, 4, 2]], 4)
        self.assertEqual(result.values, (Fraction(11, 3),) * 5)
        self.assertEqual(result.wire()["knots"], [[2, "11/3"]])
        self.assertEqual(result.wire()["loss"], "2/3")

    def test_frozen_curve_round_trips(self):
        sample = calibrate([[2, 0, 2], [4, 1, 1], [7, 7, 3]])
        self.assertEqual(Calibration.from_wire(sample.wire(), 8), sample)
        self.assertEqual(sample.values[3], Fraction(1, 2))

    def test_archive_rejects_unordered_physical_knots(self):
        sample = calibrate([[0, 1, 2], [1, 2, 1], [7, 7, 3]]).wire()
        sample["knots"].reverse()
        with self.assertRaises(ProtocolError):
            Calibration.from_wire(sample, 8)

    def test_repeats_are_counted_even_at_zero_weighted_deviation(self):
        result = calibrate([[0, -1, 3], [0, -1, 4], [2, -1, 1]])
        self.assertEqual(result.samples, 3)
        self.assertEqual(result.weight, 8)
        self.assertEqual(result.loss, 0)
        self.assertEqual(result.values, (-1,) * 9)

    def test_linear_interpolation_returns_reduced_fraction(self):
        result = calibrate([[0, 0, 1], [3, 1, 1]], 4)
        self.assertEqual(tuple(map(str, result.values)), ("0", "1/3", "2/3", "1", "1"))
