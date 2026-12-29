# Research index

Decisions and order of work live in [../roadmap.md](../roadmap.md); the test method in [../testing.md](../testing.md).
The documents here are the evidence behind them.

| Document | Covers | Standing |
| --- | --- | --- |
| [openprocessor-tv-restoration.md](openprocessor-tv-restoration.md) | motion, geometry, colour, tape, products, models, hardware, pilot design, NVIDIA options, video generators | main report, 25 December version; section 2 shortened |
| [pipeline_landscape.md](pipeline_landscape.md) | how other upscalers move frames, convert to TensorRT and use several GPUs; what to adopt | survey, 26 December |
| [models-2026-12.md](models-2026-12.md) | how to actually run NVIDIA VSR, SPAN and Real-ESRGAN; DV and phone video; runner design | newest on integration |
| [image-models-2026-12.md](image-models-2026-12.md) | models for photos, scans and drawings; licences; the bake-off | newest on still pictures, 28 December; nothing was run |
| [nvidia.md](nvidia.md) | NVIDIA options in short | summary |
| [market-2026-12.md](market-2026-12.md) | models and tools survey | background |
| [video2x-upscaling-research.md](video2x-upscaling-research.md) | March 2026 video2x notes | old |

## Where the main report is out of date or differs

| Report says | Current position |
| --- | --- |
| SPAN licence terms conflict | settled: Apache-2.0 since 2026-07-31 (models-2026-12) |
| RTX Video SDK: a preview option | Windows only (models-2026-12) |
| NVIDIA VSR needs SDK access through NGC | the `nvidia-vfx` Python wheel installs without an account, and runs here since 2026-12-26 |
| First GPU baseline is trtvideo | Spandrel first: a large collection easily has 190 frame sizes and trtvideo needs one engine per size |
| A Rust service wraps the workers | Python runner first to choose models, then Rust with TensorRT and CUDA (roadmap stage 6) |
| Hardware readings from 2025 | two A6000s and a 3080 Ti seen on 2026-12-24 |
