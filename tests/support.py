import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent


def request(op, **fields):
    return {"op": op, **fields}


def call(commands, *arguments):
    body = "".join(json.dumps(row) + "\n" for row in commands)
    process = subprocess.run(
        [sys.executable, "-B", "-m", "aperture", *map(str, arguments)],
        cwd=ROOT,
        input=body,
        text=True,
        capture_output=True,
        check=False,
    )
    return process, [json.loads(line) for line in process.stdout.splitlines()]


def station(portion=9, last=4, home=1):
    return [
        request("bench", bench="panels", last=last, home=home),
        request("start", round="zero", portion=portion),
    ]


def ramp():
    return station() + [request("observe", rows=[[0, 0, 1], [4, 8, 1]]), request("fit")]


def tune(name, lower, upper, target, travel):
    return request("tune", ticket=name, lower=lower, upper=upper, target=target, travel=travel)
