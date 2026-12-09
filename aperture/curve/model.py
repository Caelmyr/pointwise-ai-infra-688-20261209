"""A frozen calibration and its exact value at every physical code."""

from dataclasses import dataclass
from fractions import Fraction

from aperture.exposures import ProtocolError, fraction, integer, object_with, token, MAX_ROWS, MAX_ROUND_WEIGHT


@dataclass(frozen=True)
class Calibration:
    label: str
    samples: int
    weight: int
    loss: Fraction
    knots: tuple
    values: tuple

    def wire(self):
        return {
            "round": self.label,
            "samples": self.samples,
            "weight": self.weight,
            "loss": str(self.loss),
            "knots": [[code, str(value)] for code, value in self.knots],
        }

    @classmethod
    def from_wire(cls, data, last):
        object_with(data, ("round", "samples", "weight", "loss", "knots"))
        name = token(data["round"], "round")
        samples = integer(data["samples"], "samples", 1, MAX_ROWS)
        weight = integer(data["weight"], "weight", samples, min(samples * 10000, MAX_ROUND_WEIGHT))
        loss = fraction(data["loss"], "loss", 4000)
        if loss < 0:
            raise ProtocolError("curve", "recorded calibration loss cannot be negative")
        wire = data["knots"]
        if not isinstance(wire, list) or not 1 <= len(wire) <= min(samples, last + 1):
            raise ProtocolError("curve", "invalid number of calibration knots")
        knots = []
        for raw in wire:
            if not isinstance(raw, list) or len(raw) != 2:
                raise ProtocolError("curve", "calibration knot must be [code, value]")
            code = integer(raw[0], "code", 0, last)
            value = fraction(raw[1], "brightness", 4000)
            if knots and (code <= knots[-1][0] or value < knots[-1][1]):
                raise ProtocolError("curve", "recorded calibration has unordered knots")
            knots.append((code, value))
        return cls(name, samples, weight, loss, tuple(knots), dense_values(knots, last))


def dense_values(knots, last):
    """Evaluate all integer codes in order, extending the end measurements."""
    first_code, first_value = knots[0]
    dense = [first_value] * (first_code + 1)
    previous_code = first_code
    previous_value = first_value
    for code, value in knots[1:]:
        width = code - previous_code
        if width > 1:
            if value == previous_value:
                dense.extend([value] * (width - 1))
            else:
                delta = (value - previous_value) / width
                dense.extend(previous_value + delta * offset for offset in range(1, width))
        dense.append(value)
        previous_code, previous_value = code, value
    dense.extend([previous_value] * (last - previous_code))
    return tuple(dense)
