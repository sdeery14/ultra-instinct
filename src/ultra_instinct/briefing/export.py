"""Writing the briefing where Home Assistant picks it up (ADR-003 decision 2). Ported from
AI Briefing's ``briefings/export.py``.

The export directory holds one current file, ``latest.json``, and an ``archive`` of every
briefing exported, each under its own briefing identifier. A consumer reads the current
file and never sees a half-written one: the content goes to a temporary file in the same
directory, which is then renamed over the target in one step.

Nothing is written unless the document satisfies the ``integrated_briefing.v1`` contract.
One that does not is refused, and the previous current file stays as it was.

Unlike the original, a refusal says only where the document fails and which rule it
breaks, never the offending value: the value is item text, and errors go to logs.
"""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ultra_instinct.contracts import contract_validator, load_schema

LATEST = "latest.json"
ARCHIVE = "archive"
EXPORT_ENV = "ULTRA_INSTINCT_EXPORT"
SCHEMA_VERSION = "integrated_briefing.v1"
_FILE_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class ExportError(RuntimeError):
    """The briefing was not exported. Nothing was written. The message holds no item text."""


@dataclass(frozen=True)
class Exported:
    latest: Path
    archived: Path


def export_directory(explicit: str | os.PathLike[str] | None = None) -> Path:
    """Where the briefing is written: the argument, else ``ULTRA_INSTINCT_EXPORT``.

    A deployment fact, so it comes from the environment and not from ``config/``.
    """
    chosen = explicit or os.environ.get(EXPORT_ENV)
    if not chosen:
        raise ExportError(f"no export directory is set: {EXPORT_ENV} is empty or missing")
    return Path(chosen)


def file_bytes(document: dict[str, Any]) -> bytes:
    """A briefing as the bytes of its file. The same briefing gives the same bytes."""
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def problems(document: Any) -> list[str]:
    """Where a document fails the contract, as ``place: rule`` and nothing more."""
    try:
        schema = load_schema(SCHEMA_VERSION)
    except (OSError, ValueError) as error:
        raise ExportError(f"the {SCHEMA_VERSION} contract could not be read") from error
    return sorted(
        f"{'/'.join(str(part) for part in error.absolute_path) or '(document)'}: {error.validator}"
        for error in contract_validator(schema).iter_errors(document)
    )


def export(document: dict[str, Any], directory: Path) -> Exported:
    """Validate a briefing and write it as the current file and as its archive copy.

    Exporting the same briefing again rewrites both files with the same bytes, so there
    is still one current file and one archive file for it.
    """
    found = problems(document)
    if found:
        more = f" and {len(found) - 5} more" if len(found) > 5 else ""
        raise ExportError("the briefing is not valid: " + "; ".join(found[:5]) + more)
    briefing_id = str(document["briefing_id"])
    if not _FILE_SAFE.fullmatch(briefing_id):
        raise ExportError("the briefing's identifier cannot be used as a file name")
    data = file_bytes(document)
    archive = directory / ARCHIVE
    archived = archive / f"{briefing_id}.json"
    latest = directory / LATEST
    try:
        archive.mkdir(parents=True, exist_ok=True)
        # The archive first: if the second write fails, the current file is still the
        # previous briefing, whole.
        _write_atomically(archived, data)
        _write_atomically(latest, data)
    except OSError as error:
        raise ExportError(f"the briefing could not be written: {type(error).__name__}") from error
    return Exported(latest=latest, archived=archived)


def _write_atomically(path: Path, data: bytes) -> None:
    """Write beside the target, then rename over it. A reader sees the old file or the
    new one, never part of either."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(temporary, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
