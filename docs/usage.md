# Using OpenUpscale

This page is about installing, videos and the web app. Photos have [a page of their own](photos.md).

## Install

`./setup-openupscale.sh` checks the machine, says what it will download and how big it is, then installs only what is missing. Run it again at any time. The images come from [Docker Hub](#published-images) and nothing is built. With `--build` they are built on your machine; after updating the code, add `--rebuild` to build them again. Settings are saved only when the whole run succeeds.

| Installed | Download | On disk |
| --- | --- | --- |
| web app and command line (images from Docker Hub) | 7 GB | 13 GB |
| model weights: video, photo and AI grade (without the web app 470 MB) | 740 MB | 740 MB |
| or, with `--build`: the model runner and the app built here | 9 GB | 16 GB |

For scripts, add `--yes` (nothing is asked) and give the choices as options:

```bash
./setup-openupscale.sh --yes --media /mnt/media --movies /mnt/films --port 5480
```

`--media DIR` looks for `tv`, `movies`, `home` and `pictures` folders inside `DIR`. A kind that is not found gets an empty folder, so no file needs editing. `--models-dir DIR` puts the weights elsewhere. `--dry-run` shows the downloads and changes nothing.

Docker, the NVIDIA driver, the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html) and ffmpeg need administrator rights, so setup does not install them: it says which is missing and how to add it.

## When something is wrong

`./openupscale.sh doctor` checks ffmpeg and NVENC, Docker and its NVIDIA runtime, the GPUs and their free memory, images and whether they can make photos, weights, disk space and the web app. Every problem comes with a fix line.

## What it does

- Keeps the picture's shape (4:3 becomes 1440x1080, with no black bars baked in).
- Restores how frames were stored: inverse telecine for film, field-rate deinterlacing for interlaced video.
- Copies audio, subtitles, fonts and chapters, converting only sound and subtitles that the new file type cannot hold.
- Never modifies source files, and refuses to write inside the source folder or a media folder named in `.env`.
- Checks each file (pictures, length, sound and subtitle tracks) before giving it its name, and skips finished files. Several runs on one folder, one per card, share the work.
- Leaves videos alone that have the asked height or width already; `--force` upscales them anyway.

## What to expect

- Preview before a long run. The default model was made for animation: on live action it sharpens edges and removes noise, but can make skin, wood and fabric look smooth or painted and can distort small text.
- Speed depends on the model. From 640x480 to 1080p an RTX A6000 finishes a film or a show in less time than it plays with `span`, `anime` and `general`, and takes longer with `x2plus` and much longer with `x4plus`. True interlaced video has twice the pictures. See the [measured speeds](models.md#speed-and-size). The first run of a model on a card takes up to two minutes longer, once.
- Some files have the wrong shape in them, so that people look too wide or too narrow: `--aspect 4:3` or `--aspect 16:9` corrects it. A video that is one line off 16:9 or 4:3, as 624x350 is, gets the exact shape by itself; one that is further off keeps its own, and so may come out as 1944x1080.
- Motion detection is automatic but not infallible. Check `info` and a preview; override with `--motion`.

## A model of your own

`./openupscale.sh add-model model.safetensors --name "Mine 2x" --licence CC-BY-4.0 --source https://example.org/mine` adds an upscaling model that [Spandrel](https://github.com/chaiNNer-org/spandrel) can read. It is copied, run on a test picture, and kept only if the result is a proper picture and it needs no more than 4.5 GB of graphics memory. The command prints its id, here `own-mine-2x`, for `--model` and `compare --models`. `--media photo` or `--media both` makes it a model for [photos](photos.md) (`--engine own-mine-2x`); without it, it is for videos. The web app lists it by itself, for blind rounds, previews and the queue.

- Only `.safetensors`, up to 1 GB. Other formats can run code when they are opened.
- It runs in PyTorch in full precision, so it is slower than a built-in model of the same size.
- To remove one, delete its two files from `own/` in the model store, when nothing in the queue needs it.

## The finished file

The default is HEVC, 8-bit, balanced quality, in MKV with the original sound and subtitles. To change it:

| Option | Values | Good to know |
| --- | --- | --- |
| `--codec` | `hevc`, `h264`, `av1`, `av1-cpu` | HEVC, on the card: small. H.264 plays anywhere and is a third larger. AV1 needs an RTX 40 or newer card; others write HEVC and say so, and the web app does not offer it without such a card. `av1-cpu` makes AV1 on the processor: slow, and often no smaller than HEVC |
| `--quality` | `smaller`, `balanced`, `best`, or a number | the number is the encoder's own, lower is better, and differs per codec |
| `--bits` | `8`, `10` | 10 has much less banding at the same size, for players from about 2017 on; not with H.264 |
| `--container` | `mkv`, `mp4` | MP4 turns text subtitles into its own kind and cannot hold those of DVD and Blu-ray |
| `--audio` | `copy`, `aac` | copied sound is converted only when the file type cannot hold it |

`./openupscale.sh encoders` tries what this machine can encode. HDR video is refused for now: its colours would come out wrong.

The three quality words were measured: Balanced makes files of 40% of the size it made before 27 December 2026. What each codec costs, and why these settings: [encoding.md](encoding.md).

## Cleaning up

Four filters around the model, all off by default. Each has one strength.

| `--clean` | When | What it does |
| --- | --- | --- |
| `deblock` | square blocks from strong compression (most `.avi` rips) | softens the 8-pixel grid, before the model |
| `denoise` | tape or film noise | takes away light noise and a little fine texture, before the model; slows the fastest models |
| `dehalo` | bright or dark lines along edges, from sharpening | undoes part of the sharpening, before the model; softens a picture without halos |
| `grain` | faces and walls look too smooth or plastic | adds light grain to the finished picture; the file becomes about half as large again, and the speed stays the same |

```bash
./openupscale.sh preview episode.avi --clean deblock,denoise
```

The order in which you name them does not matter. `compare` gives every model the same clean-up, so two clean-ups are compared with two previews, or side by side in the web app. The strengths were set by measuring a few clips with known damage and have not been judged by eye yet.

## Web app

```bash
./openupscale.sh start   # then open http://127.0.0.1:5480
./openupscale.sh status
./openupscale.sh logs api
./openupscale.sh stop
```

What belongs to the machine is in `.env`, the only settings file, which setup writes (`.env.example` explains each); the command line takes its model store from there too. What you prefer (the preset to start with, how much disk space and card memory to keep free) is on the **Settings** page. A media folder you do not have stays empty and is not shown. Secrets are files in `secrets/`, readable only by you; `scripts/make_secrets.sh` creates them and moves values that an earlier version kept in `.env`. Keep a copy of `secrets/`: the database password cannot be shown again. To have [OpenSuite](https://github.com/davidamacey/OpenSuite) check the app, add `docker-compose.suite.yaml` to `COMPOSE_FILE`.

### Who can open it

The page listens on this machine only, and asks nobody to sign in. `APP_BIND=0.0.0.0` in `.env` opens it to your home network, where anybody can then use it, see your videos and photos, upload files and download them: set a passphrase first (below). It is made for a home network: do not put it on the internet.

It opens by the address of the machine or by any name, and other apps and scripts can call it. Only changes that a page of another web site asks for are refused. A reverse proxy must therefore pass on the `Host` it was asked for, or send `X-Forwarded-Host`.

Without sign-in, a web site could still point its own name at your machine and read what the app shows (DNS rebinding). To stop that too, list the names you use in `ALLOWED_HOSTS`; addresses, short names and `.local` names always work.

To ask for a passphrase, one for the household:

```bash
scripts/set_passphrase.sh          # --off turns it off again
docker compose restart api
```

It covers every page, picture and video. A sign-in lasts 30 days (`SESSION_MAX_AGE_S`), and a new passphrase signs everybody out. On plain HTTP the passphrase crosses your network unencrypted.

Behind a home sign-in gate (a reverse proxy that signs people in), use `docker-compose.gate.yaml` instead: add it to `COMPOSE_FILE` and set `GATE_DOMAIN` and `GATE_SECRET_FILE`. The gate must create the network `gate_openupscale`, serve `https://upscale.<GATE_DOMAIN>` from `openupscale-frontend:8080`, and send its secret in the `X-Gate-Secret` header. The app then answers nobody else.

### Uploading and downloading

**Upload**, in the first step of **Videos** and **Photos**, takes files or a whole folder from the computer or phone that shows the page. No media folder has to be mounted for that. They are sent in parts: when the connection breaks, it goes on by itself, and after a reload you choose the same files again and only the rest is sent. Keep the page open until all of it has arrived; the other pages of the app can be used meanwhile.

A file is looked at before it is used, and its content decides what it is, not its name. What cannot be read is deleted and named in the list with the reason; the others go on.

| Bound | Default | Where to change it |
| --- | --- | --- |
| Uploads on or off | on | `UPLOADS` in `.env` |
| All uploads together | 100 GB | `UPLOAD_MAX_TOTAL_GB` |
| How long an upload is kept | 7 days after its last use, and never deleted while a job, a preview or a blind round needs it. A file that did not arrive in full is kept for one day | `UPLOAD_KEEP_DAYS` |
| Where they are | `./uploads`, outside the media folders and the output folder | `UPLOAD_DIR` |
| Free space that stays | 10 GB | **Settings** |
| One upload | 5,000 files; a photo of up to 1 GB | fixed |
| Batches downloaded as a zip at the same time | 2 | fixed |

**Download** on a finished job saves its file, and **Download all** saves a batch as one zip file. The finished files also stay in the output folder: deleting an upload leaves them there, unless you tick that they go too. A photo that is part of a blind round without scores cannot be downloaded until the round is scored.

Whoever can open the page can upload, see what others uploaded, and download: on a network you share, [set a passphrase](#who-can-open-it) or turn uploads off.

### Finding videos

Press `/` on **Videos**, **Judge** or **Queue** and type: every word must match, in the title, the show, the episode (`S07E03`, `s7e3` or `7x03`) or the path. Filters narrow the list by type (media folder), resolution (SD is up to 576 lines) and whether an upscale exists. The address keeps the search, so it can be bookmarked or sent.

The app reads the media folders every hour, and at **Look for new videos**. The first time takes about ten minutes for 5,000 files; what has been read can be searched at once. A folder that is empty or cannot be read, such as a share that is away, keeps its videos in the index.

### Settings for a video

**Suggest settings** on a video looks at a few seconds in five places and says which preset and clean-up to start with, and why: no colour, interlaced, blocks or noise that stand out. It takes some seconds, uses no graphics card, and changes nothing until you press **Use these**. It cannot tell a cartoon from live action, and it does not choose a model: the preset uses the one you judged best, or its suggestion. **Clean-up** under "Change settings" has the four filters above; they can be saved in a preset and compared in a preview.

### The queue

The page shows what runs now with its speed and time left, what waits in its order, and what is finished. A waiting video can go to the top; a failed or cancelled one can be tried again with the settings it had, and starts from the beginning. Videos queued together can be cancelled together.

Photos are in the same queue, which can show videos, photos or both. A card makes photos beside a video when it has room: at least 3 GB free, or more when **Card memory to find free** says so. So next to a large video model, photos wait.

**Pause after this file** lets the running file finish and starts no other, also after a restart. Previews, blind rounds and the smoke test do not wait for the queue: they run before the next video. No video or photo starts while less than 10 GB are free in the output folder; **Settings** changes that.

**More than one graphics card.** One card is the default. `./setup-openupscale.sh --gpu 0,2`, then `./openupscale.sh start`, gives the web app up to three, and each makes a video of its own at the same time. The numbers are those of `nvidia-smi`, and each card has its own worker with up to `WORKER_MEM_LIMIT` of memory. A card starts something new only while it has 5 GB of memory free (**Settings** changes that), so other programs on it are waited for, not crowded; the page says what a card waits for. **Settings** also switches a card off without a restart: it finishes its work and takes nothing new. A video can be given to one card under "Change settings"; otherwise the first free one takes it.

### Plex

Plex is optional. Without it the browser uses pictures beside the videos, or a still frame. Plex titles can be searched too, from the next hourly load of its library. For titles and artwork, set `PLEX_URL` and `PLEX_TOKEN` in `.env` and run `scripts/make_secrets.sh`, which moves the token to `secrets/plex_token`; then `docker compose up -d` and `docker compose restart api`.

### Backups

`scripts/backup.sh` saves the database (your scores, chosen models, video and photo presets and the queue) to `results/backups/` while the app runs; `scripts/backup.sh --restore FILE` puts one back and saves the present one first. Copy the folder to another disk, and `secrets/` and `.env` with it. Uploaded files are not in it: they are in `UPLOAD_DIR` and are deleted some time after their last use anyway.

### Published images

Setup takes the images from Docker Hub, in the version of the files you have, for the web app and the command line, and downloads the models (about 740 MB; without the web app 470 MB). It adds
`docker-compose.prod.yml` to `COMPOSE_FILE` in `.env` and sets `IMAGE_TAG`. `--build` builds the images on your machine instead. An installation keeps what it was set up with, so an update never switches it.

Run by `curl ... | bash`, it first downloads the files that run a release into `./openupscale` (`--dir DIR` chooses another folder) and starts the app at the end (`--no-start` does not).
Options follow `bash -s --`, for example `... | bash -s -- --yes --media /mnt/media`.

The worker image holds NVIDIA's TensorRT, NPP and `nvidia-vfx`, which are off until you accept NVIDIA's terms: setup asks, `--accept-nvidia-license` answers yes, and the setting is
`NVIDIA_LICENSE_ACCEPTED` in `.env`. Without it the `vsr` models are off and the others run in PyTorch, which is slower for most ([licences](licences.md)).

### Updating from PostgreSQL 17

Versions before 2026-12-26 kept the database in PostgreSQL 17. After updating:

```bash
./setup-openupscale.sh             # add --rebuild if you build the images
scripts/migrate_pg17_to_18.sh      # stops the app, copies the database, compares the row counts
./openupscale.sh start
```

The old volume `openupscale_postgres_data` is kept, and a dump is saved in `results/backups/`. Delete both when you are satisfied. If the copy fails, only the new volume is removed.

### Checking the images

`scripts/scan_images.sh` fails on HIGH and CRITICAL vulnerabilities, using [Trivy](https://trivy.dev). Accepted findings are in `scripts/release/`, each with a reason and a date (`exp:`, 90 days out): past it the scan fails until the line is checked again. Try newer base image digests at every release. An image that was not built from the files you have is refused, since the scan would say nothing about them: build with `scripts/build_images.sh` (or `./setup-openupscale.sh --rebuild`), not with `docker compose build`, which leaves no mark.
