#!/bin/sh
# What a runner image needs to read photos and cannot get as a ready wheel, the same for runner/Dockerfile and
# runner/public.Dockerfile, which run this in a build stage.
#
# libde265 and libheif are built to /opt/heif with the HEVC decoder and no encoder, so that nothing of x265 (GPL) gets into
# an image. pillow-heif's own wheel has x265 inside, so it is built against these. pyvips is published as source only.
# The build options are those of:
#   https://github.com/strukturag/libde265/blob/v1.1.3/README.md
#   https://github.com/strukturag/libheif/blob/v1.23.7/README.md#compiling
#   https://pillow-heif.readthedocs.io/en/latest/installation.html
#
# usage: build_photo_libs.sh <folder with the source archives and pip.whl>
set -eu
sources=$1
prefix=/opt/heif
mkdir -p /build/libde265 /build/libheif "$prefix/share/licenses" "$prefix/share/source"
tar -xzf "$sources"/libde265-*.tar.gz --strip-components=1 -C /build/libde265
tar -xzf "$sources"/libheif-*.tar.gz --strip-components=1 -C /build/libheif

cmake -S /build/libde265 -B /build/libde265/out -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib -DENABLE_SDL=OFF -DENABLE_DECODER=OFF -DENABLE_ENCODER=OFF
ninja -C /build/libde265/out install

# No plugins, so that no codec can be added to the built library. Every codec but libde265 is off.
PKG_CONFIG_PATH="$prefix/lib/pkgconfig" cmake -S /build/libheif -B /build/libheif/out -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib \
    -DCMAKE_INSTALL_RPATH="$prefix/lib" -DENABLE_PLUGIN_LOADING=OFF -DWITH_LIBDE265=ON -DWITH_LIBDE265_PLUGIN=OFF \
    -DWITH_X265=OFF -DWITH_X264=OFF -DWITH_AOM_DECODER=OFF -DWITH_AOM_ENCODER=OFF -DWITH_OpenH264_DECODER=OFF \
    -DWITH_DAV1D=OFF -DWITH_LIBSHARPYUV=OFF -DWITH_EXAMPLES=OFF -DWITH_GDK_PIXBUF=OFF -DBUILD_TESTING=OFF \
    -DBUILD_DOCUMENTATION=OFF
ninja -C /build/libheif/out install

# The LGPL asks for the source of a library next to it. Both are as published, without changes.
cp "$sources"/libde265-*.tar.gz "$sources"/libheif-*.tar.gz "$prefix/share/source/"
cp /build/libde265/COPYING "$prefix/share/licenses/libde265.txt"
cp /build/libheif/COPYING "$prefix/share/licenses/libheif.txt"

python3 -m venv --without-pip /tmp/tools
/tmp/tools/bin/python "$sources/pip.whl/pip" install --no-cache-dir \
    setuptools==81.0.0 cffi==2.1.1 pycparser==3.12 pkgconfig==1.6.0
PKG_CONFIG_PATH="$prefix/lib/pkgconfig" LDFLAGS="-Wl,-rpath,$prefix/lib" \
    /tmp/tools/bin/python "$sources/pip.whl/pip" wheel --no-cache-dir --no-deps --no-build-isolation \
    --wheel-dir /wheels "$sources"/pillow_heif-*.tar.gz "$sources"/pyvips-*.tar.gz

# Only for building against the libraries.
rm -r "$prefix/include" "$prefix/lib/pkgconfig" "$prefix/lib/cmake"
