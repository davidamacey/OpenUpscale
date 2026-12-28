# syntax=docker/dockerfile:1
# GPU worker: the runner image that has every model, plus ffmpeg and the app. Build that first (scripts/build_runner.sh).
ARG RUNNER_IMAGE=openupscale-seedvr:local
# For the build only: the runner's images have no pip, whose bundled libraries have known vulnerabilities.
FROM scratch AS pip
ADD --checksum=sha256:5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb \
    https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl /pip.whl

FROM ${RUNNER_IMAGE}
USER root
RUN apt-get update \
    && apt-get install --no-install-recommends -y 'ffmpeg=7:6.1.*' \
    && rm -rf /var/lib/apt/lists/*
# Into the runner's venv, so one interpreter has both the models and the worker.
COPY backend/requirements.txt /tmp/requirements.txt
COPY grader/requirements.txt /tmp/grader-requirements.txt
RUN --mount=type=bind,from=pip,target=/pip python /pip/pip.whl/pip install --no-cache-dir \
        -r /tmp/requirements.txt -r /tmp/grader-requirements.txt \
    && python -c "import cv2, PIL.Image, timm, torchmetrics, torchvision"
ENV PYTHONUNBUFFERED=1 HOME=/tmp OPENUPSCALE_RUNNER=local OPENUPSCALE_GPU=0
COPY LICENSE LICENSE-EXCEPTION.md NOTICE /usr/share/doc/openupscale/
COPY openupscale.sh /app/openupscale.sh
COPY scripts /app/scripts
COPY runner /app/runner
COPY grader /app/grader
COPY third_party/uvq /app/third_party/uvq
COPY models/engines.tsv models/manifest.tsv /app/models/
COPY backend/alembic.ini /app/backend/
COPY backend/app /app/backend/app
WORKDIR /app/backend
LABEL org.opencontainers.image.source=https://github.com/davidamacey/OpenUpscale \
    org.opencontainers.image.licenses=AGPL-3.0-only
USER 1000:1000
# The command is in docker-compose.yml: it names the card. In the image from Docker Hub this lets the command find
# NVIDIA's parts when their terms have been accepted; in one that was built here they are in the venv.
ENTRYPOINT ["python", "/app/runner/nvidia_parts.py", "run"]
