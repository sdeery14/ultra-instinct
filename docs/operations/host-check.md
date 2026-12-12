# Host check

The commands the owner runs on the Raspberry Pi before Ultra Instinct is deployed there, and a template for recording the results. It settles three of the RFC's open uncertainties ([RFC v0.2](../rfc/Ultra-Instinct-RFC-v0.2.md), section 11): the Pi's capacity (U2), whether AI Briefing's export is there (U3), and whether ProjectBudget can be reached (U4). [ADR-001](../adr/001-runtime-and-storage.md) lists the same three as open.

The owner runs this. No coding agent accesses the Pi.

## Rules

- **Every command here only reads.** None installs, changes, restarts, deletes or writes a file. Run them as your normal user, without `sudo`.
- **Record measurements, not secrets.** The record goes into a public repository. Leave out host names, IP addresses, the addresses of private services, user names, tokens, and anything from a briefing, calendar or budget.
- Where a command takes a path or an address, it is written as a placeholder in capitals. Substitute it when you run the command; do not write the real value in the record.

## 1. Operating system, architecture and Docker

```sh
cat /etc/os-release
uname -srm
docker version --format 'client {{.Client.Version}}, server {{.Server.Version}}'
docker compose version
```

Record the distribution and version, the architecture (`aarch64` is expected), and the Docker and Compose versions.

## 2. Memory and CPU

Total and free memory, and the number of processors:

```sh
free -m
nproc
```

Load now, and what is using memory:

```sh
uptime
docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}'
ps -eo rss,comm --sort=-rss | head -n 10
```

A single reading says little. Take the readings above at three times on a normal day, with Home Assistant running:

1. While AI Briefing's morning jobs run. `systemctl list-timers --no-pager` shows when they are due.
2. Around midday.
3. In the evening.

For each time, record available memory (the `available` column of `free -m`, in MB) and the one-minute load average. Record the largest container's memory use once, as a figure, without naming anything private.

To watch a short period instead of one instant, this prints one line every five seconds for a minute and stores nothing:

```sh
vmstat 5 12
```

Note whether the `si` and `so` columns (swap in and out) stay at zero.

## 3. Storage

Decide where Ultra Instinct's data would live, then, for that directory (written here as `DATA_DIR`):

```sh
df -h DATA_DIR
findmnt -T DATA_DIR -o SOURCE,FSTYPE,OPTIONS
lsblk -d -o NAME,SIZE,ROTA,TRAN,MODEL
```

Record the storage medium (SD card, USB solid-state drive, or other), the file system, and the free space. Do not record the path if it contains a user name.

## 4. AI Briefing's export

For the directory AI Briefing exports to (written here as `EXPORT_DIR`):

```sh
ls -l EXPORT_DIR
stat -c '%y  %s bytes' EXPORT_DIR/latest.json
date
```

Record whether the directory exists, whether `latest.json` exists, and whether its modification time is today. Do not open the file or copy any of its content into the record.

## 5. ProjectBudget

ProjectBudget's health endpoint needs no token. From the Pi, with `ADDRESS` as wherever ProjectBudget runs:

```sh
curl -sS -m 5 -o /dev/null -w '%{http_code}\n' http://ADDRESS:8000/health
```

`200` means it answers. A timeout or "connection refused" means the Pi cannot reach it. Try the Pi itself (`127.0.0.1`) first, then the machine that runs ProjectBudget, if that is a different one.

Record whether it answers and the kind of address that worked: the Pi itself, another machine on the home network, or none. Do not record the address. Do not send a token; this check does not need one.

## 6. Time zone

```sh
timedatectl
date '+%Z %z'
```

Record the time zone name, and whether the system clock is synchronised. A run's local date is computed from the configured time zone (ADR-001, decision 5), so a host on UTC is fine as long as it is known.

## Record template

Copy this section into a new file, `docs/operations/host-record.md`, fill it in, and open a pull request with it (M0 issue 0.4).

```markdown
# Host record

- Date of the check:
- Checked by: the owner

| Item | Result |
|---|---|
| Operating system and version | |
| Architecture | |
| Docker version (client, server) | |
| Docker Compose version | |
| Total memory (MB) | |
| Processors | |
| Available memory, morning jobs running (MB) | |
| Available memory, midday (MB) | |
| Available memory, evening (MB) | |
| One-minute load average: morning, midday, evening | |
| Largest container's memory use (MB) | |
| Swap activity seen (yes or no) | |
| Storage medium for Ultra Instinct's data | |
| File system | |
| Free space there | |
| AI Briefing export directory exists (yes or no) | |
| `latest.json` exists and is from today (yes or no) | |
| ProjectBudget `/health` answers from the Pi (yes or no) | |
| Kind of address that answered (the Pi itself, another machine at home, none) | |
| Time zone the host reports | |
| System clock synchronised (yes or no) | |

## Notes

Anything unusual, in general terms. No host names, addresses, user names, credentials or personal content.
```
