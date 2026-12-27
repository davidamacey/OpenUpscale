"""The parts of scripts/tool_comparison/compare.py that run inside the model runner image.

video:    the runner as it is, but with the model in full precision: the reference pictures.
tensors:  some of the clip's pictures and the model's own results, for in_trtvideo.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, "/app")

import av
import engines
import torch


def full_precision(name: str, models: Path) -> engines.Torch:
    torch.backends.cudnn.allow_tf32 = False
    return engines.Torch(engines.load_model(models / engines.SPANDREL_WEIGHTS[name]), "fp32")


def video(arguments: list[str]) -> int:
    """arguments: those of upscale_frames.py."""
    import upscale_frames

    engines.spandrel_engine = lambda name, options, *_: full_precision(name, options.models)
    sys.argv = ["upscale_frames.py", *arguments]
    return upscale_frames.main()


def pictures(clip: Path, every: int) -> list[torch.Tensor]:
    import colour
    from on_card import planes

    found = []
    with av.open(str(clip)) as container:
        for number, frame in enumerate(container.decode(video=0)):
            if number % every:
                continue
            data, parts = planes(frame)
            flat = torch.from_numpy(data.copy()).cuda()
            y, u, v = (flat[at : at + h * w].view(h, w).float() for at, h, w in parts)
            found.append(colour.to_rgb(torch, y, u, v, "bt601", False)[None])
    return found


@torch.no_grad()
def save_tensors(clip: Path, name: str, every: int, folder: Path) -> None:
    """Some of the clip's pictures, and what the model in full precision makes of them."""
    import numpy as np
    from checked import FLAT

    rgb = [picture for picture in pictures(clip, every) if picture.std() >= FLAT]
    reference = full_precision(name, Path("/models"))
    folder.mkdir(exist_ok=True)
    np.save(folder / "inputs.npy", torch.cat(rgb).cpu().numpy())
    np.save(folder / "reference.npy", np.stack([reference(p)[0].cpu().numpy() for p in rgb]))


def main() -> int:
    command, *arguments = sys.argv[1:]
    if command == "video":
        return video(arguments)
    clip, name, every, folder = arguments
    save_tensors(Path(clip), name, int(every), Path(folder))
    return 0


if __name__ == "__main__":
    sys.exit(main())
