# syntax=docker/dockerfile:1
# GPU worker: the model runner image plus ffmpeg and the app. Build the runner first (scripts/build_runner.sh).
ARG RUNNER_IMAGE=openupscale-runner:local
FROM ${RUNNER_IMAGE}
USER root
RUN apt-get update \
    && apt-get install --no-install-recommends -y ffmpeg \
    && rm -rf /var/lib/apt/lists/*
# Into the runner's venv, so one interpreter has both the models and the worker.
COPY backend/requirements.txt /tmp/requirements.txt
# The runner venv has no pip of its own.
RUN pip --python /opt/venv/bin/python install --no-cache-dir -r /tmp/requirements.txt
ENV PYTHONUNBUFFERED=1 HOME=/tmp OPENUPSCALE_RUNNER=local OPENUPSCALE_GPU=0
COPY openupscale.sh /app/openupscale.sh
COPY scripts /app/scripts
COPY runner /app/runner
COPY models/manifest.tsv /app/models/manifest.tsv
COPY backend/alembic.ini /app/backend/
COPY backend/app /app/backend/app
WORKDIR /app/backend
USER 1000:1000
ENTRYPOINT []
CMD ["celery", "-A", "app.worker.tasks", "worker", "-Q", "gpu", "--pool=threads", "--concurrency=1", "--hostname=gpu@%h"]
