# syntax=docker/dockerfile:1
# API and weight downloader. Build from the repository root:  docker compose build api
FROM scratch AS photo-sources
ADD --checksum=sha256:8a13d15106c9dbbd66a65966edee2ee0de3950c18dc3ea42912442cda803ea4c \
    https://files.pythonhosted.org/packages/46/b8/bef426073bdb089d30e053bcc6b2800d2be756ff2cf93eea34fa68bc92f0/pillow_heif-1.9.0.tar.gz /pillow_heif-1.9.0.tar.gz
ADD --checksum=sha256:5fa47cdce4e7f450747c118c12fde913e0710850c6015d8ec4f5af490003a347 \
    https://files.pythonhosted.org/packages/df/f3/90993aab504fa2e1f28fcc09aa16b6ea4f00e75a037d9136e737855833e2/pyvips-3.2.0.tar.gz /pyvips-3.2.0.tar.gz

# Alpine: Debian's ffmpeg brought a far larger tree of libraries, many with unfixed vulnerabilities.
FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc AS build
# pillow-heif is built against Alpine's libheif, whose x265 is a package of its own: its wheel has x265 (GPL) inside.
# https://pillow-heif.readthedocs.io/en/latest/installation.html  pyvips is published as source only.
RUN apk add --no-cache 'gcc=~15' 'libheif-dev=~1.23' 'musl-dev=~1.2' 'pkgconf=~3'
COPY backend/requirements.txt /tmp/requirements.txt
COPY backend/photo-requirements.txt /tmp/photo-requirements.txt
RUN --mount=type=bind,from=photo-sources,target=/sources \
    python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements.txt -r /tmp/photo-requirements.txt \
    && python -m venv /tmp/tools \
    && /tmp/tools/bin/pip install --no-cache-dir setuptools==81.0.0 cffi==2.1.1 pycparser==3.12 pkgconfig==1.6.0 \
    && /tmp/tools/bin/pip wheel --no-cache-dir --no-deps --no-build-isolation --wheel-dir /tmp/wheels /sources/*.tar.gz \
    && /opt/venv/bin/pip install --no-cache-dir --no-deps --no-index /tmp/wheels/*.whl \
    && /opt/venv/bin/pip uninstall -y pip

FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc AS runtime
# Security fixes that the pinned image predates. ffmpeg for ffprobe (media information) and stills; bash,
# curl and GNU sha256sum for the weight download; libheif and exiftool for photos. The runtime installs no Python
# packages: pip goes.
# Alpine adds a plugin of libheif for every codec library that is there, and FFmpeg brings them: x265 and the other
# encoders too. Only the HEVC decoder stays, deleted in the same layer, so that the image never holds the others.
RUN apk upgrade --no-cache \
    && apk add --no-cache 'bash=~5' 'coreutils=~9' 'curl=~8' 'exiftool=~13' 'ffmpeg=~9.1' 'libheif=~1.23' \
    && find /usr/lib/libheif -type f ! -name libheif-libde265.so -delete \
    && python -m pip uninstall -y pip
COPY --from=build /opt/venv /opt/venv
# HEIC is read and never written: the build fails when libheif has an encoder, or no HEVC decoder.
RUN /opt/venv/bin/python -c "import numpy, pillow_heif, pyvips; i = pillow_heif.libheif_info(); \
assert not (i['HEIF'] or i['AVIF']), i; assert 'libde265' in i['decoders'], i"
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
