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

## What this settles

| RFC uncertainty | Result |
|---|---|
| U2, Pi capacity | Enough for the M1 run on this reading. The classifier's memory and time are measured in M2. Notes 1 and 2 are open |
| U3, AI Briefing deployment | Settled: deployed and producing a current `latest.json` |
| U4, ProjectBudget reachability | Not reachable. The owner will deploy it on this host before it is integrated |
