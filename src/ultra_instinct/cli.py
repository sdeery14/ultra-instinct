"""The ``ultra-instinct`` command (ADR-001, decision 1).

``backup`` works. ``run`` and ``doctor`` exist so that later issues have somewhere to put
their work, and until then each says it is not implemented and exits non-zero.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

from ultra_instinct import __version__

FAILED = 1
NOT_IMPLEMENTED = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ultra-instinct",
        description="An always-on AI agent for one owner. First release: a daily briefing.",
    )
    parser.add_argument("--version", action="version", version=f"ultra-instinct {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command", required=True)
    commands.add_parser("run", help="produce the briefing for one cadence (not implemented yet)")
    commands.add_parser("doctor", help="check the host and configuration (not implemented yet)")
    commands.add_parser(
        "backup",
        help="write a checked snapshot of the database and remove the oldest ones",
        description=(
            "Write a consistent snapshot of the database into the directory named by "
            "ULTRA_INSTINCT_BACKUP, then remove all but the newest snapshots. The database "
            "is the one named by ULTRA_INSTINCT_DATABASE. Safe to run while a run is writing."
        ),
    )
    return parser


def _backup() -> int:
    from ultra_instinct.storage import backup
    from ultra_instinct.storage.database import database_path

    try:
        directory = backup.backup_directory()
        cleared = backup.clear_abandoned(directory)
        made = backup.snapshot(database_path(), directory, now=datetime.now(UTC))
        removed = backup.prune(directory)
    except (backup.BackupError, OSError) as error:
        reason = str(error) if isinstance(error, backup.BackupError) else type(error).__name__
        sys.stderr.write(f"ultra-instinct backup: failed: {reason}\n")
        return FAILED
    sys.stdout.write(
        f"snapshot: {made.path.name}\n"
        f"size: {made.size} bytes\n"
        f"sha256: {made.sha256}\n"
        f"schema revision: {made.revision}\n"
        f"older snapshots removed: {len(removed)}\n"
        f"abandoned working files removed: {len(cleared)}\n"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "backup":
        return _backup()
    sys.stderr.write(f"ultra-instinct {args.command}: not implemented yet\n")
    return NOT_IMPLEMENTED


if __name__ == "__main__":
    sys.exit(main())
