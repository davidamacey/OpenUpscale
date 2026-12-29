"""Adding a model and upscaling with it on a card. Runs inside the runner image: scripts/gpu_tests.sh"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import add_model
import numpy as np
import photo_models
import pytest
import torch
import upscale_frames as runner
from job import Job
from safetensors.torch import save_file
from spandrel import ModelLoader
from test_on_card import FRAMES, OPTIONS, clip, pictures, psnr

ABOUT = ("Apache-2.0", "https://example.org/span")
SPAN = Path("/models/2xLiveActionV1_SPAN_490000.pth")


@pytest.fixture
def tensors() -> dict[str, torch.Tensor]:
    state = ModelLoader(device="cpu").load_state_dict_from_file(SPAN)
    return {name: value.clone().contiguous() for name, value in state.items()}


@pytest.fixture
def store(tmp_path: Path) -> Path:
    (tmp_path / "own").mkdir()
    return tmp_path / "own"


def test_an_added_model_makes_the_pictures_of_the_same_built_in_one(tmp_path, store, tensors):
    save_file(tensors, tmp_path / "mine.safetensors")
    engine = add_model.add(tmp_path / "mine.safetensors", store, "Mine", *ABOUT)
    source = clip(tmp_path / "source.mkv")
    made = {}
    for name, options in ((engine, replace(OPTIONS, models=tmp_path)), ("span", OPTIONS)):
        job = Job(source, tmp_path / f"{name}.mkv", name, 1440, 1080, lossless=True)
        report = runner.upscale_file(runner.choose_route(job, options), job)
        assert report["frames"] == FRAMES
        made[name] = pictures(job.target)
    assert report["engine"] == "span"
    assert min(psnr(a, b) for a, b in zip(*made.values(), strict=True)) > 50


@pytest.mark.parametrize("media", ["photo", "both"])
def test_an_added_model_enlarges_a_photo(tmp_path, store, tensors, media):
    save_file(tensors, tmp_path / "mine.safetensors")
    engine = add_model.add(tmp_path / "mine.safetensors", store, "Mine", *ABOUT, media)
    rgb = np.random.default_rng(2).random((96, 120, 3), np.float32)
    own, built_in = (
        photo_models.photo_model(name, models)(rgb, 4, True)
        for name, models in ((engine, tmp_path), ("span", OPTIONS.models))
    )
    assert own.shape == (384, 480, 3)
    np.testing.assert_allclose(own, built_in, atol=1e-4)


def test_what_is_no_working_model_is_refused(tmp_path, store, tensors):
    pickled = tmp_path / "pickle.safetensors"
    pickled.write_bytes(SPAN.read_bytes())
    unknown = tmp_path / "unknown.safetensors"
    save_file({"layer": torch.zeros(3)}, unknown)
    noise = tmp_path / "noise.safetensors"
    save_file({name: torch.full_like(v, np.nan) if v.is_floating_point() else v
               for name, v in tensors.items()}, noise)  # fmt: skip
    for file, said in ((pickled, "loaded"), (unknown, "loaded"), (noise, "proper picture")):
        with pytest.raises(add_model.Refused, match=said):
            add_model.add(file, store, "Mine", *ABOUT)
    assert list(store.iterdir()) == []
