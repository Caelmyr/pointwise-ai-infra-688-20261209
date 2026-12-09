"""Collect exposure records across a tagged calibration run."""

from dataclasses import dataclass

from .encoding import ProtocolError, integer, rows_list, token

MAX_CODE = 4095
MAX_ROWS = 65536
MAX_EXPOSURE = 1000000
MAX_WEIGHT = 10000
MAX_ROUND_WEIGHT = 24576


@dataclass(frozen=True)
class Exposure:
    code: int
    reading: int
    weight: int

    @classmethod
    def from_wire(cls, wire, last):
        if not isinstance(wire, list) or len(wire) != 3:
            raise ProtocolError("exposure", "exposure must be [code, reading, weight]")
        code, reading, weight = wire
        return cls(
            integer(code, "code", 0, last),
            integer(reading, "reading", -MAX_EXPOSURE, MAX_EXPOSURE),
            integer(weight, "weight", 1, MAX_WEIGHT),
        )


@dataclass(frozen=True)
class Moment:
    weight: int = 0
    total: int = 0
    squares: int = 0

    def ingest(self, row):
        return Moment(
            self.weight + row.weight,
            self.total + row.weight * row.reading,
            self.squares + row.weight * row.reading * row.reading,
        )

    def merge(self, other):
        return Moment(
            self.weight + other.weight,
            self.total + other.total,
            self.squares + other.squares,
        )


@dataclass(frozen=True)
class Portion:
    by_code: dict
    count: int


class ExposureRun:
    def __init__(self, label, portion, last):
        self.label = token(label, "round")
        self.portion_size = integer(portion, "portion", 1, MAX_ROWS)
        self.last = integer(last, "last", 1, MAX_CODE)
        self.count = 0
        self.total_weight = 0
        self._finished = []
        self._pending = {}
        self._pending_count = 0

    def add(self, raw):
        raw = rows_list(raw, "rows", MAX_ROWS)
        if self.count + len(raw) > MAX_ROWS:
            raise ProtocolError("capacity", f"round permits at most {MAX_ROWS} observations")
        exposures = [Exposure.from_wire(wire, self.last) for wire in raw]
        incoming_weight = sum(row.weight for row in exposures)
        if self.total_weight + incoming_weight > MAX_ROUND_WEIGHT:
            raise ProtocolError("capacity", f"round weight cannot exceed {MAX_ROUND_WEIGHT}")
        for observation in exposures:
            code = observation.code
            moment = self._pending.get(code, Moment())
            self._pending[code] = moment.ingest(observation)
            self._pending_count += 1
            if self._pending_count == self.portion_size:
                self._finished.append(Portion(self._pending, self._pending_count))
                self._pending = {}
                self._pending_count = 0
        self.count += len(exposures)
        self.total_weight += incoming_weight
        return self.count

    def portions(self):
        if not self.count:
            raise ProtocolError("empty", "calibration requires observations")
        if self._pending_count:
            return (*self._finished, Portion(self._pending, self._pending_count))
        return tuple(self._finished)

    def describe(self):
        return {
            "round": self.label,
            "samples": self.count,
            "portion_capacity": self.portion_size,
            "finished_portions": len(self._finished),
            "pending_samples": self._pending_count,
        }


def combine(portions):
    by_code = {}
    for portion in portions:
        for code, moments in portion.by_code.items():
            if code in by_code:
                by_code[code] = by_code[code].merge(moments)
            else:
                by_code[code] = moments
    return by_code
