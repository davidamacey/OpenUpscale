# syntax=docker/dockerfile:1
# Runs every engine. Build with scripts/build_runner.sh, which supplies the wheels.
# CUDA 12 on purpose: the nvidia-vfx wheel's cuDNN stub breaks other libraries on newer builds.
# pytorch/pytorch:2.14.1-cuda12.6-cudnn9-runtime
ARG BASE=pytorch/pytorch@sha256:1262abc856a428933c0477b4be87079173a0b087b7691c47fcb396b7b5775c56

# The HEIC reader, and pyvips. The same two stages are in runner/public.Dockerfile: a test keeps them alike.
FROM scratch AS photo-sources
ADD --checksum=sha256:554228bd17788c99a7e63b37ab5634722190e6e2bf60c1dcb01cef328e133905 \
    https://github.com/strukturag/libde265/releases/download/v1.1.3/libde265-1.1.3.tar.gz /libde265-1.1.3.tar.gz
ADD --checksum=sha256:f7483e818503ea6224c8863e4a56ac02c7089021a98472c811c12aa19faf2475 \
    https://github.com/strukturag/libheif/releases/download/v1.23.7/libheif-1.23.7.tar.gz /libheif-1.23.7.tar.gz
ADD --checksum=sha256:8a13d15106c9dbbd66a65966edee2ee0de3950c18dc3ea42912442cda803ea4c \
    https://files.pythonhosted.org/packages/46/b8/bef426073bdb089d30e053bcc6b2800d2be756ff2cf93eea34fa68bc92f0/pillow_heif-1.9.0.tar.gz /pillow_heif-1.9.0.tar.gz
ADD --checksum=sha256:5fa47cdce4e7f450747c118c12fde913e0710850c6015d8ec4f5af490003a347 \
    https://files.pythonhosted.org/packages/df/f3/90993aab504fa2e1f28fcc09aa16b6ea4f00e75a037d9136e737855833e2/pyvips-3.2.0.tar.gz /pyvips-3.2.0.tar.gz
ADD --checksum=sha256:5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb \
    https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl /pip.whl

# ExifTool from its own release: Ubuntu 24.04 packages an older one. The same stage is in runner/public.Dockerfile.
FROM scratch AS exiftool-source
ADD --checksum=sha256:d258d058c14feaefbffcc6a1776c45cadd1d29ee3fa6ff5533f558ca8c8a9523 \
    https://github.com/exiftool/exiftool/archive/refs/tags/13.68.tar.gz /exiftool.tar.gz

# ubuntu:24.04, the system of PyTorch's image too: the same compiler, C library and Python.
FROM ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS photo
RUN apt-get update \
    && apt-get install --no-install-recommends -y 'ca-certificates=20*' 'cmake=3.*' 'g++=4:13.*' 'make=4.*' \
        'ninja-build=1.*' 'pkg-config=1.*' 'python3-dev=3.12.*' \
    && rm -rf /var/lib/apt/lists/*
COPY build_photo_libs.sh /tmp/
RUN --mount=type=bind,from=photo-sources,target=/sources sh /tmp/build_photo_libs.sh /sources

FROM ${BASE}
# Ubuntu's fixes that the pinned base predates. The C and Python headers go: nothing is compiled here, and the
# kernel headers alone carried most of the image's findings. Then the base's Python packages with known
# vulnerabilities, raised to fixed releases.
RUN apt-get update \
    && apt-get upgrade --no-install-recommends -y \
    && apt-get install --no-install-recommends -y 'perl=5.38.*' \
    && apt-get purge --auto-remove -y linux-libc-dev libc6-dev libpython3-dev libpython3.12-dev python3-dev \
        python3.12-dev \
    && rm -rf /var/lib/apt/lists/*
# ExifTool keeps the metadata of photos. A program of its own, in Perl: Python starts it and does not load it.
RUN --mount=type=bind,from=exiftool-source,target=/sources \
    mkdir /opt/exiftool \
    && tar -xzf /sources/exiftool.tar.gz -C /opt/exiftool --strip-components=1 --wildcards \
        '*/exiftool' '*/lib' '*/LICENSE' '*/README' \
    && ln -s /opt/exiftool/exiftool /usr/local/bin/exiftool \
    && exiftool -ver
RUN /usr/bin/python3 -m pip install --no-cache-dir --no-deps --break-system-packages \
        certifi==2026.10.18 dnspython==2.9.2 filelock==4.2.1 pillow==13.0.0 \
    && /usr/bin/python3 -m pip uninstall -y --break-system-packages uv \
    && python -c "import PIL.Image, torchvision"
WORKDIR /app
COPY requirements.txt .
# The base image's Python is externally managed: add our wheels in a venv that still sees its torch.
# Without pip: the image has no ensurepip, so its own pip installs into the venv.
RUN python -m venv --system-site-packages --without-pip /opt/venv
ENV PATH=/opt/venv/bin:$PATH
# libheif and libde265, with their licences and their source.
COPY --from=photo /opt/heif /opt/heif
RUN --mount=type=bind,from=wheels,target=/wheels --mount=type=bind,from=photo,source=/wheels,target=/photo-wheels \
    pip --python /opt/venv/bin/python install --no-cache-dir --no-index --no-deps --find-links=/wheels -r requirements.txt \
    && pip --python /opt/venv/bin/python install --no-cache-dir --no-index --no-deps /photo-wheels/*.whl \
    && python -c "import av, pillow_heif, pynvml, pyvips, spandrel, torch"
# nvvfx needs NPP and the CUDA runtime, and does not find them by itself. Like cvcuda and TensorRT it imports only
# where a GPU driver is.
ENV LD_LIBRARY_PATH=/opt/venv/lib/python3.12/site-packages/nvidia/npp/lib:/usr/local/lib/python3.12/dist-packages/nvidia/cuda_runtime/lib
# The runtime installs nothing. This goes through the pip outside the venv, which removes itself.
RUN /usr/bin/python3 -m pip uninstall -y --break-system-packages pip \
    && apt-get purge -y python3-pip
COPY *.py ./
# From outside this folder: scripts/build_runner.sh names the build context "photos", which hadolint cannot see.
# hadolint ignore=DL3022
COPY --from=photos *.py /app/photos/
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility,video
USER 1000:1000
ENTRYPOINT ["python", "/app/upscale_frames.py"]
