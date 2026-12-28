# The Workshop's service (RFC-0042, ADR-0038 as amended 2026-12-21): the API and the pages of the sensor catalog, the units and the readers.
#
#   docker build -f apps/workshop/Dockerfile -t workshop:local .      # from the repository root: it installs libs/runfile, libs/modelgate and libs/learning too
#
# The run format is a path source in apps/workshop/pyproject.toml, so the folders sit side by side as they do in the repository: the Workshop finds libs/web
# (server.py LIB) the shared catalog's sensors/ (cli.py DEFAULT_SENSORS) and lessons/ (DEFAULT_LESSONS) four folders above its own place, here /app. The units file, the Workshop's state
# and the private catalog come in by volumes (/state, /catalog) or by the installation file (OUTPOST_INSTALLATION), at the paths the installation names.
# The Workshop serves on loopback only and checks that the Host is its own loopback address: the container must share the host's network (compose.yml,
# scripts/deploy.py); a published port of a bridged container cannot reach it.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.10 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /app
COPY libs/runfile/pyproject.toml ./libs/runfile/pyproject.toml
COPY libs/runfile/src ./libs/runfile/src
COPY libs/modelgate/pyproject.toml ./libs/modelgate/pyproject.toml
COPY libs/modelgate/src ./libs/modelgate/src
COPY libs/learning/pyproject.toml ./libs/learning/pyproject.toml
COPY libs/learning/src ./libs/learning/src
COPY libs/worlds/pyproject.toml ./libs/worlds/pyproject.toml
COPY libs/worlds/src ./libs/worlds/src
COPY libs/harness/pyproject.toml ./libs/harness/pyproject.toml
COPY libs/harness/src ./libs/harness/src
COPY libs/navcore/pyproject.toml ./libs/navcore/pyproject.toml
COPY libs/navcore/src ./libs/navcore/src
COPY libs/worldmodel/pyproject.toml ./libs/worldmodel/pyproject.toml
COPY libs/worldmodel/src ./libs/worldmodel/src
COPY libs/gate/pyproject.toml ./libs/gate/pyproject.toml
COPY libs/gate/src ./libs/gate/src
COPY libs/web ./libs/web
COPY sensors ./sensors
COPY lessons ./lessons
COPY apps/workshop/pyproject.toml apps/workshop/uv.lock ./apps/workshop/
WORKDIR /app/apps/workshop
RUN uv sync --frozen --no-dev --no-install-project
COPY apps/workshop/src ./src
RUN uv sync --frozen --no-dev \
 && outpost-workshop serve --help >/dev/null
RUN mkdir -p /state /catalog

EXPOSE 8075
# it has no health route of its own: /api/v1/catalogs reads the catalogs' files and asks no reader
HEALTHCHECK --interval=10s --timeout=3s --retries=3 --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8075/api/v1/catalogs', timeout=2)"
CMD ["outpost-workshop", "serve", "--port", "8075", "--units", "/state/units.json", "--state", "/state", "--catalog", "/catalog"]
