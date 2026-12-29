# syntax=docker/dockerfile:1
# API and weight downloader. Build from the repository root:  docker compose build api
# Alpine: Debian's ffmpeg brought a far larger tree of libraries, many with unfixed vulnerabilities.
FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc AS build
COPY backend/requirements.txt /tmp/requirements.txt
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements.txt \
    && /opt/venv/bin/pip uninstall -y pip

FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc AS runtime
# Security fixes that the pinned image predates. ffmpeg for ffprobe (media information) and stills; bash,
# curl and GNU sha256sum for the weight download. The runtime installs no Python packages: pip goes.
RUN apk upgrade --no-cache \
    && apk add --no-cache 'bash=~5' 'coreutils=~9' 'curl=~8' 'ffmpeg=~9.1' \
    && python -m pip uninstall -y pip
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /app/backend
COPY backend/alembic.ini ./
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY models/engines.tsv models/manifest.tsv /app/models/
COPY scripts/env_file.sh scripts/fetch_models.sh scripts/motion.sh /app/scripts/
# What measures a video needs only ffmpeg; the rest of the grader is in the worker.
COPY grader/__init__.py grader/frames.py grader/source.py /app/grader/
COPY photos /app/photos
COPY VERSION LICENSE NOTICE /app/
LABEL org.opencontainers.image.source=https://github.com/davidamacey/OpenUpscale \
    org.opencontainers.image.licenses=AGPL-3.0-only
USER 1000:1000
EXPOSE 8000
# The tables are made by the `migrate` service, which runs `alembic upgrade head` in this image.
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
