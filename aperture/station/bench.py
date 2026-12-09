"""Carry out complete operator actions on a synthetic instrument bench."""

from aperture.curve import Calibration, fit
from aperture.exposures import ExposureRun, ProtocolError, integer, object_with, token
from aperture.shutter import Shutter, Ticket
from .archive import read_archive, write_archive


class Bench:
    def __init__(self, name, shutter):
        self.name = token(name, "bench")
        self.shutter = shutter
        self.calibration = None
        self.pending = None
        self.revision = 0

    def start(self, data):
        object_with(data, ("op", "round", "portion"))
        if self.pending is not None:
            raise ProtocolError("pending", "finish the open exposure round first")
        self.pending = ExposureRun(data["round"], data["portion"], self.shutter.last)
        return self.pending.describe()

    def observe(self, data):
        object_with(data, ("op", "rows"))
        if self.pending is None:
            raise ProtocolError("round", "start an exposure round first")
        self.pending.add(data["rows"])
        return self.pending.describe()

    def finish(self, data):
        object_with(data, ("op",))
        if self.pending is None:
            raise ProtocolError("round", "start an exposure round first")
        if self.revision == 1000000000:
            raise ProtocolError("capacity", "bench has exhausted its calibration revisions")
        result = fit(self.pending)
        self.calibration = result
        self.pending = None
        self.revision += 1
        return {"revision": self.revision, **result.wire()}

    def tune(self, data):
        ticket = Ticket.from_wire(data, self.shutter.last)
        if self.calibration is None:
            raise ProtocolError("calibration", "no fitted calibration is installed")
        return self.shutter.tune(self.calibration, ticket, self.revision)

    def reserve(self, data):
        object_with(data, ("op", "code", "closed"))
        return self.shutter.reserve(data["code"], data["closed"])

    def read(self, data):
        object_with(data, ("op",))
        return {
            "bench": self.name,
            "revision": self.revision,
            "round": None if self.calibration is None else self.calibration.label,
            "pending": None if self.pending is None else self.pending.describe(),
            **self.shutter.read(self.calibration),
        }

    def history(self, data):
        object_with(data, ("op", "after", "limit"))
        return self.shutter.history(data["after"], data["limit"])

    def save(self, path):
        if self.pending is not None:
            raise ProtocolError("pending", "finish the open exposure round before saving")
        data = {
            "bench": self.name,
            "revision": self.revision,
            "calibration": None if self.calibration is None else self.calibration.wire(),
            "shutter": self.shutter.snapshot(),
        }
        return {"sha256": write_archive(path, data), "revision": self.revision}

    @classmethod
    def load(cls, path):
        data = read_archive(path)
        object_with(data, ("bench", "revision", "calibration", "shutter"))
        shutter = Shutter.from_snapshot(data["shutter"])
        bench = cls(data["bench"], shutter)
        bench.revision = integer(data["revision"], "revision", 0, 1000000000)
        if data["calibration"] is not None:
            bench.calibration = Calibration.from_wire(data["calibration"], shutter.last)
        if bool(bench.revision) != (bench.calibration is not None) or (
            not bench.revision and shutter.applied
        ):
            raise ProtocolError("archive", "saved revisions and calibration disagree")
        shutter.validate_history(bench.calibration, bench.revision)
        return bench
