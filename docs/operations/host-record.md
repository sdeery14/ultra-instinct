# Host record

- Date of the check: 2026-12-12
- Checked by: the owner, using the read-only commands in [`host-check.md`](host-check.md). No coding agent accessed the host; the owner ran the commands and supplied the output.

| Item | Result |
|---|---|
| Operating system and version | Debian GNU/Linux 13 (trixie), kernel 6.12 |
| Architecture | `aarch64` |
| Docker version (client, server) | 29.4.1, 29.4.1 |
| Docker Compose version | 5.1.3 |
| Total memory (MB) | 7820 |
| Processors | 4 |
| Available memory, morning jobs running (MB) | Not taken |
| Available memory, mid-morning (MB) | 4282, at 10:09 |
| Available memory, evening (MB) | Not taken |
| One-minute load average | 0.07 at 10:09; other times not taken |
| Largest container's memory use (MB) | Not reported by Docker (see note 2). The largest single process used 751 MB |
| Swap activity seen (yes or no) | No. 2 GB of compressed-memory swap is configured and none was in use |
| Storage medium for Ultra Instinct's data | Not chosen. The only disk present is the boot microSD card, 29.7 GB (see note 1) |
| File system | ext4 |
| Free space there | 9.4 GB free of 29 GB on the root file system (66% used) |
| AI Briefing export directory exists (yes or no) | Yes, at the default location in AI Briefing's deployment guide |
| `latest.json` exists and is from today (yes or no) | Yes; written at 06:26 on the day of the check |
| ProjectBudget `/health` answers from the Pi (yes or no) | No |
| Kind of address that answered (the Pi itself, another machine at home, none) | None. ProjectBudget is not deployed on this host (owner decision on issue #6) |
| Time zone the host reports | America/New_York (UTC-5 on the day of the check) |
| System clock synchronised (yes or no) | Yes |

Other facts: nine containers were running, and three AI Briefing timers are installed.

## Notes

1. **Everything is on the microSD card.** No other disk is attached. AI Briefing's data and export directories are on the card's root partition. ADR-001 ports AI Briefing's storage pattern, and AI Briefing's own deployment guide asks for a data directory that is not on the boot microSD. Where Ultra Instinct's database lives, and whether a second disk is added, is the owner's decision before the M1 deployment.
2. **Container memory limits are not enforced on this host.** The kernel's memory cgroup controller is not enabled, and Docker reports that it has no memory limit support. A container's memory limit (512 MB is ADR-001's starting assumption) is therefore ignored, for Ultra Instinct and for the containers already running. Enabling it is a change to the host's boot configuration and a restart, which is the owner's to make.
3. **Capacity is not a constraint** on this reading: more than half the memory was available and the host was idle. Only one reading was taken, in mid-morning, after AI Briefing's jobs had finished. A reading while those jobs run has not been taken.

## Changes on 2026-12-19

The table and notes above are the reading of 2026-12-12 and are kept as taken. On 2026-12-19 the owner changed the host and installed Ultra Instinct. As before, no coding agent accessed the host: the owner ran every command and supplied the output.

| Item | Result on 2026-12-19 |
|---|---|
| Second disk | A 512 GB SATA solid-state drive in a USB 3 enclosure: one ext4 partition, 445 GB free, mounted at boot from `/etc/fstab` by UUID with `nofail`. It still boots from the microSD card |
| USB link and driver | 5000 Mbit/s, `uas` |
| Write test | 1 GB written and synced at 248 MB/s; no USB errors in the kernel log |
| Power | `throttled=0x0` with the drive attached |
| Memory cgroup controller | Enabled (`cgroup_enable=memory cgroup_memory=1` on the kernel command line). Docker no longer prints the memory limit warning |
| After a restart | The drive mounted itself, the controller stayed enabled and the timers kept their schedule |
| AI Briefing's database | Moved to the solid-state drive. Its export and snapshot directories stay on the microSD card |
| Ultra Instinct's database | On the solid-state drive |
| Ultra Instinct's export, snapshot and calendar directories | On the microSD card, so snapshots are on a different disk from the database |
| ProjectBudget `/health` answers from the Pi | Yes (200), from a container published on the host's loopback address only |

What this changes in the notes:

1. **Note 1 is resolved.** Both databases are on the solid-state drive. Each AI Briefing and Ultra Instinct service has a `RequiresMountsFor=` drop-in for the drive's mount point, so a job fails when the drive is missing and does not write to an empty directory on the card.
2. **Note 2 is resolved.** Container memory limits are enforced.
3. **Note 3 stands.** No further memory readings were taken.

Ultra Instinct was installed from commit `e0ec103` following the [deployment guide](deployment.md):

- `doctor` reported no failure, and warnings only for the calendar snapshot (not written yet) and ProjectBudget (not configured).
- The first run read 15 AI Briefing items, made no model call, and wrote a `degraded` briefing with exit status 3, because two sources were unavailable. It took under a second.
- A second run the same day did nothing.
- The snapshot unit, started through systemd, wrote one snapshot.
- The timers are enabled: the snapshot at 03:40 and the run at 06:50 and 06:55. The first scheduled run is on 2026-12-20.

Still open on the host:

- **ProjectBudget cannot be reached from a container.** It listens on the host's loopback address, which inside a container is the container itself. Until its address is published somewhere a container can reach, and a read-only token is configured, the purchases section says the source is unavailable.
- **The calendar snapshot and the email** wait for the Home System changes (issue #33).
- **The restore test and an off-device copy** of the snapshots have not been done.

## What this settles

| RFC uncertainty | Result |
|---|---|
| U2, Pi capacity | Enough for the M1 run on this reading. The classifier's memory and time are measured in M2. Notes 1 and 2 were resolved on 2026-12-19 |
| U3, AI Briefing deployment | Settled: deployed and producing a current `latest.json` |
| U4, ProjectBudget reachability | Deployed on this host on 2026-12-19 and answering there, but not yet reachable from a container (see above) |
