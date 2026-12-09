import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from support import call, ramp, request, station, tune


class TestTerminalStation(unittest.TestCase):
    def test_unopened_then_opened_bench_answers_both_lines(self):
        completed, receipts = call([request("read"), request("bench", bench="east", last=5, home=2)])
        self.assertEqual(completed.returncode, 0)
        self.assertFalse(receipts[0]["ok"])
        self.assertTrue(receipts[1]["ok"])
        self.assertEqual(receipts[1]["code"], 2)
        self.assertIsNone(receipts[1]["brightness"])

    def test_fit_fails_empty_round_but_accepts_next_exposure(self):
        commands = station() + [
            request("fit"),
            request("observe", rows=[[1, 4, 1]]),
            request("fit"),
        ]
        completed, receipts = call(commands)
        self.assertEqual(completed.returncode, 0)
        self.assertEqual(receipts[-3]["error"], "empty")
        self.assertEqual(receipts[-1]["revision"], 1)
        self.assertEqual(receipts[-1]["knots"], [[1, "4"]])

    def test_pending_round_leaves_previous_curve_installed(self):
        commands = ramp() + [request("start", round="shade", portion=3), request("read")]
        _, receipts = call(commands)
        self.assertEqual(receipts[-1]["brightness"], "2")
        self.assertEqual(receipts[-1]["round"], "zero")
        self.assertEqual(receipts[-1]["pending"]["round"], "shade")

    def test_bad_archive_hash_rejects_before_first_request(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "bench.record"
            _, receipts = call(ramp() + [request("save")], "--save", path)
            self.assertTrue(receipts[-1]["ok"])
            data = json.loads(path.read_text())
            data["record"]["state"]["bench"] = "wrong"
            path.write_text(json.dumps(data))
            process, receipts = call([request("read")], "--archive", path)
            self.assertEqual(process.returncode, 2)
            self.assertIn("checksum", process.stderr)
            self.assertFalse(receipts)

    def test_cold_restore_preserves_the_next_real_action(self):
        # TRAP-60
        with TemporaryDirectory() as directory:
            path = Path(directory) / "bench.record"
            commands = ramp() + [tune("original", 6, 6, 6, 2), request("read"), request("save")]
            process, receipts = call(commands, "--save", path)
            original = receipts[-2]
            self.assertEqual(process.returncode, 0)
            self.assertEqual(original["code"], 3)
            cold, receipts = call([
                request("read"), tune("next", 8, 8, 8, 1), request("read"),
            ], "--archive", path)
            self.assertEqual(cold.returncode, 0)
            self.assertEqual(receipts[0], original)
            self.assertEqual(receipts[1]["previous"], 3)
            self.assertEqual(receipts[2]["code"], 4)
            self.assertEqual(receipts[2]["last_ticket"]["ticket"], "next")

    def test_failed_save_does_not_replace_earlier_archive(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "bench.record"
            operations = ramp() + [request("save"), request("start", round="new", portion=8), request("save")]
            _, receipts = call(operations, "--save", path)
            self.assertEqual(receipts[-1]["error"], "pending")
            _, replayed = call([request("read")], "--archive", path)
            self.assertEqual(replayed[0]["round"], "zero")
            self.assertIsNone(replayed[0]["pending"])

    def test_reservation_survives_refitting(self):
        operations = ramp() + [
            request("reserve", code=1, closed=True), request("start", round="revised", portion=8),
            request("observe", rows=[[0, 0, 1], [4, 4, 1]]), request("fit"), request("read"),
        ]
        _, receipts = call(operations)
        self.assertEqual(receipts[-1]["code"], 1)
        self.assertEqual(receipts[-1]["revision"], 2)
        self.assertEqual(receipts[-1]["brightness"], "1")
        self.assertEqual(receipts[-1]["occupancy"], "reserved")

    def test_new_bench_has_no_previous_room_state(self):
        operations = ramp() + [
            tune("prior", 6, 6, 6, 2), request("reserve", code=2, closed=True),
            request("bench", bench="fresh", last=2, home=2), request("read"),
        ]
        _, receipts = call(operations)
        self.assertEqual(receipts[-2]["bench"], "fresh")
        self.assertEqual(receipts[-1]["applied"], 0)
        self.assertEqual(receipts[-1]["occupancy"], "available")
        self.assertIsNone(receipts[-1]["brightness"])
