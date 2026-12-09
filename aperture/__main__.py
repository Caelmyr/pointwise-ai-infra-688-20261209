"""Command-line entry point for the aperture teaching bench."""

import argparse
import sys

from aperture.exposures import ProtocolError
from aperture.station import Terminal


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", help="open a saved instrument record before processing requests")
    parser.add_argument("--save", help="path for records issued by the save operator")
    args = parser.parse_args(arguments)
    try:
        terminal = Terminal(args.archive, args.save)
    except (ProtocolError, TypeError, ValueError) as error:
        print(f"archive: {error}", file=sys.stderr)
        return 2
    terminal.stream(sys.stdin, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
