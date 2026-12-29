"""Small generated pictures for the photo tests. No real photo belongs in the repository.

Written with Pillow and pillow-heif where they can, so that the code under test (libvips) does not
also write what it is asked to read. 16-bit colour and CMYK are written by libvips: Pillow cannot.
"""

import io
import struct
import subprocess
import zlib
from pathlib import Path

import numpy as np
import pillow_heif
import pyvips
from PIL import Image, ImageCms

RED, GREEN, BLUE, YELLOW = (220, 30, 30), (30, 200, 30), (30, 30, 220), (230, 220, 30)
PATCHES = (
    (200, 40, 40),
    (40, 180, 60),
    (50, 70, 210),
    (128, 128, 128),
    (230, 180, 140),
    (20, 20, 20),
)
ADOBE_RGB = ((0.64, 0.33), (0.21, 0.71), (0.15, 0.06))
ADOBE_GAMMA = 563 / 256


def arrow() -> np.ndarray:
    """48 wide, 32 high: an arrow pointing up, a colour in each corner, so no turn looks like another."""
    picture = np.full((32, 48, 3), 90, np.uint8)
    picture[:8, :8] = RED
    picture[:8, -8:] = GREEN
    picture[-8:, :8] = BLUE
    picture[-8:, -8:] = YELLOW
    picture[6:26, 22:26] = 250
    picture[6:10, 16:32] = 250
    return picture


def stored_for(upright: np.ndarray, orientation: int) -> np.ndarray:
    """The pixels a camera stores for `upright` when it writes this EXIF orientation."""
    swapped = (1, 0) if upright.ndim == 2 else (1, 0, 2)
    undo = {
        1: lambda a: a,
        2: lambda a: a[:, ::-1],
        3: lambda a: a[::-1, ::-1],
        4: lambda a: a[::-1],
        5: lambda a: a.transpose(swapped),
        6: lambda a: np.rot90(a, 1),
        7: lambda a: a.transpose(swapped)[::-1, ::-1],
        8: lambda a: np.rot90(a, -1),
    }
    return np.ascontiguousarray(undo[orientation](upright))


def exif_bytes(orientation: int) -> bytes:
    exif = Image.Exif()
    exif[274] = orientation
    return exif.tobytes()


def oriented(path: Path, orientation: int, upright: np.ndarray | None = None) -> Path:
    """A JPEG, PNG, TIFF, WebP, AVIF or HEIC (by the name) that shows `upright` through its orientation."""
    pixels = stored_for(arrow() if upright is None else upright, orientation)
    image = Image.fromarray(pixels)
    if path.suffix == ".heic":
        heif = pillow_heif.from_pillow(image)
        heif[0].info["exif"] = exif_bytes(orientation)
        heif.save(path, quality=100, chroma="444", matrix_coefficients=0)
        return path
    options = {
        ".jpg": {"quality": 98, "subsampling": 0},
        ".webp": {"lossless": True},
        ".avif": {"quality": 100, "subsampling": "4:4:4"},
    }.get(path.suffix, {})
    image.save(path, exif=exif_bytes(orientation), **options)
    return path


def matrix_profile(primaries: tuple, gamma: float) -> bytes:
    from photos.profiles import matrix_profile as build

    return build(primaries, gamma=gamma)


def builtin(name: str) -> bytes:
    """One of libvips' own profiles: srgb, p3, cmyk."""
    return bytes(pyvips.Image.profile_load(name))


def patches() -> np.ndarray:
    return np.repeat(np.repeat(np.array([PATCHES], np.uint8), 16, axis=0), 16, axis=1)


def tagged(path: Path, pixels: np.ndarray, profile: bytes | None) -> Path:
    image = Image.fromarray(pixels)
    options = {"quality": 100, "subsampling": 0} if path.suffix == ".jpg" else {}
    if profile is not None:
        options["icc_profile"] = profile
    image.save(path, **options)
    return path


def delta_e(shown: np.ndarray, expected: np.ndarray) -> float:
    """The largest CIEDE2000 difference between two arrays of sRGB values, 0 to 255."""
    labs = []
    for values in (shown, expected):
        data = np.asarray(values, np.float32)
        height, width, bands = data.shape
        # scRGB is linear sRGB.
        linear = np.where(
            data <= 0.04045 * 255, data / 255 / 12.92, ((data / 255 + 0.055) / 1.055) ** 2.4
        )
        linear = np.ascontiguousarray(linear, np.float32)
        image = pyvips.Image.new_from_memory(linear.data, width, height, bands, "float")
        labs.append(image.copy(interpretation="scrgb").colourspace("lab"))
    return labs[0].dE00(labs[1]).max()


def cmyk_values() -> np.ndarray:
    values = (
        (0, 200, 220, 0),
        (200, 0, 180, 10),
        (220, 160, 0, 0),
        (0, 0, 0, 128),
        (20, 60, 80, 0),
    )
    return np.repeat(np.repeat(np.array([values], np.uint8), 16, axis=0), 16, axis=1)


def cmyk_jpeg(path: Path) -> Path:
    image = Image.fromarray(cmyk_values(), mode="CMYK")
    image.save(path, quality=100, icc_profile=builtin("cmyk"))
    return path


def cmyk_as_srgb() -> np.ndarray:
    """What the CMYK patches look like in sRGB, by Pillow's own call of lcms2."""
    source = ImageCms.ImageCmsProfile(io.BytesIO(builtin("cmyk")))
    target = ImageCms.createProfile("sRGB")
    shown = ImageCms.profileToProfile(
        Image.fromarray(cmyk_values(), mode="CMYK"),
        source,
        target,
        renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
        outputMode="RGB",
    )
    return np.asarray(shown)


def srgb_of_linear(values: np.ndarray) -> np.ndarray:
    """IEC 61966-2-1: the sRGB value, 0 to 1, of a linear one."""
    return np.where(values <= 0.0031308, values * 12.92, 1.055 * values ** (1 / 2.4) - 0.055)


def ramp16(path: Path, channels: int) -> Path:
    """Every 16-bit level once, as a 256 x 256 PNG or TIFF."""
    ramp = np.arange(65536, dtype=np.uint16).reshape(256, 256)
    if channels == 3:
        ramp = np.stack([ramp, ramp[::-1], ramp.T], axis=2)
    image = pyvips.Image.new_from_memory(
        np.ascontiguousarray(ramp).data, 256, 256, channels, "ushort"
    )
    image.copy(interpretation="rgb16" if channels == 3 else "grey16").write_to_file(str(path))
    return path


def disc_on_black(path: Path) -> Path:
    """A red disc, opaque, on black that is fully transparent."""
    y, x = np.mgrid[:64, :64]
    inside = (x - 32) ** 2 + (y - 32) ** 2 < 20**2
    picture = np.zeros((64, 64, 4), np.uint8)
    picture[inside] = (200, 40, 40, 255)
    Image.fromarray(picture).save(path)
    return path


def png_chunk(name: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def png_with(path: Path, chunks: bytes, value: tuple = (64, 128, 192)) -> Path:
    """An 8 x 8 RGB PNG of one colour with these chunks before its data."""
    header = struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0)
    rows = (b"\0" + bytes(value) * 8) * 8
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", header)
        + chunks
        + png_chunk(b"IDAT", zlib.compress(rows))
        + png_chunk(b"IEND", b"")
    )
    return path


def cicp(primaries: int, transfer: int) -> bytes:
    return png_chunk(b"cICP", bytes((primaries, transfer, 0, 1)))


def gama(gamma: float) -> bytes:
    return png_chunk(b"gAMA", struct.pack(">I", round(100_000 / gamma)))


def chrm(primaries: tuple, white: tuple = (0.3127, 0.329)) -> bytes:
    values = [white, *primaries]
    return png_chunk(
        b"cHRM", b"".join(struct.pack(">II", round(x * 1e5), round(y * 1e5)) for x, y in values)
    )


def heic_nclx(path: Path, primaries: int, transfer: int, value: tuple = (200, 60, 40)) -> Path:
    """A HEIC or AVIF-style HEIC with its colour as numbers only."""
    pixels = np.full((16, 16, 3), value, np.uint8)
    heif = pillow_heif.from_pillow(Image.fromarray(pixels))
    heif.save(
        path,
        quality=100,
        chroma="444",
        color_primaries=primaries,
        transfer_characteristics=transfer,
        matrix_coefficients=6,
        full_range_flag=1,
    )
    return path


def avif_nclx(path: Path, primaries: int, transfer: int, value: tuple = (200, 60, 40)) -> Path:
    """An AVIF whose `colr` box gives these numbers. Pillow writes the box; the numbers are set here."""
    Image.new("RGB", (16, 16), value).save(path, quality=100, subsampling="4:4:4")
    data = bytearray(path.read_bytes())
    at = data.index(b"colrnclx") + 8
    data[at : at + 4] = struct.pack(">HH", primaries, transfer)
    path.write_bytes(bytes(data))
    return path


def half_jpeg(path: Path) -> Path:
    noise = np.random.default_rng(1).integers(0, 256, (256, 256, 3), np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(noise).save(buffer, "JPEG", quality=95)
    data = buffer.getvalue()
    path.write_bytes(data[: len(data) // 2])
    return path


def huge_header(path: Path, width: int = 60_000, height: int = 60_000) -> Path:
    """A small JPEG whose frame header claims a huge picture."""
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), (1, 2, 3)).save(buffer, "JPEG")
    data = bytearray(buffer.getvalue())
    frame = data.index(b"\xff\xc0")
    data[frame + 5 : frame + 9] = struct.pack(">HH", height, width)
    path.write_bytes(bytes(data))
    return path


def frames() -> list[Image.Image]:
    return [Image.new("RGB", (16, 16), colour) for colour in (RED, GREEN, BLUE)]


def several(path: Path) -> Path:
    """Three pictures in one file: an animated WebP, PNG or GIF, or a TIFF or HEIC with three pages."""
    first, *rest = frames()
    if path.suffix == ".heic":
        heif = pillow_heif.from_pillow(first)
        for frame in rest:
            heif.add_from_pillow(frame)
        heif.save(path)
        return path
    first.save(path, save_all=True, append_images=rest)
    return path


# What a phone or a camera writes and a result must not promise: gain map, container directory, motion photo.
EXTRAS_XMP = b"""<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about=""
 xmlns:hdrgm="http://ns.adobe.com/hdr-gain-map/1.0/"
 xmlns:Container="http://ns.google.com/photos/1.0/container/"
 xmlns:Item="http://ns.google.com/photos/1.0/container/item/"
 xmlns:GCamera="http://ns.google.com/photos/1.0/camera/"
 xmlns:apdi="http://ns.apple.com/pixeldatainfo/1.0/"
 xmlns:HDRGainMap="http://ns.apple.com/HDRGainMap/1.0/"
 xmlns:drone="http://www.dji.com/drone-dji/1.0/"
 xmlns:tiff="http://ns.adobe.com/tiff/1.0/"
 hdrgm:Version="1.0" GCamera:MotionPhoto="1" GCamera:MicroVideo="1" GCamera:MicroVideoOffset="100"
 HDRGainMap:HDRGainMapVersion="65536" apdi:AuxiliaryImageType="urn:com:apple:photo:2020:aux:hdrgainmap"
 drone:GpsLatitude="+12.5" drone:GpsLongtitude="+55.1"
 tiff:Orientation="6" tiff:ImageWidth="4000" tiff:ImageLength="3000">
 <Container:Directory><rdf:Seq>
  <rdf:li rdf:parseType="Resource"><Container:Item Item:Semantic="Primary" Item:Mime="image/jpeg"/></rdf:li>
  <rdf:li rdf:parseType="Resource"><Container:Item Item:Semantic="GainMap" Item:Mime="image/jpeg"/></rdf:li>
 </rdf:Seq></Container:Directory>
</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>"""

CAMERA_TAGS = (
    "-Make=Cam", "-Model=M1", "-LensModel=L1", "-DateTimeOriginal=2020:01:02 03:04:05",
    "-Orientation=6", "-ExifImageWidth=4000", "-ExifImageHeight=3000",
    "-XMP-exif:ExifImageWidth=4000", "-XMP-exif:ExifImageHeight=3000",
    "-GPSLatitude=12.5", "-GPSLatitudeRef=N", "-GPSLongitude=55", "-GPSLongitudeRef=E",
    "-XMP-exif:GPSLatitude=12.5",
    "-IPTC:Keywords=kept", "-IPTC:City=Town", "-IPTC:Country-PrimaryLocationName=Land",
    "-XMP-photoshop:City=Town", "-XMP-photoshop:Country=Land", "-XMP-iptcCore:Location=Square",
    "-XMP-iptcExt:LocationShown={City=Town}", "-XMP-dc:Title=Title",
    "-XMP-GPano:FullPanoWidthPixels=4000", "-XMP-GPano:CroppedAreaLeftPixels=10",
    "-XMP-GPano:ProjectionType=equirectangular",
    "-XMP-xmpMM:History={Action=saved,SoftwareAgent=Other}",
)  # fmt: skip


def exiftool(path: Path, *tags: str) -> Path:
    subprocess.run(
        ["exiftool", "-config", "", "-overwrite_original", "-n", *tags, str(path)],
        check=True,
        capture_output=True,
    )
    return path


def camera_jpeg(path: Path, dpi: int = 300) -> Path:
    """A JPEG with EXIF, GPS, XMP, IPTC, a thumbnail, wrong stored sizes, a gain map and MPF."""
    first = Image.new("RGB", (48, 32), (100, 100, 100))
    gain = Image.new("RGB", (24, 16), (1, 1, 1))
    first.save(path, "MPO", save_all=True, append_images=[gain], xmp=EXTRAS_XMP)
    thumbnail = path.parent / "thumbnail.jpg"
    Image.new("RGB", (16, 12)).save(thumbnail)
    exiftool(
        path, *CAMERA_TAGS, f"-XResolution={dpi}", f"-YResolution={dpi}", "-ResolutionUnit=2",
        f"-ThumbnailImage<={thumbnail}",
    )  # fmt: skip
    thumbnail.unlink()
    return path
