"""Produce a repeatable set of shifts for the normal terminal."""

import argparse
import json
import sys


def ticket(label, brightness, last):
    return {
        "op": "tune",
        "ticket": label,
        "lower": brightness,
        "upper": brightness + 2,
        "target": brightness + 1,
        "travel": last,
    }


def requests(rounds):
    last = 3071
    for shift in range(rounds):
        yield {"op": "bench", "bench": f"lamp-{shift}", "last": last, "home": shift % 4}
        yield {"op": "start", "round": f"optics-{shift}", "portion": 47 + shift % 13}
        measurements = []
        for code in range(last + 1):
            center = 3 * (code // 2) - shift
            change = 1 if code % 2 == 0 else -1
            measurements.append([code, center + change, 1 + (code // 2) % 2])
        # Alternate which half reaches each acquisition batch first.
        if shift % 2:
            measurements = measurements[1::2] + measurements[::2]
        for begin in range(0, len(measurements), 512):
            yield {"op": "observe", "rows": measurements[begin:begin + 512]}
        yield {"op": "fit"}
        for turn in range(128):
            first = 4 + 4 * (turn % 8) if turn % 2 else last - 5 - 4 * (turn % 8)
            yield {"op": "reserve", "code": first, "closed": True}
            yield ticket(f"move-{turn}", 3 * (first // 2) - shift, last)
            yield {"op": "reserve", "code": first, "closed": False}
        yield {"op": "read"}


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=24)
    options = parser.parse_args(arguments)
    if not 1 <= options.rounds <= 256:
        parser.error("--rounds must be between 1 and 256")
    for request in requests(options.rounds):
        sys.stdout.write(json.dumps(request, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
