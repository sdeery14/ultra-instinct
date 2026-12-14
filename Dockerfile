# The image the scheduled jobs run from (ADR-001 decision 2). Ported from AI Briefing.
#
# It holds the `ultra-instinct` command, the migrations, the contract schemas and the
# configuration in `config/`. It holds no data, no key and no host setting: the database,
# the source directories, the export and any credential reach a container from outside,
# as mounts and environment.
#
# Both base images are pinned by digest. Changing either is a dependency change.

# python:3.12-slim-bookworm
ARG PYTHON_IMAGE=python@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# ghcr.io/astral-sh/uv:0.9.9, the version CI pins
ARG UV_IMAGE=ghcr.io/astral-sh/uv@sha256:f6e3549ed287fee0ddde2460a2a74a2d74366f84b04aaa34c1f19fec40da8652

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_CACHE=1
WORKDIR /app
# Dependencies first, exactly as locked, so a change to the source does not rebuild them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM ${PYTHON_IMAGE}
# A fixed, unprivileged user of its own. The directories a job writes must belong to this
# id; it is not AI Briefing's id, so neither application can write the other's data.
RUN groupadd --gid 10002 instinct \
    && useradd --uid 10002 --gid 10002 --no-create-home --shell /usr/sbin/nologin instinct
COPY --from=build /app/.venv /app/.venv
COPY migrations /app/migrations
COPY schemas /app/schemas
COPY config /app/config
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ULTRA_INSTINCT_MIGRATIONS=/app/migrations \
    ULTRA_INSTINCT_SCHEMAS=/app/schemas \
    ULTRA_INSTINCT_CONFIG=/app/config \
    ULTRA_INSTINCT_DATABASE=/data/ultra_instinct.sqlite3 \
    ULTRA_INSTINCT_EXPORT=/export
# Everything a run writes goes to these two mounts, so the root filesystem can be read-only.
VOLUME ["/data", "/export"]
WORKDIR /data
USER 10002:10002
ENTRYPOINT ["ultra-instinct"]
CMD ["--help"]
