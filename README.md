# Aperture Tune

An offline light-response calibration bench. Run from the project root with Python 3.11.

```sh
python3 -B -m aperture < sample_data/split.jsonl
python3 -B -m aperture --save bench.archive < sample_data/save.jsonl
python3 -B -m aperture --archive bench.archive < sample_data/open.jsonl
python3 -B -m unittest discover -s tests -v
python3 -B sample_data/generate.py --rounds 24 > shift.jsonl
python3 -B -m aperture < shift.jsonl > receipts.jsonl
```

[Operator protocol](docs/PROTOCOL.md) documents requests and receipts. [Calibration and ticket measurements](docs/MODEL.md) defines the physical quantities represented by this simulated bench.
