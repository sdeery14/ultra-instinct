"""The ``ultra-instinct`` command (ADR-001, decision 1).

``run`` produces the day's briefing, ``doctor`` checks the host, and ``backup`` writes a
snapshot of the database.

``run`` exits 0 when the briefing is ready or empty, or when today's run had already
completed; 3 when a degraded briefing was written; and 1 when no briefing could be
written. Its log is JSON lines on standard output.

``doctor`` prints one line per check and exits 1 if any check fails. A warning does not
change its exit status.
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

from ultra_instinct import __version__

FAILED = 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ultra-instinct",
        description="An always-on AI agent for one owner. First release: a daily briefing.",
    )
    parser.add_argument("--version", action="version", version=f"ultra-instinct {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command", required=True)
    run = commands.add_parser(
        "run",
        help="produce the briefing for one cadence",
        description=(
            "Produce today's briefing and write it to the directory named by "
            "ULTRA_INSTINCT_EXPORT. A day that has already completed is not run again. "
            "Exit status: 0 ready, empty or already done; 3 degraded; 1 failed."
        ),
    )
    run.add_argument("--cadence", choices=["daily"], required=True, help="daily is the only one")
    commands.add_parser(
        "doctor",
        help="check the host and configuration",
        description=(
            "Check the configuration, the database, the directories, each source, the "
            "last run and the month's spend. One line per check: ok, warn or fail. "
            "Exit status 1 if any check fails. Changes nothing and calls no model."
        ),
    )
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


def _doctor() -> int:
    from ultra_instinct import doctor

    checks = doctor.run_checks()
    sys.stdout.write(doctor.render(checks))
    return FAILED if doctor.worst(checks) == doctor.FAIL else 0


def _run() -> int:
    from sqlalchemy.exc import SQLAlchemyError

    from ultra_instinct import run
    from ultra_instinct.briefing import export
    from ultra_instinct.model.client import sdk_client
    from ultra_instinct.settings import SettingsError, load_settings
    from ultra_instinct.sources import ai_briefing, calendar_snapshot, projectbudget
    from ultra_instinct.storage import database

    log = run.json_log(sys.stdout)
    engine = None
    try:
        try:
            settings = load_settings()
            export_directory = export.export_directory()
            path = database.database_path()
            # A new host has no data directory yet; SQLite creates the file, not the folder.
            path.parent.mkdir(parents=True, exist_ok=True)
            engine = database.create_database_engine(path)
            before = database.current_revision(engine)
            database.upgrade(engine)
            after = database.current_revision(engine)
            if before != after:
                log("database_migrated", revision_before=before, revision_after=after)
        except (SettingsError, export.ExportError, database.StorageError) as error:
            # These messages name a setting or a file and never quote a value.
            sys.stderr.write(f"ultra-instinct run: cannot start: {error}\n")
            return FAILED
        except (OSError, SQLAlchemyError) as error:
            sys.stderr.write(f"ultra-instinct run: cannot start: {type(error).__name__}\n")
            return FAILED
        url, token = projectbudget.configuration()
        outcome = run.run_daily(
            engine=engine,
            settings=settings,
            sources=run.Sources(
                ai_briefing_directory=ai_briefing.export_directory(),
                calendar_directory=calendar_snapshot.snapshot_directory(),
                projectbudget_url=url,
                projectbudget_token=token,
            ),
            export_directory=export_directory,
            log=log,
            # No screening arm is selected until M2 (RFC section 7.4), so there is no
            # screener to give. With the real-data setting on and no screener, nothing is
            # synthesised.
            screener=None,
            sdk=lambda: sdk_client(settings),
        )
        return outcome.exit_status
    finally:
        if engine is not None:
            engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "backup":
        return _backup()
    if args.command == "run":
        return _run()
    return _doctor()


if __name__ == "__main__":
    sys.exit(main())
