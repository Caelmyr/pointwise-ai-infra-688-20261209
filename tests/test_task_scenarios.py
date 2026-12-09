"""Regression tests for the multi-portion calibration and ticket selection.

These cover the acceptance scenarios from the offline aperture task:
pooled exact fitting independent of acquisition segmentation, availability
filtering in ``select_position``, the Pareto ticket rule, and the shipped
``sample_data`` replays plus the archive reopen flow.
"""

import json
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from support import ROOT, call

from aperture.curve import fit
from aperture.curve.model import dense_values
from aperture.exposures import ExposureRun
from aperture.shutter import Ticket, select_position

SAMPLE = ROOT / "sample_data"


def sample_commands(name):
    return [json.loads(line) for line in (SAMPLE / name).read_text().splitlines() if line.strip()]


def responses_by_op(receipts, op):
    return [row for row in receipts if row.get("op") == op]


def scale_from_fit(fit_receipt, last):
    knots = tuple((code, Fraction(value)) for code, value in fit_receipt["knots"])
    return dense_values(knots, last)


def pareto_optimal(code, legal, values, current, target):
    travel = {c: abs(c - current) for c in legal}
    error = {c: abs(values[c] - target) for c in legal}
    chosen_t, chosen_e = travel[code], error[code]
    for other in legal:
        if other == code:
            continue
        if travel[other] <= chosen_t and error[other] <= chosen_e and (
            travel[other] < chosen_t or error[other] < chosen_e
        ):
            return False
    return True


ROWS = [[0, 0, 1], [1, 4, 1], [2, 2, 1], [3, 2, 1], [4, 6, 1]]
EXPECTED_KNOTS = [[0, "0"], [1, "8/3"], [2, "8/3"], [3, "8/3"], [4, "6"]]


class TestPooledFitInvariance(unittest.TestCase):
    def test_split_portions_fit_like_one_batch(self):
        split = ExposureRun("exposure", 2, 4)
        split.add(ROWS)
        whole = ExposureRun("exposure", 16, 4)
        whole.add(ROWS)
        split_wire = fit(split).wire()
        whole_wire = fit(whole).wire()
        self.assertEqual(split_wire["knots"], EXPECTED_KNOTS)
        self.assertEqual(whole_wire["knots"], EXPECTED_KNOTS)
        self.assertEqual(split_wire["loss"], "8/3")
        self.assertEqual(whole_wire["loss"], "8/3")
        self.assertEqual(split_wire["samples"], 5)
        self.assertEqual(split_wire["weight"], 5)
        self.assertEqual(split_wire, whole_wire)

    def test_arbitrary_chunking_and_order_agree(self):
        ordered = ExposureRun("exposure", 3, 20)
        ordered.add(ROWS[:2])
        ordered.add(ROWS[2:4])
        ordered.add(ROWS[4:])
        shuffled_rows = [ROWS[4], ROWS[0], ROWS[3], ROWS[1], ROWS[2]]
        shuffled = ExposureRun("exposure", 1, 20)
        for row in shuffled_rows:
            shuffled.add([row])
        self.assertEqual(fit(ordered).wire()["knots"], EXPECTED_KNOTS)
        self.assertEqual(fit(shuffled).wire()["loss"], "8/3")


class TestSelectPositionRules(unittest.TestCase):
    VALUES = (Fraction(0), Fraction(8, 3), Fraction(8, 3), Fraction(8, 3), Fraction(6))

    def test_reserved_winner_does_not_block_other_enabled_choice(self):
        # split.jsonl: code 1 (the travel-zero match) is reserved; codes 2/3
        # carry the same 8/3 reading and must still be selectable.
        ticket = Ticket("plateau", Fraction(8, 3), Fraction(8, 3), Fraction(8, 3), 3)
        self.assertEqual(select_position(self.VALUES, [0, 2, 3, 4], 1, ticket), 2)

    def test_choices_frontier_allows_code_one_or_four(self):
        ticket = Ticket("wide", Fraction(2), Fraction(6), Fraction(5), 3)
        legal = [1, 2, 3, 4]
        chosen = select_position(self.VALUES, list(range(5)), 1, ticket)
        self.assertIn(chosen, (1, 4))
        self.assertTrue(pareto_optimal(chosen, legal, self.VALUES, 1, Fraction(5)))
        # The scaffold's deterministic travel-first tie break lands on code 1.
        self.assertEqual(chosen, 1)
        for code in (1, 4):
            self.assertTrue(pareto_optimal(code, legal, self.VALUES, 1, Fraction(5)))

    def test_no_legal_code_returns_none(self):
        ticket = Ticket("bright", Fraction(6), Fraction(6), Fraction(6), 1)
        self.assertIsNone(select_position(self.VALUES, list(range(5)), 1, ticket))

    def test_forced_reservations_funnel_to_code_four(self):
        ticket = Ticket("wide", Fraction(2), Fraction(6), Fraction(5), 3)
        self.assertEqual(select_position(self.VALUES, [0, 4], 1, ticket), 4)
        bright = Ticket("bright", Fraction(6), Fraction(6), Fraction(6), 1)
        self.assertEqual(select_position(self.VALUES, [0, 4], 4, bright), 4)


class TestShippedSampleReplays(unittest.TestCase):
    def test_split_and_whole_report_same_calibration_and_tickets(self):
        split = call(sample_commands("split.jsonl"))[1]
        whole = call(sample_commands("whole.jsonl"))[1]
        for receipts in (split, whole):
            fit_row = responses_by_op(receipts, "fit")[0]
            self.assertEqual(fit_row["knots"], EXPECTED_KNOTS)
            self.assertEqual(fit_row["loss"], "8/3")
            plateau = responses_by_op(receipts, "tune")[0]
            self.assertEqual(plateau["status"], "applied")
            self.assertIn(plateau["code"], (2, 3))
            self.assertEqual(plateau["brightness"], "8/3")
            self.assertEqual(plateau["error"], "0")
            local = responses_by_op(receipts, "tune")[1]
            self.assertEqual(local["status"], "applied")
            self.assertEqual(local["code"], plateau["code"])
            self.assertEqual(local["previous"], plateau["code"])
            self.assertEqual(local["moved"], 0)
            reads = responses_by_op(receipts, "read")
            self.assertEqual(reads[-1]["code"], plateau["code"])
            self.assertEqual(reads[-1]["brightness"], "8/3")
            self.assertEqual(reads[-1]["applied"], 2)
            self.assertEqual(reads[-1]["last_ticket"]["ticket"], "local")
        # Calibration and ticket receipts are identical across the two files;
        # only the batch-counter transport fields may differ.
        self.assertEqual(
            [r for r in split if r.get("op") in ("fit", "tune", "read")],
            [r for r in whole if r.get("op") in ("fit", "tune", "read")],
        )

    def test_choices_ticket_lands_on_pareto_point_and_branch_is_consistent(self):
        receipts = call(sample_commands("choices.jsonl"))[1]
        fit_row = responses_by_op(receipts, "fit")[0]
        values = scale_from_fit(fit_row, 4)
        wide, bright = responses_by_op(receipts, "tune")
        self.assertEqual(wide["status"], "applied")
        self.assertIn(wide["code"], (1, 4))
        legal = [c for c in range(5)
                 if Fraction(2) <= values[c] <= Fraction(6) and abs(c - 1) <= 3]
        self.assertTrue(pareto_optimal(wide["code"], legal, values, 1, Fraction(5)))
        reads = responses_by_op(receipts, "read")
        if wide["code"] == 1:
            self.assertEqual(bright["status"], "held")
            self.assertEqual(bright["code"], 1)
            self.assertEqual(reads[-1]["code"], 1)
            self.assertEqual(reads[-1]["last_ticket"]["ticket"], "wide")
        else:
            self.assertEqual(bright["status"], "applied")
            self.assertEqual(bright["code"], 4)
            self.assertEqual(bright["moved"], 0)
            self.assertEqual(bright["brightness"], "6")
            self.assertEqual(reads[-1]["code"], 4)
            self.assertEqual(reads[-1]["last_ticket"]["ticket"], "bright")

    def test_forced_tickets_both_redeem_at_code_four(self):
        receipts = call(sample_commands("forced.jsonl"))[1]
        wide, bright = responses_by_op(receipts, "tune")
        self.assertEqual((wide["status"], wide["code"]), ("applied", 4))
        self.assertEqual((bright["status"], bright["code"]), ("applied", 4))
        self.assertEqual(bright["previous"], 4)
        self.assertEqual(bright["moved"], 0)
        reads = responses_by_op(receipts, "read")
        self.assertEqual(reads[-1]["code"], 4)
        self.assertEqual(reads[-1]["brightness"], "6")
        self.assertEqual(reads[-1]["applied"], 2)
        self.assertEqual(reads[-1]["last_ticket"]["ticket"], "bright")

    def test_archive_reopen_reads_history_position_and_runs_next_ticket(self):
        with TemporaryDirectory() as directory:
            archive = Path(directory) / "bench.archive"
            save_proc, save_receipts = call(sample_commands("save.jsonl"), "--save", archive)
            self.assertEqual(save_proc.returncode, 0, save_proc.stderr)
            self.assertTrue(save_receipts[-1]["ok"])
            open_proc, open_receipts = call(sample_commands("open.jsonl"), "--archive", archive)
            self.assertEqual(open_proc.returncode, 0, open_proc.stderr)
            read_first, tune_return, read_last = open_receipts
            self.assertEqual(read_first["code"], 4)
            self.assertEqual(read_first["brightness"], "6")
            self.assertEqual(read_first["last_ticket"]["ticket"], "old")
            self.assertEqual(read_first["last_ticket"]["code"], 4)
            self.assertEqual(tune_return["status"], "applied")
            self.assertEqual((tune_return["previous"], tune_return["code"]), (4, 3))
            self.assertEqual(tune_return["brightness"], "8/3")
            self.assertEqual(tune_return["error"], "1/3")
            self.assertEqual(read_last["code"], 3)
            self.assertEqual(read_last["last_ticket"]["ticket"], "return")


if __name__ == "__main__":
    unittest.main()
