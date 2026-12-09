"""Keep protocol rejections local to the requesting line."""

import json

from aperture.exposures import ProtocolError, object_with, token
from aperture.shutter import Shutter
from .archive import serialize
from .bench import Bench


class Terminal:
    def __init__(self, archive=None, output=None):
        self.bench = None if archive is None else Bench.load(archive)
        self.output = output

    def dispatch(self, data):
        if not isinstance(data, dict) or "op" not in data:
            raise ProtocolError("command", "request requires an op")
        op = token(data["op"], "op")
        if op == "bench":
            object_with(data, ("op", "bench", "last", "home"))
            self.bench = Bench(data["bench"], Shutter(data["last"], data["home"]))
            return self.bench.read({"op": "read"})
        if self.bench is None:
            raise ProtocolError("bench", "open an instrument bench first")
        if op == "save":
            object_with(data, ("op",))
            if self.output is None:
                raise ProtocolError("archive", "save requires the terminal --save option")
            return self.bench.save(self.output)
        handlers = {
            "start": self.bench.start,
            "observe": self.bench.observe,
            "fit": self.bench.finish,
            "tune": self.bench.tune,
            "reserve": self.bench.reserve,
            "read": self.bench.read,
            "history": self.bench.history,
        }
        if op not in handlers:
            raise ProtocolError("command", "unknown operation")
        return handlers[op](data)

    def stream(self, source, sink):
        for line in source:
            try:
                request = json.loads(line)
                result = self.dispatch(request)
                response = {"ok": True, "op": request["op"], **result}
            except (json.JSONDecodeError, RecursionError):
                response = {"ok": False, "error": "json", "detail": "invalid JSON request"}
            except ProtocolError as error:
                response = {"ok": False, "error": error.code, "detail": str(error)}
            except ValueError:
                response = {"ok": False, "error": "json", "detail": "invalid JSON number"}
            sink.write(serialize(response) + "\n")
            sink.flush()
