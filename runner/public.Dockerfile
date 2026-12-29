# syntax=docker/dockerfile:1
# The model runner for the image on Docker Hub: only what may be passed on (docs/licences.md). It has no layer in which
# something else was ever present, so it does not begin with PyTorch's image. backend/worker.Dockerfile goes on top.
# scripts/release/check_image.py looks through the result.
# ubuntu:24.04
FROM ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS base
RUN apt-get update \
    && apt-get upgrade --no-install-recommends -y \
    && apt-get install --no-install-recommends -y 'ca-certificates=20*' 'python3=3.12.*' \
    && rm -rf /var/lib/apt/lists/*

FROM scratch AS sources
ADD --checksum=sha256:8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e \
    https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz /ffmpeg.tar.xz
ADD --checksum=sha256:86d15d1a7c0ac73a0eafdfc57bebfeba7da8264595bf531cf4d8db1c22940116 \
    https://github.com/FFmpeg/nv-codec-headers/archive/refs/tags/n13.0.19.0.tar.gz /nv-codec-headers.tar.gz
ADD --checksum=sha256:2abfb0c89212e6e4733a54e0ae509ec00a5b845a6360946f918806e14aedb011 \
    https://code.videolan.org/videolan/dav1d/-/archive/1.5.4/dav1d-1.5.4.tar.bz2 /dav1d.tar.bz2
ADD --checksum=sha256:512f2ea5649e3e76c2dddcc25c2556fb67a9582baaab207c9c96161c94659dad \
    https://gitlab.com/AOMediaCodec/SVT-AV1/-/archive/v4.2.0/SVT-AV1-v4.2.0.tar.bz2 /svt-av1.tar.bz2
ADD --checksum=sha256:bebbc52598886480f4d861c575dc2b020785d6c04e1308680ddcc545e1b94c66 \
    https://files.pythonhosted.org/packages/23/01/76b6bf563fe907597cf58f10d10168e93fe588b6db9f2658db87e87efa7e/av-19.0.2.tar.gz /av.tar.gz
ADD --checksum=sha256:5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb \
    https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl /pip.whl

# FFmpeg with the options of PyAV's own build that this program uses, less x264 and x265. No --enable-gpl, --enable-nonfree or
# --enable-version3, so it is under the LGPL 2.1. NVENC and NVDEC are in the driver and are loaded from there.
FROM base AS ffmpeg
RUN apt-get update \
    && apt-get install --no-install-recommends -y 'bzip2=1.*' 'cmake=3.*' 'g++=4:13.*' 'make=4.*' 'meson=1.*' \
        'nasm=2.*' 'ninja-build=1.*' 'pkg-config=1.*' 'xz-utils=5.*' 'zlib1g-dev=1:1.*' \
    && rm -rf /var/lib/apt/lists/*
ENV PKG_CONFIG_PATH=/build/deps/lib/pkgconfig
WORKDIR /build/ffmpeg
RUN --mount=type=bind,from=sources,target=/sources \
    mkdir -p /build/headers /build/dav1d /build/svt /build/ffmpeg /opt/ffmpeg/share/licenses \
    && tar -xf /sources/nv-codec-headers.tar.gz --strip-components=1 -C /build/headers \
    && tar -xf /sources/dav1d.tar.bz2 --strip-components=1 -C /build/dav1d \
    && tar -xf /sources/svt-av1.tar.bz2 --strip-components=1 -C /build/svt \
    && tar -xf /sources/ffmpeg.tar.xz --strip-components=1 -C /build/ffmpeg \
    && make -C /build/headers PREFIX=/build/deps install \
    && meson setup /build/dav1d/out /build/dav1d --prefix=/build/deps --libdir=lib --default-library=static \
        --buildtype=release -Denable_tests=false -Denable_tools=false \
    && ninja -C /build/dav1d/out install \
    && cmake -S /build/svt -B /build/svt/out -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/build/deps \
        -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DBUILD_SHARED_LIBS=OFF -DBUILD_APPS=OFF \
    && ninja -C /build/svt/out install \
    && ./configure --prefix=/opt/ffmpeg --disable-static --enable-shared --disable-programs --disable-doc \
        --disable-autodetect --disable-network --enable-zlib --enable-libdav1d --enable-libsvtav1 \
        --enable-ffnvcodec --enable-nvenc --enable-nvdec --enable-cuvid \
        --pkg-config-flags=--static --extra-ldflags='-Wl,-rpath,/opt/ffmpeg/lib' \
    && make -j"$(nproc)" install \
    && cp COPYING.LGPLv2.1 LICENSE.md /opt/ffmpeg/share/licenses/ \
    && cp /build/dav1d/COPYING /opt/ffmpeg/share/licenses/dav1d.txt \
    && cat /build/svt/LICENSE.md /build/svt/PATENTS.md > /opt/ffmpeg/share/licenses/svt-av1.txt
# The LGPL asks for the source of the library next to it. It is as published, without changes.
COPY --from=sources /ffmpeg.tar.xz /opt/ffmpeg/share/source/ffmpeg-9.0.2.tar.xz

FROM ffmpeg AS av
RUN apt-get update && apt-get install --no-install-recommends -y 'python3-dev=3.12.*' && rm -rf /var/lib/apt/lists/*
RUN --mount=type=bind,from=sources,target=/sources \
    cp /sources/pip.whl /tmp/pip-26.3.1-py3-none-any.whl \
    && python3 -m venv --without-pip /tmp/tools \
    && /tmp/tools/bin/python /tmp/pip-26.3.1-py3-none-any.whl/pip install --no-cache-dir cython==3.3.2 setuptools==81.0.0 \
    && PKG_CONFIG_PATH=/opt/ffmpeg/lib/pkgconfig LDFLAGS=-Wl,-rpath,/opt/ffmpeg/lib \
        /tmp/tools/bin/python /tmp/pip-26.3.1-py3-none-any.whl/pip wheel --no-cache-dir --no-deps --no-build-isolation \
        --wheel-dir /wheels /sources/av.tar.gz

FROM base AS python
COPY public-requirements.txt /tmp/requirements.txt
RUN --mount=type=bind,from=sources,target=/sources --mount=type=bind,from=av,source=/wheels,target=/wheels \
    python3 -m venv --without-pip /opt/venv \
    && /opt/venv/bin/python /sources/pip.whl/pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes \
        --extra-index-url https://download.pytorch.org/whl/cu126 -r /tmp/requirements.txt \
    && /opt/venv/bin/python /sources/pip.whl/pip install --no-cache-dir --no-deps --no-index /wheels/*.whl
# Not used: other Pythons' copies, headers, and the parts of NVSHMEM and CUPTI for clusters and profilers. No licence we read
# names the last as distributable. And PyTorch's list of what it needs loses what is left out, or the next pip brings it back.
WORKDIR /opt/venv/lib/python3.12/site-packages
RUN find cvcuda -name '*.so' ! -name '*cpython-312-*' -delete \
    && find nvidia -name include -type d -prune -exec rm -r {} + \
    && find nvidia/nvshmem/lib -type f ! -name 'libnvshmem_host.so*' -delete \
    && find nvidia/cuda_cupti/lib -type f ! -name 'libcupti.so*' -delete \
    && rm -r torch/include \
    && sed -i -E '/^Requires-Dist: (cuda-toolkit|cuda-bindings|triton)\W/d' torch-*.dist-info/METADATA \
    && ! grep -qE '^Requires-Dist: (cuda-|triton)' torch-*.dist-info/METADATA

# TensorRT, NPP and nvidia-vfx, under NVIDIA's terms. They are kept apart from the venv: nothing finds them until the user
# has accepted those terms (nvidia_parts.py). Their licence texts are in their dist-info folders.
FROM base AS parts
COPY nvidia-requirements.txt /tmp/requirements.txt
# Removed here, so that no layer of the image has them: the files for engines that run on Windows (3 GB), and headers.
RUN --mount=type=bind,from=sources,target=/sources \
    python3 /sources/pip.whl/pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes \
        --index-url https://pypi.nvidia.com --target /opt/nvidia -r /tmp/requirements.txt \
    && rm /opt/nvidia/tensorrt_libs/*_resource_win_* \
    && rm -r /opt/nvidia/nvidia/npp/include

FROM base
WORKDIR /app
COPY --from=ffmpeg /opt/ffmpeg/lib /opt/ffmpeg/lib
COPY --from=ffmpeg /opt/ffmpeg/share/licenses /opt/ffmpeg/share/licenses
COPY --from=ffmpeg /opt/ffmpeg/share/source /opt/ffmpeg/share/source
COPY --from=python /opt/venv /opt/venv
COPY --from=parts /opt/nvidia /opt/nvidia
ENV PATH=/opt/venv/bin:$PATH
RUN python -c "import av, pynvml, spandrel, torch, torchvision"
COPY *.py ./
# From outside this folder: scripts/build_images.sh names the build context "photos", which hadolint cannot see.
# hadolint ignore=DL3022
COPY --from=photos *.py /app/photos/
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility,video
USER 1000:1000
ENTRYPOINT ["python", "/app/nvidia_parts.py", "run", "python", "/app/upscale_frames.py"]
