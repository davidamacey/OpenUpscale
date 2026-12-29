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

# The HEIC reader, and pyvips. The same two stages are in runner/Dockerfile: a test keeps them alike.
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

# ExifTool from its own release: Ubuntu 24.04 packages an older one. The same stage is in runner/Dockerfile.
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

FROM base AS python
COPY public-requirements.txt /tmp/requirements.txt
RUN --mount=type=bind,from=sources,target=/sources --mount=type=bind,from=av,source=/wheels,target=/wheels \
    --mount=type=bind,from=photo,source=/wheels,target=/photo-wheels \
    python3 -m venv --without-pip /opt/venv \
    && /opt/venv/bin/python /sources/pip.whl/pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes \
        --extra-index-url https://download.pytorch.org/whl/cu126 -r /tmp/requirements.txt \
    && /opt/venv/bin/python /sources/pip.whl/pip install --no-cache-dir --no-deps --no-index /wheels/*.whl /photo-wheels/*.whl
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
RUN apt-get update \
    && apt-get install --no-install-recommends -y 'perl=5.38.*' \
    && rm -rf /var/lib/apt/lists/*
# ExifTool keeps the metadata of photos. A program of its own, in Perl: Python starts it and does not load it.
RUN --mount=type=bind,from=exiftool-source,target=/sources \
    mkdir /opt/exiftool \
    && tar -xzf /sources/exiftool.tar.gz -C /opt/exiftool --strip-components=1 --wildcards \
        '*/exiftool' '*/lib' '*/LICENSE' '*/README' \
    && ln -s /opt/exiftool/exiftool /usr/local/bin/exiftool \
    && exiftool -ver
WORKDIR /app
COPY --from=ffmpeg /opt/ffmpeg/lib /opt/ffmpeg/lib
COPY --from=ffmpeg /opt/ffmpeg/share/licenses /opt/ffmpeg/share/licenses
COPY --from=ffmpeg /opt/ffmpeg/share/source /opt/ffmpeg/share/source
# libheif and libde265, with their licences and, as the LGPL asks, their source.
COPY --from=photo /opt/heif /opt/heif
COPY --from=python /opt/venv /opt/venv
COPY --from=parts /opt/nvidia /opt/nvidia
ENV PATH=/opt/venv/bin:$PATH
RUN python -c "import av, pillow_heif, pynvml, pyvips, spandrel, torch, torchvision"
COPY *.py ./
# From outside this folder: scripts/build_images.sh names the build context "photos", which hadolint cannot see.
# hadolint ignore=DL3022
COPY --from=photos *.py /app/photos/
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility,video
USER 1000:1000
ENTRYPOINT ["python", "/app/nvidia_parts.py", "run", "python", "/app/upscale_frames.py"]
