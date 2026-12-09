"""Physical shutter availability and execution of a tuning ticket."""

from bisect import bisect_left, bisect_right

from aperture.exposures import ProtocolError, flag, integer, object_with, MAX_CODE
from .tickets import UsedTicket


def select_position(values, enabled, current, ticket):
    """Pick the destination of a tuning ticket, or ``None`` when infeasible.

    A code is legal only when it is inside the ticket's closed brightness
    interval, within ``travel`` of the actual current code, and currently
    enabled (a reserved code can never be a destination).  The calibration
    scale is nondecreasing, so the brightness interval maps to a contiguous
    code span via exact binary searches; intersecting it with the travel span
    and the sorted enabled registry leaves the legal set.

    The winner uses the deterministic lexicographic preference
    ``(travel, target error, code)``.  Minimizing travel first and error
    second yields a Pareto-optimal setting: no other legal code is no worse
    on both travel and error with a strict improvement in either.
    """
    last = len(values) - 1
    value_low = bisect_left(values, ticket.lower)
    value_high = bisect_right(values, ticket.upper) - 1
    travel_low = max(0, current - ticket.travel)
    travel_high = min(last, current + ticket.travel)
    low = max(value_low, travel_low)
    high = min(value_high, travel_high)
    if low > high:
        return None
    start = bisect_left(enabled, low)
    stop = bisect_right(enabled, high)
    best = None
    best_key = None
    for index in range(start, stop):
        code = enabled[index]
        key = (abs(code - current), abs(values[code] - ticket.target), code)
        if best_key is None or key < best_key:
            best_key = key
            best = code
    return best


class Shutter:
    def __init__(self, last, home):
        self.last = integer(last, "last", 1, MAX_CODE)
        self.home = integer(home, "home", 0, self.last)
        self.current = self.home
        self.enabled = list(range(self.last + 1))
        self.closed = set()
        self.applied = []

    def reserve(self, code, closed):
        code = integer(code, "code", 0, self.last)
        closed = flag(closed, "closed")
        if closed != (code in self.closed):
            index = bisect_left(self.enabled, code)
            if closed:
                self.enabled.pop(index)
                self.closed.add(code)
            else:
                self.enabled.insert(index, code)
                self.closed.remove(code)
        return {"code": code, "closed": closed, "available": len(self.enabled)}

    def tune(self, calibration, ticket, revision=1):
        code = select_position(calibration.values, self.enabled, self.current, ticket)
        if code is None:
            return {"ticket": ticket.key, "status": "held", "code": self.current}
        used = UsedTicket(
            ticket.key,
            calibration.label,
            revision,
            self.current,
            code,
            calibration.values[code],
            abs(calibration.values[code] - ticket.target),
            ticket,
        )
        if len(self.applied) == 4096:
            raise ProtocolError("history", "bench permits up to 4096 applied tickets")
        self.applied.append(used)
        self.current = code
        return {"status": "applied", **used.wire()}

    def read(self, calibration):
        value = None if calibration is None else str(calibration.values[self.current])
        latest = None if not self.applied else self.applied[-1].wire()
        return {
            "code": self.current,
            "brightness": value,
            "occupancy": "reserved" if self.current in self.closed else "available",
            "applied": len(self.applied),
            "last_ticket": latest,
        }

    def history(self, after, limit):
        after = integer(after, "after", 0, len(self.applied))
        limit = integer(limit, "limit", 1, 128)
        entries = self.applied[after:after + limit]
        marks = [
            {"sequence": sequence, **record.wire()}
            for sequence, record in enumerate(entries, after + 1)
        ]
        end = after + len(marks)
        return {"entries": marks, "next_after": end, "more": end < len(self.applied)}

    def validate_history(self, calibration, revision):
        prior_revision = 0
        for entry in self.applied:
            if not prior_revision <= entry.revision <= revision:
                raise ProtocolError("history", "saved ticket calibration order is invalid")
            if entry.revision == revision and (
                entry.calibration != calibration.label
                or entry.brightness != calibration.values[entry.after]
            ):
                raise ProtocolError("history", "saved ticket differs from the recorded calibration")
            prior_revision = entry.revision

    def snapshot(self):
        return {
            "last": self.last,
            "home": self.home,
            "code": self.current,
            "reservations": sorted(self.closed),
            "applied": [record.wire() for record in self.applied],
        }

    @classmethod
    def from_snapshot(cls, wire):
        object_with(wire, ("last", "home", "code", "reservations", "applied"))
        restored = cls(wire["last"], wire["home"])
        current = integer(wire["code"], "code", 0, restored.last)
        reservations = wire["reservations"]
        if not isinstance(reservations, list) or len(reservations) > restored.last + 1:
            raise ProtocolError("history", "invalid saved reservations")
        for raw in reservations:
            code = integer(raw, "code", 0, restored.last)
            if code in restored.closed:
                raise ProtocolError("history", "duplicate saved reservation")
            restored.reserve(code, True)
        applied = wire["applied"]
        if not isinstance(applied, list) or len(applied) > 4096:
            raise ProtocolError("history", "invalid saved tickets")
        for raw in applied:
            used = UsedTicket.from_wire(raw, restored.last)
            if used.before != restored.current:
                raise ProtocolError("history", "saved ticket travel does not connect")
            restored.applied.append(used)
            restored.current = used.after
        if restored.current != current:
            raise ProtocolError("history", "saved shutter position does not match its tickets")
        return restored
