"""Where to start for a video: a preset and clean-up, each with its reason.

The measurements are those of the source (grader/source.py). The AI grade has no part in this, and no model is named:
the preset uses the one judged best for its kind, as always.
"""

from __future__ import annotations

from collections.abc import Mapping

from app import schemas
from app.services import presets

# Starting values, from 28 files of one library: MPEG-4 rips measured 1.5 to 3.1 and H.264 mostly 1.1 to 1.5.
BLOCKY = 2.0
# 11 clips measured 0.26 to 0.79, and 0.95 or more with light noise added.
NOISY = 0.9
# Black-and-white shows measured 0.0 to 0.3, and the palest in colour 1.5.
COLOURLESS = 1.0
OTHERWISE = "live-action"
HOME = "home-video"

MOTION = {
    "progressive": "The frames are whole: there is no motion to repair.",
    "ivtc": "Film that was spread over 30 frames a second. The motion setting finds and repairs that by itself.",
    "match": "Whole frames stored as mixed fields. The motion setting finds and repairs that by itself.",
}
UNKNOWN = (
    "A cartoon cannot be told from live action by measuring: choose Cartoon yourself if it is one."
)


def _preset(root: str, found: Mapping) -> tuple[str, str]:
    """Its id and why. The kind of source goes before the folder it is in."""
    by_folder = next((row for row in presets.built_in().values() if root in row.roots), None)
    colour = found["colour"]
    if colour is not None and colour < COLOURLESS:
        return "black-and-white", "There is no colour in it."
    if found["motion"] == "bob":
        why = "It is interlaced: moving edges have comb lines."
        # Camcorders are too, and that preset is made for them.
        return (HOME if by_folder and by_folder.id == HOME else "interlaced"), why
    if by_folder:
        return by_folder.id, f"It is in the {root} folder, which starts with {by_folder.name}."
    return OTHERWISE, "Nothing about it asks for another preset."


def suggest(root: str, found: Mapping) -> schemas.Suggestion:
    preset, why = _preset(root, found)
    cleanup, reasons = [], [why]
    if found["motion"] in MOTION:
        reasons.append(MOTION[found["motion"]])
    if found["blockiness"] is None or found["noise"] is None:
        reasons.append("The pictures looked at are too dark to measure blocks and noise.")
    else:
        if found["blockiness"] >= BLOCKY:
            cleanup.append("deblock")
            reasons.append("Square blocks from strong compression stand out: deblock softens them.")
        if found["noise"] >= NOISY:
            cleanup.append("denoise")
            reasons.append("It is noisy, which a model can take for detail: try light denoise.")
        if not cleanup:
            reasons.append("Neither blocks nor noise stand out: no clean-up is needed.")
    return schemas.Suggestion(preset_id=preset, cleanup=cleanup, reasons=[*reasons, UNKNOWN])
