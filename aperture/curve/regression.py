"""Reconcile weighted reference observations into a monotone calibration."""

from dataclasses import dataclass
from fractions import Fraction

from aperture.exposures import combine
from .model import Calibration, dense_values


@dataclass(frozen=True)
class Segment:
    """A PAVA block over a contiguous slice of sorted observed codes."""

    begin: int
    end: int
    weight: int
    total: int

    def follows(self, previous):
        # Block means are total / weight; compare by cross multiplication so
        # the isotonic test stays in exact integer arithmetic.
        return previous.total * self.weight <= self.total * previous.weight

    def join(self, later):
        return Segment(self.begin, later.end, self.weight + later.weight, self.total + later.total)


def ordered_fit(by_code):
    """Weighted isotonic regression of code-aggregated exposure moments.

    Returns one knot for every observed code in ascending code order.  Codes
    merged into one PAVA block all carry the block's weighted mean, which is
    the value minimizing the weighted squared residual under the
    nondecreasing-brightness constraint.  Pooling the moments first makes the
    result independent of request boundaries, portion capacity and row order.
    """
    codes = sorted(by_code)
    segments = []
    for index, code in enumerate(codes):
        moment = by_code[code]
        current = Segment(index, index + 1, moment.weight, moment.total)
        while segments and not current.follows(segments[-1]):
            current = segments.pop().join(current)
        segments.append(current)
    knots = []
    for segment in segments:
        value = Fraction(segment.total, segment.weight)
        knots.extend((code, value) for code in codes[segment.begin:segment.end])
    return tuple(knots)


def fitted_loss(knots, original):
    # Sum the physical observations by equal fitted value to limit fraction
    # additions.  Each record's own square moment remains part of the
    # residual, so repeated and unequal-weight observations count exactly.
    residuals = {}
    for code, value in knots:
        moment = original[code]
        if value in residuals:
            residuals[value] = residuals[value].merge(moment)
        else:
            residuals[value] = moment
    total = Fraction()
    for value, moments in residuals.items():
        total += moments.squares - 2 * value * moments.total + value * value * moments.weight
    return total


def collect_knots(portions, original):
    """Consolidate exposure portions into the pooled monotone knots.

    Acquisition portions are transport segmentation only: the fit is the
    weighted isotonic regression of the code-consolidated ``original``
    moments, so the result does not depend on how rows were batched.
    ``portions`` is accepted for call-site compatibility.
    """
    return ordered_fit(original)


def fit(run):
    portions = run.portions()
    original = combine(portions)
    knots = collect_knots(portions, original)
    loss = fitted_loss(knots, original)
    weight = sum(moment.weight for moment in original.values())
    return Calibration(run.label, run.count, weight, loss, knots, dense_values(knots, run.last))
