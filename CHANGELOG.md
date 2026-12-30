# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/). In plain words, with what is and is not tested:
release notes [0.3.0](docs/releases/v0.3.0.md), [0.2.0](docs/releases/v0.2.0.md), [0.1.1](docs/releases/v0.1.1.md), [0.1.0](docs/releases/v0.1.0.md).

## [Unreleased]

### Added

- `DB_DATA_DIR` keeps the PostgreSQL data in a folder of your choice, for example on a fast disk. Empty: the
  Docker volume, as before.

## [0.3.0] - 2026-12-29

### Added

- `./openupscale.sh photo` makes photos, and folders of them, 2x or 4x: JPEG, PNG, TIFF, WebP, AVIF and HEIC in; JPEG, PNG or TIFF out. Colours, depth, transparency and
  metadata are kept; `--no-location` leaves out where a photo was taken. [Photos](docs/photos.md) says what is kept, converted and dropped.
- A **Photos** section in the web app: upload or choose, set up, preview a part at true size, queue, compare and download. Photos run beside videos on a card that has room.
- Blind rounds of photos on the **Judge** page, and a model for each kind of photo. There is no AI grade for photos.
- Models for photos: `webphoto`, `bhi-dat2`, `anime6b`, `text2hd`, and cleaning first with `--clean jpeg` or `--clean noise`; four more on trial for comparison. `webphoto`
  and `anime6b` can be chosen for videos too, where they are untested.
- `add-model --media photo` or `both` adds a model of your own for photos.
- Upload photos and videos, files or a whole folder, from a computer or a phone. A broken upload goes on where it stopped. No media folder has to be mounted for it.
- Download one finished file, or a batch as a zip.
- `UPLOADS`, `UPLOAD_DIR`, `UPLOAD_MAX_TOTAL_GB` and `UPLOAD_KEEP_DAYS` in `.env`. Uploads are on, bounded to 100 GB, and deleted 7 days after their last use. Setup and `doctor` say so
  when the page is open to your network without a passphrase.
- The logo opens an **About** window: version, links, licences of the models, and a report for help.
- `scripts/photo_bench.py` measures photos on a card.

### Changed

- The web app has **Videos** and **Photos** first, and opens the one you used last. Videos go through the same steps as photos, and both list their results and the batches
  that finished before.
- The queue and the models page hold videos and photos, with a filter.
- ExifTool 13.68 in all images; the worker takes its author's release instead of Ubuntu's 12.76.
- Setup also downloads the photo models (about 320 MB).
- The api container may use 4 GB of memory (2 GB before), to read large photos.
- `upscale` and `preview` refuse a photo and name `photo` instead.

## [0.2.0] - 2026-12-28

### Added

- One command installs and starts the app, without a clone or a build: `curl ... setup-openupscale.sh | bash`.
- The worker is on Docker Hub too. It holds NVIDIA's TensorRT, NPP and `nvidia-vfx`, used only with `NVIDIA_LICENSE_ACCEPTED=yes` in `.env` (setup asks, or
  `--accept-nvidia-license`); without it the `vsr` models are off and the others run in PyTorch.
- The **Models** page says which models cannot run in this installation, and why.
- `scripts/release/check_image.py` refuses a worker image that holds what it may not.

### Changed

- Setup saves the database before it updates a running installation; `doctor` names `logs migrate` when that step failed, and warns of a page open to the network without sign-in. Downloads that stall now end and can be run again.
- **Setup now takes the images from Docker Hub and installs the web app, with every model,** unless you add `--build` (or `--cli` for the command line alone). An installation keeps what it has.
- With the images from Docker Hub, the worker replaces the one built on your machine.
- Where Python has no x264 and x265, as in the published worker, the separate `ffmpeg` program encodes with them.

### Fixed

- A media folder that goes away now holds the queue; it no longer fails every waiting video.
- A video that stops the worker three times is marked failed instead of starting for ever.
- A video whose upscaled name would be too long is left out when queueing, with a message.
- The page finds the api again after its container is made anew, and changes to previews are no longer refused over plain HTTP.
- A graphics card that does not answer now says what to do.

### Removed

- **SeedVR2** (`seedvr2-3b`, `seedvr2-7b`): it made less than one picture a second. Finished work that used it still lists and opens. Its weight files stay in the model store until you delete them.

## [0.1.1] - 2026-12-27

The first public release. The pictures are the same as in 0.1.0.

### Added

- `./setup-openupscale.sh --published` takes the web app's api and page from Docker Hub, in the version of the files here.
- [docs/reproduce.md](docs/reproduce.md): how to repeat every measurement on your own videos.
- [docs/licences.md](docs/licences.md): which images are published, and why the worker is built on your machine.
- The published images name their source and licence, and the **About** box links to the source code.

### Changed

- Setup says that NVIDIA's libraries come under NVIDIA's terms before it asks to go on.
- The documents say plainly that there is no sign-in until a passphrase is set.

### Removed

- Working notes and audits of finished work from `docs/`.

### Fixed

- `scripts/quality.py` finds the model store by itself, and it and `codec_quality.py` say at once when ffmpeg has no libvmaf, as that of
  Ubuntu; `--no-grader` measures without the web app's image.
- `doctor` and `scripts/set_passphrase.sh` looked for images built here when the web app runs on those from Docker Hub.

## [0.1.0] - 2026-12-27

The first release. "Changed", "Removed" and "Fixed" speak to those who used a copy from before it.

### Added

#### Command line

- `openupscale.sh`: setup, info, preview, compare and upscale of a file or folder, to 480, 720, 1080 or 2160 lines. Runs on
  one folder share the work, finished files are skipped, and nothing is written into a media folder.
- `./setup-openupscale.sh` installs the command line or the web app in one go, finds media folders and states download
  sizes. `openupscale.sh doctor` checks the machine and says how to fix what is wrong; help per command.
- Motion detection at five places of a file, with inverse telecine, field match and field-rate deinterlacing.
- Formats: AVI, MKV, MP4, MPG, VOB, 3GP, MTS, M2TS, DV, MOD, TOD, FLV, ASF, WebM, M2V and others, in the web app too.
- `--aspect` for files with the wrong shape; `--force` for videos that are big enough already, which are otherwise skipped.
- Every result is checked for missing pictures, length, sound and subtitles before it gets its name.

#### Models

- SPAN, four Real-ESRGAN models (`anime`, `general`, `x2plus`, `x4plus`), NVIDIA VSR, SeedVR2 and a plain resize as the
  control. A manifest names the source, licence and checksum of every weight file.
- SeedVR2 3B and 7B are for short, badly damaged scenes. They look at up to 57 pictures at once, are very slow, need 22 or
  26 GB of free card memory and can invent detail. Their weights come only on request, but their image makes the installation 5 GB
  larger.
- TensorRT engines for SPAN and Real-ESRGAN, built on first use. One is used only while its pictures match the model in
  full precision; otherwise the next engine takes over and the report says why.
- A model of your own: `./openupscale.sh add-model file.safetensors --name ... --licence ... --source ...` tries one that
  Spandrel can read and keeps it if that works. Only `.safetensors` up to 1 GB.

#### Picture and file

- The picture stays on the graphics card from colour conversion to the encoder and is encoded once. Motion repair and
  turning phone video happen in the same process, which reads the source where it lies.
- HEVC, H.264 or AV1, three measured qualities, 8 or 10-bit, MKV or MP4, original or AAC sound: `--codec`, `--quality`,
  `--bits`, `--container`, `--audio`. AV1 on cards that encode it (RTX 40 and newer; not run on one yet), or on the
  processor with `av1-cpu`. HDR sources, and picture subtitles in MP4, are refused before the model runs.
- `--clean deblock,denoise,dehalo,grain`: clean-up before the model and grain after it, off by default.
- `OPENUPSCALE_DECODE=card` decodes on the graphics card where that gives the same pictures. It is no faster, and the
  card does not notice damaged files, so the processor stays the default.

#### Web app

- Media browser with a gallery (Plex, a file beside the video, or a still frame), search and filters that are kept in the
  address, and an hourly index of the media folders.
- Queue for a video, folder, season or whole show. It says how many videos there are and leaves out those that are HD, done
  or queued. Move to the top, try again, cancel together, pause after the running file; speed, time left and size shown.
- Up to three graphics cards, one worker each (`./setup-openupscale.sh --gpu 0,2`). A card starts work only while enough of
  its memory is free, can be switched off, and can be chosen for a video.
- Blind judging of models: versions without names, in step with the original, side by side or with a wipe. An AI grade of
  every version stays hidden until the scores are saved, never decides and is marked experimental (`AI_GRADE`,
  `AI_GRADE_FACES`).
- Previews of 3 to 15 seconds with up to three settings, with an estimate for the whole file, and the same view for a
  finished file. Kept for a week, at most 20 GB.
- Presets by kind of video, and "Suggest settings", which measures a video and gives reasons. It is never applied by itself.
- Pages for models (download, check, remove) and settings (cards, folders, space, connections, a report for help).
- Optional household sign-in, a file for a home sign-in gate (`docker-compose.gate.yaml`), and a status address and network
  for OpenSuite.
- `scripts/backup.sh` saves the database and puts a saved one back.

#### For contributors

- A documentation site (`docs-site/`) built from the repository's own documents, and
  [docs/handover.md](docs/handover.md) as the place to start.
- Scripts that measure: `bench.py` (speed), `media_matrix.py` (every model, codec and source), `quality.py`,
  `codec_quality.py`, `tool_comparison/` (beside other tools), `inventory.py` (a library).
- Checks at commit, merge and push, a weekly vulnerability scan, issue and pull request templates, and
  `scripts/release/build_push.sh` for the two images that may be published. The workers' image is always built locally.

### Changed

- The default model is `anime`; `realesr-animevideov3` and `realesrgan-plus` now mean `anime` and `x4plus`.
- Files are much smaller: Balanced is 40% of the size before, at a VMAF of 95 against the model's pictures. Make a file
  again to shrink it.
- Colours are 1.2 of 255 brighter than before, which is the correct value: do not compare with older blind rounds.
- Faster since the first runner: `general` by over a quarter and `x2plus` by a fifth; `x4plus` needs over a third less time
  per picture. Every run starts about 3 seconds sooner, and motion is found up to three times faster in long files.
- The web app starts work only while 5 GB of the card are free (**Settings**, at least 1 GB).
- `.env` is the only settings file, and secrets are files in `secrets/`. Run `./setup-openupscale.sh` once to move the
  model store from `config.local`.
- PostgreSQL 18; `scripts/migrate_pg17_to_18.sh` copies an existing database.

### Removed

- The video2x engine and `--no-runner`.

### Fixed

- **Film in NTSC video that leaves pictures out where nothing changes, as XviD and DivX do, keeps its time.** Before, what
  followed such a place came too early for the sound. Upscales of NTSC MPEG-4 film made before this release may have late
  sound: [make them again](docs/models.md#films-with-packets-that-hold-no-picture).
- MPEG-4 video of which more than 2% are packets that only say that nothing changed is no longer refused as incomplete.
- Sound out of step when a file's picture starts later than its sound.
- Interlaced video in which little moves, such as a drawn film on a DVD, kept its comb lines; and with ffmpeg 6.1, which
  Ubuntu 24.04 has, half of the interlaced videos could be taken for shifted fields.
- A video that a phone trimmed without encoding it again is no longer refused after the work is done.
- Video that is 16:9 or 4:3 but for one line, as 624x350 is, becomes exactly 1920 or 1440 wide.
- Rotated video, MP4 subtitles, subtitle fonts, DVD LPCM sound, the colours of SD video at HD size, and names with a colon.
- A failed or interrupted run publishes no cut-off file, a file that appears at the target during a run is never replaced,
  and one damaged picture no longer fails the whole video: it is left out, and the log says so.
- One video with an odd width or height, or with hard edges such as a test card, no longer costs its model TensorRT for
  good. A model that a card has no room for is refused in one line.
- Web app: a database outage or a restart no longer leaves work "running" for ever, a worker that lost its job changes
  nothing any more, several playing videos no longer stop the app, and the queue uses the model that was chosen on Judge.

### Security

- Read-only containers with limits, an API image on Alpine, and a worker image without C headers, `pip` and `uv`.
- Pages of other web sites cannot start work; `ALLOWED_HOSTS` optionally limits the names too. The placeholder database
  password is refused, and a download with a wrong checksum is not installed.
- `scripts/scan_images.sh` fails on HIGH and CRITICAL vulnerabilities and refuses an image that was not built from the
  files here. A hook refuses private addresses, e-mails and credentials at commit.

[Unreleased]: https://github.com/davidamacey/OpenUpscale/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/davidamacey/OpenUpscale/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/davidamacey/OpenUpscale/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/davidamacey/OpenUpscale/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/davidamacey/OpenUpscale/releases/tag/v0.1.0
