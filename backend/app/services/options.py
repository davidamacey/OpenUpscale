"""Every fixed choice of the forms, with its words, and what the worker's encoders can do."""

from __future__ import annotations

from typing import get_args

from sqlalchemy.orm import Session

from app import schemas
from app.repositories import state
from app.services.errors import Invalid

CANNOT = "the worker cannot encode it"

# value: (label, help)
SOURCE_KINDS = {
    "live-action": ("Live action", "Television and DVD rips with people in them."),
    "film": ("Film", "Shot on film, 24 frames a second."),
    "interlaced": ("Interlaced", "Television or camcorder with comb lines in motion."),
    "black-and-white": ("Black and white", "Old films and shows without colour."),
    "animation": ("Animation", "Drawn cartoons and anime."),
    "home-video": ("Home video", "Your own recordings: tape, camcorder or phone."),
}
MOTIONS = {
    "auto": ("Detect automatically", "Looks at the frames and picks one of the others."),
    "progressive": ("Progressive", "Whole frames: nothing to repair."),
    "ivtc": ("Inverse telecine", "Film that was spread over 30 frames a second."),
    "match": ("Field match", "Whole frames stored as mixed fields."),
    "bob": ("Deinterlace (bob)", "Real interlaced video: one frame for each field."),
}
ASPECTS = {
    "source": ("As the file says", "Right for nearly every video."),
    "4:3": ("4:3", "For a file that looks too wide: the whole picture becomes 4:3."),
    "16:9": ("16:9", "For a file that looks squeezed: the whole picture becomes 16:9."),
}
CLEANUPS = {
    "deblock": ("Deblock", "Softens the square blocks of strongly compressed files."),
    "denoise": ("Light denoise", "Takes away tape and film noise, and a little fine texture."),
    "dehalo": ("Dehalo", "For bright or dark lines along edges. Softens a picture without them."),
    "grain": ("Grain", "For faces and walls that look too smooth. Makes the file much larger."),
}
CODECS = {
    "hevc": ("HEVC (H.265)", "Small files. Plays on most devices from 2016 on."),
    "h264": ("H.264", "Plays everywhere. Larger files."),
    "av1": ("AV1", "Smallest files. Slow: encoded on the processor."),
}
QUALITIES = {
    "smaller": ("Smaller", "Fine for most old video."),
    "balanced": ("Balanced", "Hard to tell from the best."),
    "best": ("Best", "Keeps every detail. The largest files."),
}
BIT_DEPTHS = {
    8: ("8-bit", "Like the source and the model."),
    10: ("10-bit", "Can reduce banding in skies and shadows. Adds no detail."),
}
CONTAINERS = {
    "mkv": ("MKV", "Keeps every audio track and subtitle."),
    "mp4": (
        "MP4",
        "For phones, browsers and Apple devices. Cannot keep DVD and Blu-ray subtitles.",
    ),
}
AUDIO = {
    "copy": ("Keep the original", "Changed only if the file type cannot hold it."),
    "aac": ("Convert to AAC", "Plays everywhere."),
}
ON_EXISTING = {
    "skip": ("Skip the video", "The finished file stays as it is."),
    "keep_both": ("Keep both", "The new file gets a number in its name."),
}
RESOLUTIONS = {
    "sd": ("SD (up to 576p)", ""),
    "hd": ("HD (up to 1080p)", ""),
    "uhd": ("Above 1080p", ""),
}
JOB_STAGES = {
    "preparing": ("Looking at the video", ""),
    "repairing": ("Repairing motion", ""),
    "upscaling": ("Upscaling", ""),
    "writing": ("Writing the file", ""),
}
DEFAULTS = schemas.OutputSettings()


def _choices[C: schemas.Choice](kind: type[C], words: dict, default: object = None) -> list[C]:
    return [
        kind(value=value, label=label, help=text, default=value == default)
        for value, (label, text) in words.items()
    ]


def _statuses(kind: type[schemas.Choice], values: tuple[str, ...]) -> list:
    return _choices(kind, {value: (value.capitalize(), "") for value in values})


def usable(session: Session) -> dict[str, list[int]] | None:
    """The bit depths that passed their trial on every card, by codec: any of them may get the job. None while no
    worker has said."""
    tried = [row.encoders for row in state.workers(session) if row.encoders is not None]
    if not tried:
        return None
    works = [{(e["codec"], e["bits"]) for e in found if e["works"]} for found in tried]
    both = set.intersection(*works)
    return {codec: [bits for bits in BIT_DEPTHS if (codec, bits) in both] for codec in CODECS}


def _codecs(session: Session) -> list[schemas.CodecChoice]:
    tried = usable(session)
    found = _choices(schemas.CodecChoice, CODECS, DEFAULTS.codec)
    for codec in found:
        known = [8] if codec.value == "h264" else list(BIT_DEPTHS)
        codec.bit_depths = known if tried is None else tried[codec.value]
        if not codec.bit_depths:
            codec.supported, codec.reason = False, CANNOT
    return found


def require_encoder(session: Session, chosen: schemas.OutputSettings) -> None:
    tried = usable(session)
    if tried is not None and chosen.bit_depth not in tried[chosen.codec]:
        label = f"{chosen.bit_depth}-bit {CODECS[chosen.codec][0]}"
        raise Invalid(f"the worker cannot encode {label}: choose another codec")


def listing(session: Session) -> schemas.Options:
    return schemas.Options(
        source_kinds=_choices(schemas.SourceKindChoice, SOURCE_KINDS),
        motions=_choices(schemas.MotionChoice, MOTIONS, "auto"),
        aspects=_choices(schemas.AspectChoice, ASPECTS, "source"),
        cleanups=_choices(schemas.CleanupChoice, CLEANUPS),
        heights=_choices(
            schemas.HeightChoice,
            {height: (f"{height}p", "") for height in get_args(schemas.Height)},
            1080,
        ),
        codecs=_codecs(session),
        qualities=_choices(schemas.QualityChoice, QUALITIES, DEFAULTS.quality),
        bit_depths=_choices(schemas.BitDepthChoice, BIT_DEPTHS, DEFAULTS.bit_depth),
        containers=_choices(schemas.ContainerChoice, CONTAINERS, DEFAULTS.container),
        audio=_choices(schemas.AudioChoice, AUDIO, DEFAULTS.audio),
        on_existing=_choices(schemas.OnExistingChoice, ON_EXISTING, "skip"),
        resolutions=_choices(schemas.ResolutionChoice, RESOLUTIONS),
        round_statuses=_statuses(schemas.RoundStatusChoice, get_args(schemas.RoundStatus)),
        job_statuses=_statuses(schemas.JobStatusChoice, get_args(schemas.JobStatus)),
        job_stages=_choices(schemas.JobStageChoice, JOB_STAGES),
    )
