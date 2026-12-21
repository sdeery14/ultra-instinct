# Deployment

How to install Ultra Instinct on a Linux host with Docker and systemd, schedule it, upgrade it, roll it back and stop it. Every step is done by hand, by the owner: nothing in this repository deploys anything, and no agent runs any of it. The decisions are in [ADR-001](../adr/001-runtime-and-storage.md) (decisions 2, 6 and 7). The pattern is ported from AI Briefing's deployment.

**Status:** the owner followed steps 1 to 7 on the Raspberry Pi on 2026-12-19, with the database on a second disk; the [host record](host-record.md) has the results. Later that day ProjectBudget was configured and Home Assistant was connected (step 9): it writes the calendar snapshot and has rendered the briefing, without sending it. Not yet tried there: a scheduled run (the first is on 2026-12-20), a sent email, the restore test and the off-device copy in step 8, moving the data directory, upgrading and rolling back.

Paths in this guide are examples. Substitute your own, and do not commit real ones.

What gets installed:

| What | Where on the host | From |
|---|---|---|
| The image | the host's Docker, as `localhost/ultra-instinct:<commit>` | built on the host from a checkout |
| The Compose project | `/etc/ultra-instinct/compose.yaml` | [`deploy/compose.yaml`](../../deploy/compose.yaml) |
| The environment file | `/etc/ultra-instinct/ultra-instinct.env` | [`deploy/ultra-instinct.env.example`](../../deploy/ultra-instinct.env.example) |
| Two services and two timers | `/etc/systemd/system/` | [`deploy/systemd/`](../../deploy/systemd) |
| Three directories of its own | data, export, snapshots | you create them |

Nothing stays running. Each job is one container that starts, does its work and is removed.

## 1. Before you start

1. **The host is recorded** in the [host record](host-record.md). Check what the steps below rely on:

   ```sh
   uname -m                  # aarch64 on a Pi
   docker --version
   docker compose version    # Compose v2
   flock --version
   timedatectl show -p Timezone --value
   ```

2. **The host's time zone is the one in `config/settings.yaml`** (`timezone`). The timers fire in the host's local time and the briefing's day is counted in the configured zone, so the two must agree.
3. **You know where the data goes.** Put the database on reliable storage when there is some: on the owner's host it is on a solid-state drive mounted at `/mnt/ssd`, and the paths in step 2 become that disk's. It can also start on a microSD card; [moving it](#moving-the-data-directory-to-another-disk) later is a copy and one changed line, and until then the nightly snapshot and an off-device copy matter more: read [backup and restore](backup-and-restore.md). When the database is on a disk that is mounted after boot, add the `RequiresMountsFor=` drop-in that section describes.
4. **You have read [the memory limit](#the-memory-limit-needs-the-memory-cgroup-controller)** below. It does not block M1.

## 2. Create the directories

The container runs as user id 10002, which need not exist on the host. It is not AI Briefing's id.

```sh
sudo mkdir -p /srv/ultra-instinct/data /srv/ultra-instinct/export /srv/ultra-instinct/snapshots
sudo mkdir -p /srv/ultra-instinct/calendar
sudo chown 10002:10002 /srv/ultra-instinct/data /srv/ultra-instinct/export /srv/ultra-instinct/snapshots
sudo chmod 700 /srv/ultra-instinct/data /srv/ultra-instinct/snapshots
sudo chmod 755 /srv/ultra-instinct/export /srv/ultra-instinct/calendar
```

| Directory | Ultra Instinct | Others | Notes |
|---|---|---|---|
| data | read-write | no access | The database: run records, decisions, hashes and costs. Mode 700. |
| export | read-write | Home Assistant mounts it **read-only** | One current briefing, `latest.json`, and an `archive/` of earlier ones. |
| snapshots | read-write (backup job only) | no access | Not inside the data directory; on another disk when there is one. |
| AI Briefing's export | **read-only** | AI Briefing writes it | Already exists. User id 10002 must be able to read it. |
| calendar snapshot | **read-only** | Home Assistant writes it | Owned by whichever user Home Assistant writes as; readable by id 10002. Empty until the Home System work is done. |

The two source directories must exist before a job starts, even if empty: Compose refuses a mount whose source is missing.

## 3. Build the image

The image is built on the host, from a checkout of this repository at the commit you are deploying. CI builds the same Dockerfile for `linux/arm64` on every pull request and every merge, so choose a commit on `main` whose "Image" check is green.

```sh
git clone https://github.com/sdeery14/ultra-instinct.git
cd ultra-instinct
git checkout <commit>
sudo docker build --tag "localhost/ultra-instinct:$(git rev-parse HEAD)" .
git rev-parse HEAD        # this is ULTRA_INSTINCT_IMAGE_TAG
```

The build downloads the two base images, pinned by digest, and the Python dependencies exactly as locked. It needs the network; a job does not, except to reach ProjectBudget and, from M2, the model provider.

No registry holds this image. The Compose file names it `localhost/ultra-instinct` and never pulls, so a job fails plainly if the tag in the environment file was not built on this host.

## 4. Install the Compose file and the environment file

From the same checkout:

```sh
sudo install -d -m 755 /etc/ultra-instinct
sudo install -m 644 deploy/compose.yaml /etc/ultra-instinct/compose.yaml
sudo install -m 600 -o root -g root deploy/ultra-instinct.env.example /etc/ultra-instinct/ultra-instinct.env
sudoedit /etc/ultra-instinct/ultra-instinct.env
```

Replace every `<placeholder>`:

| Variable | Value |
|---|---|
| `ULTRA_INSTINCT_IMAGE_TAG` | The full commit hash from step 3. Never `latest`. |
| `HOST_DATA_DIR`, `HOST_EXPORT_DIR`, `HOST_BACKUP_DIR` | The three directories from step 2, as absolute paths. |
| `HOST_AI_BRIEFING_EXPORT_DIR` | AI Briefing's export directory on this host. |
| `HOST_CALENDAR_SNAPSHOT_DIR` | The calendar snapshot directory from step 2. |

Three more are optional and may stay empty:

| Variable | Leave empty until |
|---|---|
| `ULTRA_INSTINCT_PROJECTBUDGET_URL`, `ULTRA_INSTINCT_PROJECTBUDGET_TOKEN` | ProjectBudget runs somewhere the container can reach. The address is the one the *container* uses: `127.0.0.1` there is the container itself, not the host. The token is ProjectBudget's read-only token. Set both or neither. |
| `ANTHROPIC_API_KEY` | Real data is switched on in `config/settings.yaml` (M2). M1 makes no model call. |

The file can hold credentials. Check it stays `-rw------- root root`:

```sh
sudo stat -c '%A %U %G' /etc/ultra-instinct/ultra-instinct.env
```

Anyone who can run `docker` on the host can read those values from a running job; that is true of any container given a secret.

The commands below are long, so define a shorthand for this shell session:

```sh
instinct() { sudo docker compose --file /etc/ultra-instinct/compose.yaml --env-file /etc/ultra-instinct/ultra-instinct.env "$@"; }
```

Check the file is complete. This prints nothing but `complete`; without `--quiet` it would print your values, **including any credential**:

```sh
instinct config --quiet && echo complete
instinct run --rm ultra-instinct --version
```

A missing required value is named in the error.

## 5. Check the host

```sh
instinct run --rm ultra-instinct doctor
```

One line per check: `ok`, `warn` or `fail`. It changes nothing and calls no model. When ProjectBudget is configured it makes the same two read-only requests a run makes.

Expect on a new installation:

- `ok` for `configuration`, `time zone`, `api key`, `data directory`, `database` (it "will be created by the first run") and `export directory`.
- `ai briefing`: `ok` after AI Briefing's morning export, `warn` (`stale` or `missing`) before it.
- `calendar`: `warn` (`missing`) until Home Assistant writes the snapshot.
- `projectbudget`: `warn` while it is not configured or not answering.

`doctor` exits 1 if any line is `fail`. A warning does not change its exit status.

## 6. The first run, by hand

```sh
instinct run --rm ultra-instinct run --cadence daily
echo "exit status: $?"
ls -l /srv/ultra-instinct/export
instinct run --rm ultra-instinct doctor
```

The run creates the database, writes JSON log lines, and ends with `run_completed`. In M1 it makes no model call and costs nothing.

| Exit status | Meaning |
|---|---|
| 0 | A briefing was written (`ready` or `empty`), or the day was already complete. |
| 3 | A **degraded** briefing was written: a source was missing, and the briefing says which. Expected until the calendar snapshot and ProjectBudget are in place. |
| 1 | The run failed or could not start. Nothing was written. The next run that day tries again. |

Running it again the same day does nothing: one line, `run_already_completed`. A completed day is not redone, even if a source that was missing has since appeared.

## 7. Install and enable the timers

```sh
sudo install -m 644 deploy/systemd/ultra-instinct-*.service deploy/systemd/ultra-instinct-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/ultra-instinct-*.service /etc/systemd/system/ultra-instinct-*.timer
sudo systemctl enable --now ultra-instinct-run.timer ultra-instinct-backup.timer
systemctl list-timers 'ultra-instinct-*'
```

| Timer | When (host local time) | What it runs |
|---|---|---|
| `ultra-instinct-run.timer` | 06:50, and again at 06:55 | `ultra-instinct-run.service`: `run --cadence daily` |
| `ultra-instinct-backup.timer` | 03:40 | `ultra-instinct-backup.service`: `backup` into the snapshot directory |

### Why 06:50

The order each morning is: AI Briefing's export, the calendar snapshot, Ultra Instinct's run, the email (ADR-001 decision 6).

| Time | What |
|---|---|
| 06:15, 06:30, 06:45 | AI Briefing's morning run and its two repeats. The host record saw its file written at 06:26. |
| before 06:50 | Home Assistant writes the calendar snapshot (the Home System work, issue 1.19). |
| **06:50** | Ultra Instinct's run. In M1 it takes seconds. |
| 06:55 | The repeat. It does nothing when the day is complete, and runs the day again when the 06:50 run failed. |
| 07:00 | Home Assistant sends the email, and uses the integrated briefing only if its date is today. |

Things to know about this choice:

- **A run that starts before a source is ready completes the day as degraded**, and the repeat does not redo it. That is why the run is as late as it safely can be, and not earlier with more repeats.
- **If AI Briefing's 06:15 run fails**, its 06:45 repeat may still be working at 06:50. Ultra Instinct then writes a degraded briefing without the AI section.
- **Ten minutes is enough for M1.** M2 adds screening and a model call; measure the run then, and move the times if it needs longer.
- **The times are yours to move.** To change them without editing the installed file, use a drop-in: `sudo systemctl edit ultra-instinct-run.timer`, then an empty `OnCalendar=` line to clear the list followed by your own. AI Briefing's timers and the email's time are changed in their own repositories.
- **A late run still writes today's file.** If it arrives after the email has gone, it is simply not used. Past days are never back-filled.

### Locks and missed runs

**Jobs never overlap.** Each unit takes a host lock, `/run/lock/ultra-instinct.lock`, before it starts a container. The run waits up to 5 minutes for a snapshot in progress and the snapshot waits up to 15 minutes for a run; a job that never gets the lock fails with exit 75, and the failure shows. The application takes no lock of its own, so do not start a job by hand while a timer's job is running.

**Missed runs.** The timers are persistent: if the host was off at the scheduled time, each job runs once at the next boot.

**A degraded briefing is not a failed unit.** The run's unit counts exit 3 as success. Read the briefing's status with `doctor`, not from the unit's state.

### Reading the journal

```sh
journalctl -u ultra-instinct-run.service --since today
systemctl list-units --failed 'ultra-instinct-*'
instinct run --rm ultra-instinct doctor
```

The log lines hold identifiers, hashes, counts and reason codes, and never item text. To start a job now: `sudo systemctl start ultra-instinct-run.service`.

## 8. Backup and the restore test

The backup timer writes a snapshot each night and keeps the newest 14. That is on the same machine, so it is not yet a backup, even when the snapshots are on a different disk from the database. Following [backup and restore](backup-and-restore.md):

1. **Copy snapshots off the device.** The container is given no credentials for a destination. A drop-in keeps your own command out of the repository's unit file:

   ```sh
   sudo systemctl edit ultra-instinct-backup.service
   ```

   ```ini
   [Service]
   ExecStartPost=/usr/local/bin/ultra-instinct-offsite
   ```

   where the script is yours. If it fails, the unit fails and shows in `systemctl list-units --failed`.

2. **Do the restore test** the backup guide describes before the seven-day run is relied on.

## 9. Connect Home Assistant

Home Assistant's side is in two guides: [writing the calendar snapshot](../integration/calendar-snapshot-producer.md) and [reading the integrated briefing](../integration/integrated-briefing-consumer.md). It mounts the export directory read-only. That work is in the Home System repository, not this one.

## The memory limit needs the memory cgroup controller

The Compose file limits each job to 512 MB, one CPU and 128 processes. Docker ignores a container's memory limit when the kernel's memory cgroup controller is switched off, as it was on the owner's host until 2026-12-19. That applies to every container on a host, not only this one.

- **On the owner's host it is enabled**, and the limit is enforced (host record).
- **To enable it** on Raspberry Pi OS, add `cgroup_enable=memory cgroup_memory=1` to the single line in `/boot/firmware/cmdline.txt` and restart the host. It is a change to the host's boot configuration, so it is the owner's to make. Do it before M2, which loads a classifier.
- **To check:** `docker info 2>&1 | grep -i 'memory limit'` prints a warning while the limit is unsupported and nothing once it works.

The CPU and process limits do not depend on that controller.

## Moving the data directory to another disk

The database's location is one line in the environment file, so moving it is a copy and an edit. The same steps move the snapshot directory.

1. Stop the timers and wait for any running job:

   ```sh
   sudo systemctl stop 'ultra-instinct-*.timer'
   systemctl is-active 'ultra-instinct-*.service'    # expect: inactive
   ```

2. Take a snapshot first, and note its name: `sudo systemctl start ultra-instinct-backup.service`.
3. Mount the new disk so that it is mounted again at boot (an `/etc/fstab` entry by UUID), and create the directory with the same owner and mode:

   ```sh
   sudo mkdir -p /mnt/ssd/ultra-instinct/data
   sudo chown 10002:10002 /mnt/ssd/ultra-instinct/data
   sudo chmod 700 /mnt/ssd/ultra-instinct/data
   ```

4. Copy everything in the old directory, including any `-wal` and `-shm` files beside the database. No job is running, so the copy is consistent:

   ```sh
   sudo cp -a /srv/ultra-instinct/data/. /mnt/ssd/ultra-instinct/data/
   ```

5. Change `HOST_DATA_DIR` in `/etc/ultra-instinct/ultra-instinct.env` to the new path.
6. Check, then start the timers:

   ```sh
   instinct run --rm ultra-instinct doctor       # database: ok, and `last run` as before
   sudo systemctl start ultra-instinct-run.timer ultra-instinct-backup.timer
   ```

7. Keep the old directory until a scheduled run has completed on the new one, then delete it.

If the new disk is not mounted when a job starts, the job finds an empty directory at that path, or none. Mount it by `/etc/fstab` so it is there before Docker starts, and add a drop-in to both services so that a job fails when the disk is missing:

```sh
for u in run backup; do
  sudo mkdir -p /etc/systemd/system/ultra-instinct-$u.service.d
  printf '[Unit]\nRequiresMountsFor=/mnt/ssd\n' | sudo tee /etc/systemd/system/ultra-instinct-$u.service.d/ssd.conf >/dev/null
done
sudo systemctl daemon-reload
```

The owner's host has this drop-in.

## Upgrading to a new commit

1. Read what changed between the two commits, in particular anything under `migrations/`, `config/` and `deploy/`.
2. Take a snapshot first, and note its name: `sudo systemctl start ultra-instinct-backup.service`.
3. Stop the timers, as above.
4. Build the new image (step 3), and change `ULTRA_INSTINCT_IMAGE_TAG` to the new commit. Note the old one; its image is still on the host.
5. If `deploy/compose.yaml` or the units changed, install the new ones as in steps 4 and 7, then `sudo systemctl daemon-reload`.
6. `instinct run --rm ultra-instinct doctor`. A `database` line that warns "behind" is expected after a schema change: the next run migrates it.
7. Start the timers.

## Rolling back

1. Stop the timers.
2. Put the previous commit back in `ULTRA_INSTINCT_IMAGE_TAG`, and reinstall the previous Compose file and units if you changed them.
3. Run `instinct run --rm ultra-instinct doctor`.
   - **`database` is `ok`:** no run migrated the database. Start the timers; you are done.
   - **`database` fails with a revision "this version does not know":** a run with the newer image migrated the database, and the previous image cannot use it. There is no downgrade command. Restore the snapshot you took before upgrading, following "Restore" in the backup guide.
4. Start the timers.

## Stopping everything

```sh
sudo systemctl disable --now ultra-instinct-run.timer ultra-instinct-backup.timer
systemctl is-active 'ultra-instinct-*.service'
```

Nothing else is running once the services are inactive. The export file stays where it is; Home Assistant leaves the integrated briefing out once the file is stale. To remove the installation, delete the four unit files and `/etc/ultra-instinct`, run `sudo systemctl daemon-reload` and `sudo docker network rm ultra-instinct_default`, and remove the images with `sudo docker image rm`. The data, export and snapshot directories are yours to keep or delete.

## If something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| `flock: failed to get lock`, the unit failed with 75 | Another job held the lock for the whole wait | `sudo docker ps --filter name=ultra-instinct`; wait for it, then `sudo systemctl start` the unit |
| `ultra-instinct run: cannot start: …`, exit 1 | A setting, the export directory or the database is wrong | Run `doctor`; it names the check |
| Exit 3 every day | A source is missing every day | `doctor` says which, and why |
| `pull access denied` or `No such image` | The tag in the environment file was not built on this host | Step 3 |
| A required-variable error from Compose | The environment file is incomplete | Step 4 |
| `bind source path does not exist` | A directory in the environment file is missing | Step 2 |
| Permission denied on `/data`, `/export` or `/backup` | The directory is not owned by id 10002 | Step 2 |
| A job is killed with exit 137 | It reached the memory limit, on a host that enforces it | Tell the maintainer; do not raise the limit without measuring |

## Network access

- **No inbound connection.** The project publishes no port.
- **The run reaches ProjectBudget** at the address you configure, and nothing else in M1. From M2 it also reaches the model provider's API over HTTPS.
- **The backup job has no network at all.**
- The jobs use the project's own bridge network, `ultra-instinct_default`, not the host's network and not another stack's.

## What this guide does not do

- It does not install anything for you, and no agent or CI job has run any of it on your host.
- It does not deploy ProjectBudget, change AI Briefing's timers, or make the Home System changes.
- It does not set up the off-device copy.
- It does not send alerts. A failed unit shows in `systemctl list-units --failed` and in the journal, and `doctor` reports a failed run, a degraded briefing and a missing source.
