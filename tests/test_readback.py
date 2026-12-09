import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from support import ROOT, call, ramp, request, station, tune


def signed_archive(path, mutate):
    envelope = json.loads(path.read_text())
    mutate(envelope["record"]["state"])
    encoded = json.dumps(envelope["record"], ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    envelope["sha256"] = hashlib.sha256(encoded.encode("ascii")).hexdigest()
    path.write_text(json.dumps(envelope))


class TestReadback(unittest.TestCase):
    def test_refitting_updates_current_brightness_but_preserves_applied_value(self):
        commands = ramp() + [
            tune("original", 6, 6, 6, 2),
            request("start", round="zero", portion=10),
            request("observe", rows=[[0, 0, 1], [4, 4, 1]]),
            request("fit"), request("read"), request("history", after=0, limit=5),
        ]
        process, receipts = call(commands)
        self.assertEqual(process.returncode, 0)
        read, page = receipts[-2:]
        self.assertEqual(read["round"], "zero")
        self.assertEqual(read["revision"], 2)
        self.assertEqual(read["brightness"], "3")
        self.assertEqual(read["last_ticket"]["revision"], 1)
        self.assertEqual(read["last_ticket"]["brightness"], "6")
        self.assertEqual(page["entries"], [{"sequence": 1, **read["last_ticket"]}])

    def test_pagination_observes_applied_order_and_skips_held_tickets(self):
        commands = ramp() + [
            tune("same", 4, 4, 4, 1), tune("held", 10, 10, 10, 4),
            tune("same", 6, 6, 6, 1), request("history", after=0, limit=1),
            request("history", after=1, limit=1), request("history", after=2, limit=1),
        ]
        _, receipts = call(commands)
        first, second, end = receipts[-3:]
        self.assertEqual(first["entries"][0]["sequence"], 1)
        self.assertEqual(first["entries"][0]["code"], 2)
        self.assertTrue(first["more"])
        self.assertEqual(first["next_after"], 1)
        self.assertEqual(second["entries"][0]["sequence"], 2)
        self.assertEqual(second["entries"][0]["previous"], 2)
        self.assertFalse(second["more"])
        self.assertEqual(end["entries"], [])
        self.assertEqual(end["next_after"], 2)

    def test_rejection_of_history_cursor_keeps_mechanical_state(self):
        commands = ramp() + [
            request("read"), request("history", after=1, limit=1),
            request("history", after=0, limit=0), request("read"),
        ]
        _, receipts = call(commands)
        self.assertEqual(receipts[-4], receipts[-1])
        self.assertEqual([row["error"] for row in receipts[-3:-1]], ["integer", "integer"])

    def test_cold_history_retains_old_revision_across_two_saves(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "stable.archive"
            commands = ramp() + [tune("original", 6, 6, 6, 2), request("save")]
            first, receipts = call(commands, "--save", path)
            self.assertEqual(first.returncode, 0)
            self.assertTrue(receipts[-1]["ok"])
            commands = [
                request("start", round="again", portion=10),
                request("observe", rows=[[0, 0, 1], [4, 4, 1]]), request("fit"),
                tune("next", 4, 4, 4, 1), request("save"),
            ]
            refreshed, receipts = call(commands, "--archive", path, "--save", path)
            self.assertEqual(refreshed.returncode, 0)
            self.assertTrue(receipts[-1]["ok"])
            opened, receipts = call([request("history", after=0, limit=5)], "--archive", path)
            self.assertEqual(opened.returncode, 0)
            entries = receipts[0]["entries"]
            self.assertEqual([row["revision"] for row in entries], [1, 2])
            self.assertEqual([row["brightness"] for row in entries], ["6", "4"])
            self.assertEqual([row["previous"] for row in entries], [1, 3])
            self.assertEqual([row["code"] for row in entries], [3, 4])

    def test_archive_with_valid_checksum_and_false_brightness_is_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "rig.archive"
            commands = ramp() + [tune("last", 6, 6, 6, 2), request("save")]
            call(commands, "--save", path)

            def change(state):
                record = state["shutter"]["applied"][0]
                record["brightness"] = "7"
                record["limits"]["upper"] = "7"
                record["error"] = "1"

            signed_archive(path, change)
            process, responses = call([request("read")], "--archive", path)
            self.assertEqual(process.returncode, 2)
            self.assertFalse(responses)
            self.assertIn("recorded calibration", process.stderr)

    def test_archive_with_valid_checksum_and_future_revision_is_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "rig.archive"
            commands = ramp() + [tune("last", 6, 6, 6, 2), request("save")]
            call(commands, "--save", path)

            def change(state):
                state["shutter"]["applied"][0]["revision"] = 2

            signed_archive(path, change)
            process, responses = call([request("read")], "--archive", path)
            self.assertEqual(process.returncode, 2)
            self.assertFalse(responses)
            self.assertIn("calibration order", process.stderr)

    def test_invalid_raw_json_keeps_output_aligned(self):
        body = ('{"op":"bench","bench":"open","last":8,"home":2}\n'
                '[{"op":"read"}\n'
                '{"op":"read"}\n')
        process = subprocess.run([sys.executable, "-B", "-m", "aperture"],
                                 input=body, text=True, capture_output=True, cwd=ROOT, check=False)
        self.assertEqual(process.returncode, 0)
        first, error, later = [json.loads(line) for line in process.stdout.splitlines()]
        self.assertEqual(first["code"], 2)
        self.assertEqual(error["error"], "json")
        self.assertEqual(later["code"], 2)

    def test_save_and_reopen_without_any_calibration(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "unfitted.archive"
            create = station()[:1] + [request("reserve", code=1, closed=True), request("save")]
            process, receipts = call(create, "--save", path)
            self.assertEqual(process.returncode, 0)
            self.assertEqual(receipts[-1]["revision"], 0)
            reopened, receipts = call([
                request("read"), request("history", after=0, limit=8), tune("bad", 0, 4, 2, 0),
            ], "--archive", path)
            self.assertEqual(reopened.returncode, 0)
            self.assertEqual(receipts[0]["occupancy"], "reserved")
            self.assertIsNone(receipts[0]["brightness"])
            self.assertEqual(receipts[1]["entries"], [])
            self.assertEqual(receipts[2]["error"], "calibration")

    def test_historical_ticket_carries_exact_limits(self):
        commands = ramp() + [tune("measured", "1/2", "5/2", "-5/3", 3), request("read")]
        _, receipts = call(commands)
        result, read = receipts[-2:]
        self.assertEqual(result["code"], 1)
        self.assertEqual(result["brightness"], "2")
        self.assertEqual(result["error"], "11/3")
        self.assertEqual(result["limits"], {"lower": "1/2", "upper": "5/2", "target": "-5/3", "travel": 3})
        self.assertEqual(read["last_ticket"]["limits"], result["limits"])

    def test_superseded_history_with_impossible_motion_is_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "moving.archive"
            initial = ramp() + [tune("first", 6, 6, 6, 2)]
            new = [request("start", round="next", portion=9),
                   request("observe", rows=[[0, 15, 1]]), request("fit"), request("save")]
            _, responses = call(initial + new, "--save", path)
            self.assertTrue(responses[-1]["ok"])

            def change(state):
                state["shutter"]["applied"][0]["limits"]["travel"] = 1

            signed_archive(path, change)
            process, rows = call([request("read")], "--archive", path)
            self.assertEqual(process.returncode, 2)
            self.assertFalse(rows)
            self.assertIn("inconsistent saved ticket", process.stderr)

    def test_malformed_rational_does_not_consume_a_ticket_or_move(self):
        commands = ramp() + [
            tune("bad", "1/0", "4", 4, 2), request("read"),
            tune("good", 4, 4, 4, 2), request("history", after=0, limit=8),
        ]
        _, responses = call(commands)
        self.assertEqual(responses[-4]["error"], "quantity")
        self.assertEqual(responses[-3]["code"], 1)
        self.assertEqual(responses[-3]["applied"], 0)
        self.assertEqual(responses[-2]["previous"], 1)
        self.assertEqual(responses[-1]["entries"][0]["sequence"], 1)

    def test_reopening_a_reserved_current_code_keeps_it_unavailable(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "reserved.archive"
            commands = ramp() + [request("reserve", code=1, closed=True), request("save")]
            call(commands, "--save", path)
            continuation = [
                request("read"), tune("hold", 2, 2, 2, 0),
                request("reserve", code=1, closed=False),
                tune("apply", 2, 2, 2, 0), request("read"),
            ]
            _, rows = call(continuation, "--archive", path)
            self.assertEqual(rows[0]["occupancy"], "reserved")
            self.assertEqual(rows[1]["status"], "held")
            self.assertEqual(rows[3]["status"], "applied")
            self.assertEqual(rows[4]["applied"], 1)
            self.assertEqual(rows[4]["last_ticket"]["ticket"], "apply")

    def test_equal_limits_on_unobserved_code_survive_archive(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "tie.archive"
            commands = station(last=3, home=0) + [
                request("observe", rows=[[0, 0, 1], [3, 1, 1]]), request("fit"),
                tune("third", "1/3", "1/3", "1/3", 1), request("save"),
            ]
            _, responses = call(commands, "--save", path)
            self.assertEqual(responses[-2]["brightness"], "1/3")
            process, rows = call([request("history", after=0, limit=5)], "--archive", path)
            self.assertEqual(process.returncode, 0)
            self.assertEqual(rows[0]["entries"][0]["limits"]["lower"], "1/3")
            self.assertEqual(rows[0]["entries"][0]["brightness"], "1/3")
