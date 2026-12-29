"""pyvips, told once which files it may open. Every module of photos/ takes it from here.

libvips has loaders for many formats, some fed by libraries that are not meant for files from strangers.
All are blocked, then the five that are needed are allowed again (vips_operation_block_set,
https://www.libvips.org/2022/05/28/What's-new-in-8.13.html). The operation cache is off: it is keyed
on the file name, and a file may be written again under the same name.
"""

from __future__ import annotations

import pyvips

pyvips.operation_block_set("VipsForeignLoad", True)
for _loader in ("Jpeg", "Png", "Tiff", "Webp", "Heif"):
    pyvips.operation_block_set(f"VipsForeignLoad{_loader}", False)
pyvips.cache_set_max(0)


def load(path: str, format_: str) -> pyvips.Image:
    """The picture in `path`, not yet decoded. `format_` is a key of formats.EXTENSIONS, from the content.

    The loader is called by name, so that the content picks it and no `[options]` at the end of a file
    name are obeyed, as Image.new_from_file would. fail_on="truncated" refuses a file that is cut off.
    An uncompressed TIFF that is cut off gets past that level, and is filled with black: "error" for TIFF.
    """
    loader = "heifload" if format_ in ("avif", "heic") else f"{format_}load"
    return getattr(pyvips.Image, loader)(
        path, fail_on="error" if format_ == "tiff" else "truncated"
    )


def why(error: pyvips.Error) -> str:
    """The first thing libvips had to say. It adds a line for each part of a picture that it could not read then."""
    said = (error.detail or "").strip() or error.message
    return said.splitlines()[0]


__all__ = ["load", "pyvips", "why"]
