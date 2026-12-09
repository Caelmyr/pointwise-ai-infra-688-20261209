"""Public request and readback records for a physical shutter move."""

from dataclasses import dataclass
from fractions import Fraction

from aperture.exposures import ProtocolError, fraction, integer, object_with, token


@dataclass(frozen=True)
class Ticket:
    key: str
    lower: Fraction
    upper: Fraction
    target: Fraction
    travel: int

    @classmethod
    def from_wire(cls, data, last):
        object_with(data, ("op", "ticket", "lower", "upper", "target", "travel"))
        result = cls(
            token(data["ticket"], "ticket"),
            fraction(data["lower"], "lower"),
            fraction(data["upper"], "upper"),
            fraction(data["target"], "target"),
            integer(data["travel"], "travel", 0, last),
        )
        if result.lower > result.upper:
            raise ProtocolError("interval", "lower exceeds upper")
        return result


@dataclass(frozen=True)
class UsedTicket:
    key: str
    calibration: str
    revision: int
    before: int
    after: int
    brightness: Fraction
    error: Fraction
    request: Ticket

    def wire(self):
        return {
            "ticket": self.key,
            "round": self.calibration,
            "revision": self.revision,
            "previous": self.before,
            "code": self.after,
            "brightness": str(self.brightness),
            "error": str(self.error),
            "moved": abs(self.after - self.before),
            "limits": {
                "lower": str(self.request.lower),
                "upper": str(self.request.upper),
                "target": str(self.request.target),
                "travel": self.request.travel,
            },
        }

    @classmethod
    def from_wire(cls, data, last):
        object_with(data, (
            "ticket", "round", "revision", "previous", "code", "brightness", "error", "moved", "limits",
        ))
        key = token(data["ticket"], "ticket")
        limits = object_with(data["limits"], ("lower", "upper", "target", "travel"))
        request = Ticket.from_wire({"op": "tune", "ticket": key, **limits}, last)
        ticket = cls(
            key,
            token(data["round"], "round"),
            integer(data["revision"], "revision", 1, 1000000000),
            integer(data["previous"], "previous", 0, last),
            integer(data["code"], "code", 0, last),
            fraction(data["brightness"], "brightness", 4000),
            fraction(data["error"], "error", 4000),
            request,
        )
        integer(data["moved"], "moved", 0, last)
        if (
            ticket.wire() != data
            or not request.lower <= ticket.brightness <= request.upper
            or abs(ticket.after - ticket.before) > request.travel
            or ticket.error != abs(ticket.brightness - request.target)
        ):
            raise ProtocolError("history", "inconsistent saved ticket")
        return ticket
