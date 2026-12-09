"""Decode the instrument's public scalars and records."""

from fractions import Fraction
import re


class ProtocolError(ValueError):
    """A rejected operation with a stable response code."""

    def __init__(self, code, detail):
        self.code = code
        super().__init__(detail)


def integer(value, label, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ProtocolError("integer", f"{label} must be an integer in [{lo}, {hi}]")
    return value


def token(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", value):
        raise ProtocolError("token", f"{label} must be a bench token")
    return value


def fraction(value, label, digits=48):
    if type(value) is int and -10 ** digits < value < 10 ** digits:
        result = Fraction(value)
    elif isinstance(value, str) and re.fullmatch(
        rf"-?[0-9]{{1,{digits}}}(?:/[1-9][0-9]{{0,{digits - 1}}})?", value
    ):
        result = Fraction(value)
    else:
        raise ProtocolError("quantity", f"{label} must be an integer or fraction")
    return result


def flag(value, label):
    if type(value) is not bool:
        raise ProtocolError("boolean", f"{label} must be a boolean")
    return value


def object_with(data, required, optional=()):
    if not isinstance(data, dict):
        raise ProtocolError("object", "record must be an object")
    absent = set(required).difference(data)
    unknown = set(data).difference(required, optional)
    if absent:
        raise ProtocolError("missing", "missing " + ", ".join(sorted(absent)))
    if unknown:
        raise ProtocolError("unknown", "unknown " + ", ".join(sorted(unknown)))
    return data


def fraction_wire(value):
    return str(value)


def rows_list(raw, label, limit):
    if not isinstance(raw, list) or not 1 <= len(raw) <= limit:
        raise ProtocolError("list", f"{label} must have 1 to {limit} entries")
    return raw
