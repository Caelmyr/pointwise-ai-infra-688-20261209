"""Read and write the instrument's portable session record."""

import hashlib
import json
import os
from pathlib import Path
import tempfile

from aperture.exposures import ProtocolError, object_with

FORMAT = "aperture-session-1"
MAX_ARCHIVE_BYTES = 16 * 1024 * 1024


def serialize(data):
    return json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(record):
    return hashlib.sha256(serialize(record).encode("ascii")).hexdigest()


def write_archive(path, snapshot):
    record = {"format": FORMAT, "state": snapshot}
    envelope = {"record": record, "sha256": digest(record)}
    data = (serialize(envelope) + "\n").encode("ascii")
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ProtocolError("archive", "instrument record is too large")
    path = Path(path)
    partial = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", prefix=f".{path.name}.", dir=path.parent,
                                         delete=False) as stream:
            partial = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        partial.replace(path)
    except OSError as error:
        raise ProtocolError("archive", f"could not write archive: {error.strerror}") from error
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)
    return envelope["sha256"]


def read_archive(path):
    try:
        with Path(path).open("rb") as stream:
            binary = stream.read(MAX_ARCHIVE_BYTES + 1)
        if len(binary) > MAX_ARCHIVE_BYTES:
            raise ProtocolError("archive", "saved instrument record is too large")
        data = json.loads(binary)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ProtocolError("archive", "could not read instrument archive") from error
    envelope = object_with(data, ("record", "sha256"))
    record = object_with(envelope["record"], ("format", "state"))
    if record["format"] != FORMAT:
        raise ProtocolError("archive", "unknown instrument archive version")
    try:
        valid = digest(record) == envelope["sha256"]
    except (ValueError, RecursionError) as error:
        raise ProtocolError("archive", "invalid instrument archive values") from error
    if not valid:
        raise ProtocolError("archive", "instrument archive checksum differs")
    return record["state"]
