"""Reconcile weighted reference observations into a monotone calibration."""

from dataclasses import dataclass
from fractions import Fraction

from aperture.exposures import combine
from .model import Calibration, dense_values


@dataclass(frozen=True)
class Segment:
    begin: int
    end: int
    weight: int
    total: int

    def follows(self, previous):
        return previous.total * self.weight <= self.total * previous.weight

    def join(self, later):
        return Segment(self.begin, later.end, self.weight + later.weight, self.total + later.total)


def ordered_fit(by_code):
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
    # Sum the physical observations by equal fitted value to limit fraction additions.
    # Each record's own square moment remains part of the residual.
    residuals = {}
    for code, value in knots:
        moment = original[code]
        residuals[value] = residuals[value].merge(moment) if value in residuals else moment
    total = Fraction()
    for value, moments in residuals.items():
        total += moments.squares - 2 * value * moments.total + value * value * moments.weight
    return total


def collect_knots(portions, original):
    """Consolidate the fitted exposure portions supplied by the acquisition desk."""
    accumulated = {}
    for portion in portions:
        for code, value in ordered_fit(portion.by_code):
            weight = portion.by_code[code].weight
            accumulated[code] = accumulated.get(code, Fraction()) + value * weight
    result = []
    for code in sorted(original):
        average = accumulated[code] / original[code].weight
        if result:
            average = max(average, result[-1][1])
        result.append((code, average))
    return tuple(result)


def fit(run):
    portions = run.portions()
    original = combine(portions)
    knots = collect_knots(portions, original)
    loss = fitted_loss(knots, original)
    weight = sum(moment.weight for moment in original.values())
    return Calibration(run.label, run.count, weight, loss, knots, dense_values(knots, run.last))
