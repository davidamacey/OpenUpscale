"""OpenUpscale web app backend."""

import sys
from pathlib import Path

# photos/ is beside backend/, in the repository and in the images.
_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.append(_ROOT)
