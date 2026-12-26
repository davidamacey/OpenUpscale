# syntax=docker/dockerfile:1
# Runs the models video2x does not ship. Build with scripts/build_runner.sh, which supplies the wheels.
# CUDA 12 on purpose: the nvidia-vfx wheel's cuDNN stub breaks other libraries on newer builds.
# pytorch/pytorch:2.14.1-cuda12.6-cudnn9-runtime
ARG BASE=pytorch/pytorch@sha256:1262abc856a428933c0477b4be87079173a0b087b7691c47fcb396b7b5775c56
FROM ${BASE}
WORKDIR /app
COPY requirements.txt .
# The base image's Python is externally managed: add our wheels in a venv that still sees its torch.
RUN python -m venv --system-site-packages /opt/venv
ENV PATH=/opt/venv/bin:$PATH
RUN --mount=type=bind,from=wheels,target=/wheels \
    pip install --no-cache-dir --no-index --no-deps --find-links=/wheels -r requirements.txt && pip check
COPY upscale_frames.py .
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility,video
USER 1000:1000
ENTRYPOINT ["python", "/app/upscale_frames.py"]
