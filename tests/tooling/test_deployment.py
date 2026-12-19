"""The image, the Compose project, the systemd units and the example environment file
(M1 issue 1.18). Ported from AI Briefing's ``tests/tooling/test_deployment.py``.

These read the files as text and data. Nothing is built and nothing is started; the image
is built and run in the "Image" workflow. What they hold in place is ADR-001 decisions 2
and 7: each job runs read-only, without capabilities, as a non-root user, with limits, no
Docker socket and no host networking; the mounts are the ones the ADR names, in the modes
it names; and no host path, image tag or credential lives in the repository.
"""

import configparser
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"
COMPOSE_TEXT = (DEPLOY / "compose.yaml").read_text(encoding="utf-8")
COMPOSE: dict[str, Any] = yaml.safe_load(COMPOSE_TEXT)
SERVICES: dict[str, dict[str, Any]] = COMPOSE["services"]
EXAMPLE = (DEPLOY / "ultra-instinct.env.example").read_text(encoding="utf-8")
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
WORKFLOW_TEXT = (ROOT / ".github" / "workflows" / "image.yml").read_text(encoding="utf-8")
GUIDE = (ROOT / "docs" / "operations" / "deployment.md").read_text(encoding="utf-8")
UNITS = sorted((DEPLOY / "systemd").iterdir())
JOBS = ("backup", "run")
USER = "10002:10002"

# Where each mount comes from and how it is mounted: (variable, target, read-only).
MOUNTS = {
    "ultra-instinct": {
        ("HOST_DATA_DIR", "/data", False),
        ("HOST_EXPORT_DIR", "/export", False),
        ("HOST_AI_BRIEFING_EXPORT_DIR", "/sources/ai-briefing", True),
        ("HOST_CALENDAR_SNAPSHOT_DIR", "/sources/calendar", True),
    },
    "backup": {
        ("HOST_DATA_DIR", "/data", False),
        ("HOST_BACKUP_DIR", "/backup", False),
    },
}
# Variables a job cannot start without, and those that may be left empty.
REQUIRED = {
    "ULTRA_INSTINCT_IMAGE_TAG",
    "HOST_DATA_DIR",
    "HOST_EXPORT_DIR",
    "HOST_BACKUP_DIR",
    "HOST_AI_BRIEFING_EXPORT_DIR",
    "HOST_CALENDAR_SNAPSHOT_DIR",
}
OPTIONAL = {
    "ULTRA_INSTINCT_PROJECTBUDGET_URL",
    "ULTRA_INSTINCT_PROJECTBUDGET_TOKEN",
    "ANTHROPIC_API_KEY",
}
# The only absolute paths a unit may name: the two programs it starts, the host-wide
# lock, and the two installed files. None of them is a data path or particular to a host.
UNIT_PATHS = {
    "/usr/bin/flock",
    "/usr/bin/docker",
    "/run/lock/ultra-instinct.lock",
    "/etc/ultra-instinct/compose.yaml",
    "/etc/ultra-instinct/ultra-instinct.env",
}


def unit(path: Path) -> configparser.RawConfigParser:
    """A unit file's sections. ``OnCalendar`` may repeat, so repeats are joined by lines."""

    class Repeats(dict[str, Any]):
        def __setitem__(self, key: str, value: Any) -> None:
            if key in self and isinstance(value, list) and isinstance(self[key], list):
                self[key].extend(value)
            else:
                super().__setitem__(key, value)

    parser = configparser.RawConfigParser(dict_type=Repeats, strict=False, interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string(path.read_text(encoding="utf-8"))
    return parser


# --- the Compose project ----------------------------------------------------------------------


def test_the_project_is_its_own_and_has_only_the_two_job_services() -> None:
    assert COMPOSE["name"] == "ultra-instinct"
    assert set(SERVICES) == {"ultra-instinct", "backup"}
    # Nothing shared with another stack: no external network, volume or included file.
    for key in ("networks", "volumes", "include", "secrets", "configs"):
        assert key not in COMPOSE


@pytest.mark.parametrize("name", sorted(MOUNTS))
def test_every_service_has_the_safeguards(name: str) -> None:
    service = SERVICES[name]
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert "cap_add" not in service
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert service["user"] == USER
    assert service["restart"] == "no"
    assert service.get("privileged", False) is False
    # Limits on memory, swap, CPU and processes. 512 MB is ADR-001's starting assumption.
    assert service["mem_limit"] == service["memswap_limit"] == "512m"
    assert 0 < service["cpus"] <= 1.0
    assert 0 < service["pids_limit"] <= 256
    # No host namespace of any kind, no device, and no port.
    assert service.get("network_mode") in (None, "none")
    for key in ("pid", "ipc", "userns_mode", "devices", "ports", "extra_hosts", "env_file"):
        assert key not in service


@pytest.mark.parametrize("name", sorted(MOUNTS))
def test_the_mounts_are_the_ones_adr_001_names_in_the_modes_it_names(name: str) -> None:
    found = set()
    for mount in SERVICES[name]["volumes"]:
        assert set(mount) <= {"type", "source", "target", "read_only"}
        assert mount["type"] == "bind"
        variable = re.fullmatch(r"\$\{(\w+):\?[^}]+\}", mount["source"])
        assert variable, mount["source"]  # a host path comes from the environment file
        found.add((variable.group(1), mount["target"], mount.get("read_only", False)))
    assert found == MOUNTS[name]
    # The only other writable place is a small in-memory /tmp.
    assert SERVICES[name]["tmpfs"] == ["/tmp:size=64m,mode=1777"]  # noqa: S108 - the container's, not ours


def test_the_sources_are_mounted_read_only() -> None:
    for mount in SERVICES["ultra-instinct"]["volumes"]:
        if mount["target"].startswith("/sources/"):
            assert mount["read_only"] is True


def test_there_is_no_docker_socket_and_no_host_networking_anywhere() -> None:
    assert "docker.sock" not in COMPOSE_TEXT
    assert "/var/run" not in COMPOSE_TEXT
    assert not re.search(r"network_mode:\s*[\"']?host", COMPOSE_TEXT)
    assert "privileged:" not in COMPOSE_TEXT


def test_the_image_is_a_pinned_local_tag_that_no_registry_is_asked_for() -> None:
    for service in SERVICES.values():
        assert re.fullmatch(
            r"localhost/ultra-instinct:\$\{ULTRA_INSTINCT_IMAGE_TAG:\?[^}]+\}", service["image"]
        )
        assert service["pull_policy"] == "never"
    assert "latest" not in COMPOSE_TEXT.replace("Never\n  # `latest`", "")
    assert "build:" not in COMPOSE_TEXT


def test_the_run_gets_its_sources_and_the_backup_gets_no_credential_and_no_network() -> None:
    environment = SERVICES["ultra-instinct"]["environment"]
    assert environment["ULTRA_INSTINCT_AI_BRIEFING_EXPORT"] == "/sources/ai-briefing"
    assert environment["ULTRA_INSTINCT_CALENDAR_SNAPSHOT"] == "/sources/calendar"
    assert set(environment) - OPTIONAL == {
        "ULTRA_INSTINCT_AI_BRIEFING_EXPORT",
        "ULTRA_INSTINCT_CALENDAR_SNAPSHOT",
    }
    for name in OPTIONAL:
        # Passed through under its own name, and empty when the file leaves it empty.
        assert environment[name] == f"${{{name}:-}}"
    backup = SERVICES["backup"]
    assert backup["environment"] == {"ULTRA_INSTINCT_BACKUP": "/backup"}
    assert backup["network_mode"] == "none"
    assert backup["command"] == ["backup"]
    assert "command" not in SERVICES["ultra-instinct"]


def test_the_compose_file_holds_no_value_of_its_own_for_anything_from_the_host() -> None:
    assert set(re.findall(r"\$\{(\w+):\?", COMPOSE_TEXT)) == REQUIRED
    assert set(re.findall(r"\$\{(\w+):-\}", COMPOSE_TEXT)) == OPTIONAL
    # Every substitution is one of those two forms: required, or empty when not given.
    assert set(re.findall(r"\$\{(\w+)", COMPOSE_TEXT)) == REQUIRED | OPTIONAL
    assert len(re.findall(r"\$\{\w+(?::\?[^}]+|:-)\}", COMPOSE_TEXT)) == COMPOSE_TEXT.count("${")


def test_the_example_environment_file_names_every_variable_and_holds_no_real_value() -> None:
    values = {}
    for line in EXAMPLE.splitlines():
        if line and not line.startswith("#"):
            name, _, value = line.partition("=")
            assert name not in values
            values[name] = value
    assert set(values) == REQUIRED | OPTIONAL
    for name in REQUIRED:
        assert re.fullmatch(r"<[a-z/-]+>", values[name]), name
    for name in OPTIONAL:
        assert values[name] == "", name
    # A real key, a path or an address would not fit the patterns above; say so directly too.
    assert "sk-" not in EXAMPLE
    assert not re.search(r"=\s*/", EXAMPLE)
    assert "://" not in EXAMPLE


# --- the units --------------------------------------------------------------------------------


def test_there_is_a_service_and_a_timer_for_each_job_and_nothing_else() -> None:
    names = [path.name for path in UNITS]
    expected = [f"ultra-instinct-{job}.{kind}" for job in JOBS for kind in ("service", "timer")]
    assert names == sorted(expected)


@pytest.mark.parametrize("job", JOBS)
def test_each_timer_is_persistent_local_and_starts_its_own_service(job: str) -> None:
    timer = unit(DEPLOY / "systemd" / f"ultra-instinct-{job}.timer")
    assert timer["Timer"]["Persistent"] == "true"
    # No Unit= line: a timer starts the service of the same name, which exists.
    assert "Unit" not in timer["Timer"]
    assert (DEPLOY / "systemd" / f"ultra-instinct-{job}.service").is_file()
    assert timer["Install"]["WantedBy"] == "timers.target"
    calendar = timer["Timer"]["OnCalendar"]
    # Local time: no zone and no UTC suffix on any schedule.
    assert not re.search(r"UTC|[A-Z][a-z]+/[A-Z]", calendar)
    assert "RandomizedDelaySec" not in timer["Timer"]


def test_the_run_is_after_ai_briefings_export_and_before_the_email() -> None:
    def calendar(job: str) -> list[str]:
        timer = unit(DEPLOY / "systemd" / f"ultra-instinct-{job}.timer")
        return str(timer["Timer"]["OnCalendar"]).splitlines()

    runs = calendar("run")
    assert runs == ["*-*-* 06:50:00", "*-*-* 06:55:00"]
    # AI Briefing's last morning start is 06:45 and the email is sent at 07:00.
    for when in runs:
        assert "06:45:00" < when.split()[1] < "07:00:00"
    assert calendar("backup") == ["*-*-* 03:40:00"]  # when nothing else is due


@pytest.mark.parametrize(
    ("job", "command"),
    [("run", "ultra-instinct run --cadence daily"), ("backup", "backup")],
)
def test_each_service_runs_one_short_lived_container_under_the_host_lock(
    job: str, command: str
) -> None:
    service = unit(DEPLOY / "systemd" / f"ultra-instinct-{job}.service")["Service"]
    assert service["Type"] == "oneshot"
    start = service["ExecStart"]
    compose = (
        "/usr/bin/docker compose --file /etc/ultra-instinct/compose.yaml "
        f"--env-file /etc/ultra-instinct/ultra-instinct.env run --rm -T {command}"
    )
    assert start.endswith(compose)
    assert re.match(r"/usr/bin/flock --verbose --timeout \d+ --conflict-exit-code 75 ", start)
    assert " /run/lock/ultra-instinct.lock /usr/bin/docker " in start
    assert "TimeoutStartSec" in service
    for key in ("Restart", "User", "Environment", "EnvironmentFile"):
        assert key not in service


def test_a_degraded_briefing_is_not_a_failed_unit_and_nothing_else_is_excused() -> None:
    run = unit(DEPLOY / "systemd" / "ultra-instinct-run.service")["Service"]
    # Exit 3 is a degraded briefing that was written. A failure (1) and a lock that was
    # never got (75) stay failures.
    assert run["SuccessExitStatus"] == "3"
    backup = unit(DEPLOY / "systemd" / "ultra-instinct-backup.service")["Service"]
    assert "SuccessExitStatus" not in backup


@pytest.mark.parametrize("path", UNITS, ids=lambda path: path.name)
def test_a_unit_names_no_path_particular_to_a_host(path: Path) -> None:
    text = "\n".join(
        line for line in path.read_text(encoding="utf-8").splitlines() if not line.startswith("#")
    )
    assert set(re.findall(r"(?<![\w.])/[\w./-]+", text)) <= UNIT_PATHS


# --- the image --------------------------------------------------------------------------------


def test_the_base_images_are_pinned_by_digest() -> None:
    images = re.findall(r"^ARG \w+_IMAGE=(\S+)$", DOCKERFILE, flags=re.MULTILINE)
    assert len(images) == 2
    for image in images:
        assert re.fullmatch(r"[\w./-]+@sha256:[0-9a-f]{64}", image)
    # Every stage starts from one of the two.
    assert set(re.findall(r"^FROM (\S+)", DOCKERFILE, flags=re.MULTILINE)) == {
        "${UV_IMAGE}",
        "${PYTHON_IMAGE}",
    }


def test_the_image_runs_the_command_as_the_unprivileged_user_from_the_lock_file() -> None:
    lines = [line.strip() for line in DOCKERFILE.splitlines()]
    assert f"USER {USER}" in lines
    assert lines.index(f"USER {USER}") > max(
        index for index, line in enumerate(lines) if line.startswith(("RUN", "COPY"))
    )
    assert 'ENTRYPOINT ["ultra-instinct"]' in lines
    assert DOCKERFILE.count("uv sync --locked --no-dev") == 2
    assert "pip install" not in DOCKERFILE
    assert "curl" not in DOCKERFILE


def test_the_image_is_told_where_its_files_are_and_holds_no_credential() -> None:
    for setting in (
        "ULTRA_INSTINCT_MIGRATIONS=/app/migrations",
        "ULTRA_INSTINCT_SCHEMAS=/app/schemas",
        "ULTRA_INSTINCT_CONFIG=/app/config",
        "ULTRA_INSTINCT_DATABASE=/data/ultra_instinct.sqlite3",
        "ULTRA_INSTINCT_EXPORT=/export",
    ):
        assert setting in DOCKERFILE
    for name in OPTIONAL:
        assert name not in DOCKERFILE


def test_nothing_enters_the_build_context_unless_it_is_named() -> None:
    lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    rules = [line for line in lines if line and not line.startswith("#")]
    assert rules[0] == "*"
    allowed = {line[1:] for line in rules if line.startswith("!")}
    assert allowed == {
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "src",
        "migrations",
        "schemas",
        "config",
    }
    # Everything the Dockerfile copies from the context is allowed in.
    copied = re.findall(r"^COPY (?!--from)(.+) \S+$", DOCKERFILE, flags=re.MULTILINE)
    assert {name.removeprefix("./") for names in copied for name in names.split()} == allowed
    for excluded in ("**/.env", "**/*.env", "**/*.sqlite3*"):
        assert excluded in rules


# --- the workflow and the guide ---------------------------------------------------------------


def test_the_image_workflow_builds_and_checks_and_can_publish_nothing() -> None:
    workflow: dict[Any, Any] = yaml.safe_load(WORKFLOW_TEXT)
    assert workflow["permissions"] == {"contents": "read"}
    (job,) = workflow["jobs"].values()
    assert job["runs-on"] == "ubuntu-24.04-arm"
    assert "permissions" not in job
    for forbidden in ("secrets.", "docker push", "docker login", "packages:", "id-token"):
        assert forbidden not in WORKFLOW_TEXT
    for step in job["steps"]:
        if "uses" in step:
            assert re.fullmatch(r"actions/checkout@[0-9a-f]{40}", step["uses"])
    for needed in (
        "linux/arm64",
        "--version",
        "systemd-analyze verify",
        "config --quiet",
        "run --cadence daily",
    ):
        assert needed in WORKFLOW_TEXT


def test_the_guide_says_what_the_issue_asks_it_to_say() -> None:
    # The start time relative to AI Briefing's export and the email.
    assert "06:50" in GUIDE
    assert "07:00" in GUIDE
    # The memory limit is not enforced until the memory cgroup controller is on.
    assert "cgroup_enable=memory" in GUIDE
    # How to move the data directory to another disk.
    assert "## Moving the data directory to another disk" in GUIDE
    # And what has, and has not, been tried on the host. Until 2026-12-19 this asserted
    # "has not been run on the host"; the owner then installed it there, so that sentence
    # would be false. The guide must still say what remains untried.
    assert "**Status:**" in GUIDE
    assert "Not yet tried there" in GUIDE


def test_the_guide_installs_every_file_under_deploy() -> None:
    for path in [DEPLOY / "compose.yaml", DEPLOY / "ultra-instinct.env.example"]:
        assert f"deploy/{path.name}" in GUIDE
    for path in UNITS:
        assert path.name in GUIDE or f"ultra-instinct-*.{path.suffix[1:]}" in GUIDE
    for name in REQUIRED | OPTIONAL:
        assert name in GUIDE
