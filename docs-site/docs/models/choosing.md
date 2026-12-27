# Choosing a model

There is no best model for everything. Start from the kind of source, preview, and let a [blind round](../web-app/judging.md) decide.

| Source | Start with | Why |
| --- | --- | --- |
| live-action TV or DVD rips, film, black and white | `span` | made for live action with compression damage |
| drawn animation | `anime` | made for it, and fast |
| interlaced TV, camcorder, home video | `vsr`, or `span` under 360 lines | takes away blocks and ringing while it enlarges |
| noisy sources | `general` | also removes noise |
| a short, badly damaged scene | `seedvr2-3b` | redraws the picture, and can invent detail |
| archive or evidence, where nothing may be added | `lanczos` | a plain resize, which invents nothing |

These starting points come from reading and from what each model was made for. They are not results: the [pilot](../development/untested.md) that would prove them on held-out clips has not been done.

## The families

- **Plain resize** (`lanczos`) is no model. It is the control that every model has to beat.
- **SPAN** (`span`) is a small, fast network for single pictures, trained on live action.
- **Real-ESRGAN** (`anime`, `general`, `x2plus`, `x4plus`) is a family of networks for single pictures. The first two are small and fast. The other two are large and slow, show more detail, and can make up texture.
- **NVIDIA Video Super Resolution** (`vsr`, `vsr-ultra`) is NVIDIA's own effect, under NVIDIA's terms. It is meant for compressed video of at least 360 lines.
- **SeedVR2** (`seedvr2-3b`, `seedvr2-7b`) is a video diffusion model. It looks at up to 57 pictures at once and draws them again in one step. It is for scenes, not episodes.

All but SeedVR2 work on one picture at a time, so fine detail can flicker between pictures. Judge in motion, not on stills.

## What a model cannot do

- Bring back detail that the source does not have. What looks like new detail is a guess.
- Repair faces reliably. OpenUpscale has no face restoration, because it can change who a person looks like.
- Read lettering. Small text can come out as other shapes.
- Beat a proper HD release. If one exists, it is nearly always the better picture.
