# Troubleshooting

Start with this. It changes nothing, and each problem comes with a line that fixes it:

```bash
./openupscale.sh doctor
```

<!-- include: docs/usage.md#when-something-is-wrong -->

## It does not start

| What you see | What to do |
| --- | --- |
| no such image | `./setup-openupscale.sh` |
| `could not select device driver` from Docker | install the NVIDIA Container Toolkit, then restart Docker |
| a card "does not answer" and the queue waits | run `nvidia-smi` on this machine; if it works there, `./openupscale.sh stop`, then `start`, which makes the containers anew ([NVIDIA](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/troubleshooting.html)) |
| the web app is not set up | `./setup-openupscale.sh` |
| a media folder does not exist | mount it, or empty its line in `.env`; Docker refuses a missing folder on purpose |
| the database is still in PostgreSQL 17 | [move it to 18](updating-postgres.md) |
| `Invalid host header` | add the name to `ALLOWED_HOSTS`, or leave that empty |

`./openupscale.sh status` lists the services, and `./openupscale.sh logs api` or `logs worker` shows what they said.

## A video is skipped or refused

| Reason | What to do |
| --- | --- |
| it has the asked height or width already | `--force`, or a larger `--height` |
| the finished file exists | move it away; in the web app, choose **Keep both** |
| another run is making it | nothing: runs on one folder share the work |
| it is HDR | not supported yet |
| the output folder is inside the source or a media folder | choose another with `-o` |

## A photo is refused or fails

| Reason | What to do |
| --- | --- |
| a camera RAW, GIF, JPEG XL, HDR photo or animation | export it as TIFF, PNG or JPEG first ([which files](../photos.md#which-files)) |
| the result would be too large | `--scale 2`, or **Size** 2x |
| transparent, and JPEG was asked for | `png` or `tiff` |
| the runner cannot make photos (`doctor`) | `./setup-openupscale.sh` |

## A video or photo waits

The queue page says why: a card with too little free memory, a card that is switched off, too little disk space, or a paused queue. Photos also wait while a large video model fills the card.

## The picture

| What you see | Try |
| --- | --- |
| comb lines, or stutter in pans | another `--motion`; `bob` for true interlaced video, `ivtc` for film |
| people too wide or too narrow | `--aspect 4:3` or `--aspect 16:9` |
| waxy skin, painted wood or cloth | another model (`span` in place of `anime`), or `--clean grain` |
| square blocks | `--clean deblock` |
| bands in skies | `--bits 10` |
| bright lines along edges | `--clean dehalo` |
| colours that differ a little from an old player | expected: SD colours are converted to BT.709 |

## It is slow

- The first run of a model on a card builds its engine. Later runs do not.
- Compare the speed with [Models measured](../models/measured.md). `x4plus` is slow on any card.
- Look at `nvidia-smi` for other programs on the card. Decoding is on the processor, so a busy one slows the fast models too.
- `--clean denoise` slows the fastest models.
- The log names the engine that ran. PyTorch where you expected TensorRT comes with the reason.

## Asking for help

Paste the output of `./openupscale.sh doctor`, or **Settings**, **Copy a report for help**. Neither holds a password. Read the text before you post it: `doctor` can name your folders.
