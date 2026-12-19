# Backup and restore

How the database is backed up, and how to restore it. The decision is [ADR-001](../adr/001-runtime-and-storage.md), decision 8: the pattern is ported from AI Briefing.

**Status:** the `backup` command exists and is tested. A nightly timer for it is in `deploy/systemd/`; installing it is a step in the [deployment guide](deployment.md). The steps below have been run only in the test suite, on synthetic data, not on the Pi.

## What a snapshot is

`ultra-instinct backup` writes one file into the snapshot directory:

```text
ultra_instinct-20261214T081530Z.sqlite3
```

- **It is a whole, consistent database.** It is made with SQLite's own online backup, so it is safe to run while a briefing run is writing. Anything a run has not committed is not in the snapshot.
- **It is checked before it appears.** The copy is written under a temporary name, checked (integrity, foreign keys, schema revision), and only then renamed. The directory never holds a partial snapshot.
- **It is one file.** There is no `-wal` or `-shm` file to copy with it.
- **The name is the time it was taken, in UTC.**

The command prints the file name, its size, its SHA-256 and its schema revision. It exits 0 when the snapshot was written and 1 when it was not; on failure nothing is left behind.

## Configuration

Both are deployment facts, so they are environment variables and not in `config/`.

| Variable | Meaning |
|---|---|
| `ULTRA_INSTINCT_DATABASE` | The database file. Defaults to `data/ultra_instinct.sqlite3`. |
| `ULTRA_INSTINCT_BACKUP` | The snapshot directory. No default: without it the command fails. |

The snapshot directory must not be the database's own directory; the command refuses that. Use a directory that holds nothing but this database's snapshots, and do not run two backups at once.

## What is kept

The newest **14** snapshots are kept. After writing a snapshot, the command removes older ones.

- Only files named exactly `ultra_instinct-<time>.sqlite3` are ever removed. Anything else in the directory is left alone, including a copy you renamed or encrypted.
- The number is fixed in code (`KEEP` in `src/ultra_instinct/storage/backup.py`). With one backup a day it is two weeks.

## What a snapshot holds, and where to keep it

The database holds run records: identifiers, hashes, counts, times, costs and decisions. It holds no item text and no credentials (ADR-002). It is still a record of your days, so treat a snapshot as private: do not commit it, and do not put it anywhere public.

**A snapshot on the same disk does not protect against losing the disk.** While the data lives on the Pi's SD card this matters most. Copy snapshots to another device, and encrypt them if that device is not yours alone. How that copy is made is not decided here.

## Restore

Restoring is a procedure, not a command, on purpose: nothing in `ultra-instinct` ever overwrites the live database.

1. **Stop the timer** so no run starts part-way through.
2. **Choose a snapshot** and, if you keep the printed SHA-256 values, compare:

   ```sh
   sha256sum ultra_instinct-20261214T081530Z.sqlite3
   ```

3. **Put it in an empty data directory** under the database's file name. If you are replacing a damaged database, move the old directory aside first. Do not copy over it, and do not leave old `-wal` or `-shm` files beside the restored file: SQLite would try to apply them to it.

   ```sh
   mv data data-damaged
   mkdir data
   cp ultra_instinct-20261214T081530Z.sqlite3 data/ultra_instinct.sqlite3
   ```

4. **Bring the schema up to date.** A snapshot taken before an upgrade is at an older schema revision, which the `backup` command printed when it made it. The migrations in `migrations/` bring it to the current one. There is no command for this step yet: the `run` command (issue 1.15) is where migrating is to be wired in. A snapshot taken by the version you are running needs nothing.
5. **Check it** with `ultra-instinct doctor`.
6. **Start the timer again.**

What to expect afterwards:

- A day whose run had completed before the snapshot is not run again.
- A day that ran after the snapshot is not on record, so the next run for that day runs it again. The briefing file for that day is simply written again.
- A run that was in progress when the snapshot was taken is on record as interrupted, and the next run takes it over.
- Model calls made after the snapshot are not on record, so the month's recorded spend is lower than what was really spent. The provider's own usage page is the true figure.

## What the tests show

`tests/storage/test_backup.py`, all on synthetic data in a temporary directory:

- A snapshot taken while a write transaction is open is whole and holds only committed rows.
- A snapshot copied into an empty directory opens as the application's database, and the ledger read from it equals the ledger that was backed up.
- Snapshots beyond the limit are removed, oldest first, and no other file is.
- A missing database, the database's own directory, a file that is not a database, and a damaged snapshot are each refused.
