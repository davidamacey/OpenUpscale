"""Stands in for the models of the runner (runner/photo_models.py), where there is no card."""

from __future__ import annotations

# Loaded by every Python below this test, before anything else. The top left pixel of a photo says what happens to it.
STAND_IN = """
import os, signal, sys, time, types

class Model:
    tile, margin = 64, 8
    def __init__(self, name):
        self.name, self.scale = name, 1 if name in ("dejpg", "scunet") else 4
    def __call__(self, rgb, scale, exact):
        marks = {tuple(row) for row in (rgb[:20, :20] * 255).round().astype(int).reshape(-1, rgb.shape[2]).tolist()}
        note(f"run {self.name} {scale}")
        if (1, 2, 3) in marks: os.kill(os.getpid(), signal.SIGSEGV)
        if (4, 5, 6) in marks: time.sleep(60)
        if (7, 8, 9) in marks: raise sys.modules["tiles"].NoRoom("the card is full")
        if (10, 11, 12) in marks: raise RuntimeError("CUDA error: an illegal memory access was encountered")
        if (13, 14, 15) in marks and not os.path.exists(os.environ["STAND_IN_LOG"] + ".once"):
            open(os.environ["STAND_IN_LOG"] + ".once", "w").close()
            os.kill(os.getpid(), signal.SIGSEGV)
        if (16, 17, 18) in marks: raise RuntimeError("the model is odd")
        time.sleep(float(os.environ.get("STAND_IN_TAKES", "0")))
        return rgb.repeat(scale, 0).repeat(scale, 1)

def note(line):
    with open(os.environ["STAND_IN_LOG"], "a") as file:
        file.write(line + "\\n")

def photo_model(name, models, catalogue):
    note(f"load {name} {models} {catalogue}")
    if name not in ("x4plus", "webphoto", "lanczos", "dejpg", "scunet"):
        raise ValueError(f"not a model for photos: {name}")
    return Model(name)

def hold_to(gigabytes):
    note("start")
    if os.environ.get("STAND_IN_BROKEN") == "hangs": time.sleep(60)
    if os.environ.get("STAND_IN_BROKEN"): raise RuntimeError("no card")

sys.modules["photo_models"] = types.SimpleNamespace(photo_model=photo_model, hold_to=hold_to)
"""
CRASHES, HANGS, NO_ROOM, CARD_FAULT, CRASHES_ONCE, ODD = (
    (1, 2, 3), (4, 5, 6), (7, 8, 9), (10, 11, 12), (13, 14, 15), (16, 17, 18),
)  # fmt: skip
