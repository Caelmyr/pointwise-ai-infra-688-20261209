from fractions import Fraction
import unittest

from aperture.exposures import Exposure, ExposureRun, Moment, ProtocolError, combine, fraction


class TestExposureRecords(unittest.TestCase):
    def test_valid_signed_reading_survives_integer_processing(self):
        row = Exposure.from_wire([2, -7, 3], 4)
        assert row.code == 2
        assert row.reading == -7
        assert row.weight == 3
        self.assertEqual(Moment().ingest(row), Moment(3, -21, 147))

    def test_quantity_syntax_is_exact(self):
        self.assertEqual(fraction("-14/8", "test"), Fraction(-7, 4))
        self.assertEqual(fraction(10, "test"), Fraction(10))
        for value in ("1.25", "3/0", True, 1.25, "1e2"):
            with self.subTest(value=value), self.assertRaises(ProtocolError):
                fraction(value, "test")

    def test_two_requests_fill_the_actual_portion(self):
        run = ExposureRun("training", 2, 8)
        run.add([[1, 6, 1]])
        self.assertEqual(run.describe()["pending_samples"], 1)
        run.add([[2, 7, 1], [3, 9, 5]])
        self.assertEqual(run.describe()["finished_portions"], 1)
        self.assertEqual(run.describe()["pending_samples"], 1)
        self.assertEqual([part.count for part in run.portions()], [2, 1])

    def test_bad_row_does_not_partially_ingest(self):
        # TRAP-09
        run = ExposureRun("training", 2, 8)
        run.add([[1, 6, 1]])
        with self.assertRaises(ProtocolError):
            run.add([[2, 7, 1], [9, 9, 5]])
        self.assertEqual(run.count, 1)
        self.assertEqual(tuple(combine(run.portions())), (1,))
        run.add([[2, 6, 2]])
        self.assertEqual(run.describe()["finished_portions"], 1)

    def test_weight_limit_rejection_preserves_received_samples(self):
        run = ExposureRun("training", 3, 8)
        run.add([[0, 5, 10000], [1, 6, 10000]])
        with self.assertRaises(ProtocolError):
            run.add([[1, 6, 5000]])
        self.assertEqual(run.total_weight, 20000)
        self.assertEqual(run.count, 2)
        run.add([[1, 6, 4576]])
        self.assertEqual(run.total_weight, 24576)

    def test_combine_preserves_zero_observation_weighted_square(self):
        run = ExposureRun("training", 1, 8)
        run.add([[2, -2, 2], [2, 2, 2], [2, 0, 3]])
        self.assertEqual(combine(run.portions()), {2: Moment(7, 0, 16)})

    def test_empty_round_is_error(self):
        run = ExposureRun("empty", 2, 8)
        with self.assertRaises(ProtocolError) as error:
            run.portions()
        self.assertEqual(error.exception.code, "empty")
