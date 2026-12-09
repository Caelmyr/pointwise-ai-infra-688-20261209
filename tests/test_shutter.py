from fractions import Fraction
import unittest

from aperture.curve import fit
from aperture.exposures import ExposureRun, ProtocolError
from aperture.shutter import Shutter, Ticket, UsedTicket


def model():
    run = ExposureRun("lamp", 12, 4)
    run.add([[0, -1, 1], [4, 7, 1]])
    return fit(run)


def ticket(name, lower, upper, target, travel):
    return Ticket(name, Fraction(lower), Fraction(upper), Fraction(target), travel)


class TestPhysicalShutter(unittest.TestCase):
    def test_exact_endpoint_at_maximum_travel_applies(self):
        # TRAP-57
        shutter = Shutter(4, 0)
        result = shutter.tune(model(), ticket("stable", 3, 3, 3, 2))
        self.assertEqual(result["status"], "applied")
        self.assertEqual(result["moved"], 2)
        self.assertEqual(shutter.read(model())["brightness"], "3")
        self.assertEqual(shutter.read(model())["code"], 2)

    def test_held_ticket_has_no_physical_effect(self):
        shutter = Shutter(4, 0)
        shutter.tune(model(), ticket("before", 1, 1, 1, 2))
        before = shutter.read(model())
        result = shutter.tune(model(), ticket("too-far", 7, 7, 7, 2))
        self.assertEqual(result, {"ticket": "too-far", "status": "held", "code": 1})
        self.assertEqual(shutter.read(model()), before)

    def test_reserving_current_position_does_not_move_the_shutter(self):
        shutter = Shutter(4, 2)
        self.assertEqual(shutter.reserve(2, True)["available"], 4)
        self.assertEqual(shutter.reserve(2, True)["available"], 4)
        result = shutter.tune(model(), ticket("precise", 3, 3, 3, 0))
        self.assertEqual(result["status"], "held")
        self.assertEqual(shutter.read(model())["occupancy"], "reserved")
        self.assertEqual(shutter.reserve(2, False)["available"], 5)
        self.assertEqual(shutter.tune(model(), ticket("retry", 3, 3, 3, 0))["status"], "applied")

    def test_recorded_movement_cannot_be_rewritten(self):
        used = UsedTicket("r", "s", 1, 1, 2, Fraction(3), Fraction(1), ticket("r", 0, 4, 4, 3))
        invalid = {**used.wire(), "moved": 7}
        with self.assertRaises(ProtocolError):
            UsedTicket.from_wire(invalid, 4)

    def test_archive_retains_actual_position_and_reservation(self):
        shutter = Shutter(4, 0)
        shutter.reserve(1, True)
        shutter.tune(model(), ticket("three", 5, 5, 5, 3))
        loaded = Shutter.from_snapshot(shutter.snapshot())
        self.assertEqual(loaded.read(model()), shutter.read(model()))
        self.assertEqual(loaded.enabled, [0, 2, 3, 4])
        self.assertEqual(loaded.tune(model(), ticket("two", 3, 3, 3, 1))["previous"], 3)

    def test_well_formed_but_disconnected_archive_is_rejected(self):
        shutter = Shutter(4, 0)
        shutter.tune(model(), ticket("three", 5, 5, 5, 3))
        snapshot = shutter.snapshot()
        snapshot["home"] = 1
        with self.assertRaises(ProtocolError):
            Shutter.from_snapshot(snapshot)

    def test_ticket_inverted_interval_is_rejected_before_set(self):
        data = {"op": "tune", "ticket": "inverted", "lower": 2, "upper": 1, "target": 2, "travel": 4}
        with self.assertRaises(ProtocolError) as error:
            Ticket.from_wire(data, 4)
        self.assertEqual(error.exception.code, "interval")
