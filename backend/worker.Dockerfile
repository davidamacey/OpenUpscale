# syntax=docker/dockerfile:1
# GPU worker: the model runner image plus ffmpeg and the app. Build the runner first (scripts/build_runner.sh).
ARG RUNNER_IMAGE=openupscale-runner:local
FROM ${RUNNER_IMAGE}
USER root
# Ubuntu's fixes that the pinned base predates. The C and Python headers go: nothing is compiled here, and the
# kernel headers alone carried most of the image's findings.
RUN apt-get update \
    && apt-get upgrade --no-install-recommends -y \
    && apt-get purge --auto-remove -y linux-libc-dev libc6-dev libpython3-dev libpython3.12-dev python3-dev \
        python3.12-dev \
    && apt-get install --no-install-recommends -y 'ffmpeg=7:6.1.*' \
    && rm -rf /var/lib/apt/lists/*
# Into the runner's venv, so one interpreter has both the models and the worker.
COPY backend/requirements.txt /tmp/requirements.txt
COPY grader/requirements.txt /tmp/grader-requirements.txt
# The runner venv has no pip of its own.
RUN pip --python /opt/venv/bin/python install --no-cache-dir \
        -r /tmp/requirements.txt -r /tmp/grader-requirements.txt \
    && python -c "import cv2, timm, torchmetrics"
# The base image's Python packages with known vulnerabilities, raised to fixed releases. Then the installers go
# (both pips, with the libraries they vendor, and uv): the runtime installs nothing.
RUN /usr/bin/python3 -m pip install --no-cache-dir --no-deps --break-system-packages \
        certifi==2026.10.18 dnspython==2.9.2 filelock==4.2.1 pillow==13.0.0 \
    && /usr/bin/python3 -m pip uninstall -y --break-system-packages uv pip \
    && apt-get purge -y python3-pip \
    && python -c "import cv2, PIL.Image, timm, torchmetrics, torchvision"
ENV PYTHONUNBUFFERED=1 HOME=/tmp OPENUPSCALE_RUNNER=local OPENUPSCALE_GPU=0
COPY openupscale.sh /app/openupscale.sh
COPY scripts /app/scripts
COPY runner /app/runner
COPY grader /app/grader
COPY third_party/uvq /app/third_party/uvq
COPY models/engines.tsv models/manifest.tsv /app/models/
COPY backend/alembic.ini /app/backend/
COPY backend/app /app/backend/app
WORKDIR /app/backend
USER 1000:1000
ENTRYPOINT []
CMD ["celery", "-A", "app.worker.tasks", "worker", "-Q", "gpu", "--pool=threads", "--concurrency=1", "--hostname=gpu@%h"]
