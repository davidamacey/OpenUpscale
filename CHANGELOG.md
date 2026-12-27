# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Fixed

- Interlaced video in which little moves, such as a drawn film on a DVD, was taken for progressive and kept its comb
  lines. A file that says it is interlaced now needs far fewer combed pictures to be deinterlaced.
- A video that was trimmed without being encoded again, as phones do, is no longer refused after the work is done: the
  pictures that the trim hides were counted as missing.
- Video that is 16:9 or 4:3 but for one line, as 624x350, 624x352 and 720x404 are, becomes exactly 1920 or 1440 wide
  instead of 1926, 1914 or 1924.
- Film in NTSC video that leaves pictures out where nothing changes, as XviD and DivX do, keeps its time: what followed
  such a place came too early for the sound, and a file that lost more than 2 seconds so was refused at the end.
- MPEG-4 video of which more than 2 % are packets that only say that nothing changed is no longer refused as incomplete.
- `anime` keeps most of its speed on a card where a video with hard edges, such as a test card, has switched off its
  fastest engine: the next one uses TensorRT too.
- A model that a card has no room for is refused in one line instead of a Python trace.

### Added

- A documentation site (`docs-site/`), built from the documents and data files in the repository.
- [docs/handover.md](docs/handover.md) for whoever works on the code next, and [docs/sources.md](docs/sources.md) on which
  videos are worth upscaling. Notes about one private collection and the imported lab kit are gone.
- Fixed: with ffmpeg 6.1, which Ubuntu 24.04 has, half of the interlaced videos could be taken for shifted fields,
  because ffmpeg crashed while they were measured. A measurement that fails now counts as interlaced.
- `scripts/backup.sh` saves the web app's database and puts a saved one back.
- For a public repository: issue and pull request templates, a hook against private addresses, e-mails and credentials,
  Dependabot, and a weekly vulnerability scan in CI. `scripts/release/build_push.sh` builds, scans and (with `--push`)
  uploads the api and frontend images, which `docker-compose.prod.yml` uses; the workers are always built locally.
- Your own upscaling model: `./openupscale.sh add-model file.safetensors --name ... --licence ... --source ...` tries a
  model that Spandrel can read on a test picture and keeps it if that works. It can then be used on the command line, in
  blind rounds, previews and the queue. Only `.safetensors` up to 1 GB; it runs in PyTorch in full precision.
- Web app: queue a whole season or show from one of its videos (Videos, search, **What to queue**). Before a season,
  show or folder is queued the app says how many videos there are, and leaves out those that are HD already, have an
  upscale or are in the queue; switch that off to take every video.
- SeedVR2 3B and 7B, for short, badly damaged scenes: models that look at up to 57 pictures at once and redraw them.
  Very slow (about 0.9 and 0.8 pictures a second at 1440x1080 on an RTX A6000) and only for cards with 22 or 26 GB of memory free;
  the web app gives them to no other card, and they are in no default list. They can invent detail. Their weights are
  downloaded only on request, and their own image makes the installation 5 GB larger.
- Fixed: the speed that a run reports left out the wait for the first picture it counted.
- `--clean deblock,denoise,dehalo,grain`: clean-up before the model and grain after it, one strength each, off by default.
  In the web app per video, folder or preset, and in previews. Grain is encoded with the picture, in every codec, and is
  as coarse as it must be for the encoder to keep it.
- Web app: "Suggest settings" measures a video and names a preset and clean-up with the reasons. It is never applied by
  itself and chooses no model.
- Changed: files are much smaller. Balanced is now 40% of the size before at a VMAF of 95 against the model's pictures,
  and Smaller and Best were measured too (`docs/encoding.md`). Make a file again to shrink it.
- AV1 on graphics cards that encode it (RTX 40 and newer), found out by trying; other cards write HEVC and say so. Not yet
  run on such a card. AV1 on the processor is now `--codec av1-cpu`. Settings and `doctor` say what each card encodes.
- Web app: up to three graphics cards, one worker each (`./setup-openupscale.sh --gpu 0,2`); one card stays the default.
  A card works only while enough of its memory is free, can be switched off in Settings, and can be chosen for a video.
  The versions of a blind round are made on every free card. A restarted worker takes back only its own work.
- Changed: a video, round or preview now waits until 5 GB of the card are free (Settings, at least 1 GB); before, the
  card's memory was not looked at unless asked.
- Web app: the shape of the picture (4:3 or 16:9) can be set for files that have it wrong, per video, folder or preset.
- Safer runs: results are checked for lost time, sound and subtitles; nothing is written into a media folder; two runs on
  one folder share the work; free disk space is checked first; videos of one name are never taken for each other.
- `--aspect` for files with the wrong shape, `--force` for videos that are big enough already (now skipped), and more
  formats: VOB, 3GP, MTS, M2TS, DV, MOD, TOD, FLV, ASF, WebM and M2V, also in the web app.
- Fixed: a preview of a short video, `preview --dry-run` deleting the last preview, fonts of subtitles being dropped, and
  file names or folders with a colon.
- Motion is judged at five places of a file, with a note when parts of a film look like video.
- `scripts/bench.py`: every engine end to end on one video, with speed, stages, card use and a picture check.
- TensorRT engines for the Real-ESRGAN and SPAN models, built on first use and used only while their pictures match
  the model in full precision; PyTorch takes over otherwise, and the report says why.
- `OPENUPSCALE_DECODE=card` decodes H.264, HEVC, MPEG-4 and MPEG-1/2 on the graphics card where that gives the CPU's
  pictures, and says why when it does not. It spares the CPU a little and is no faster; the CPU stays the default,
  because the card does not notice damaged files.
- Motion repair and turning phone video happen inside the model runner, and it reads the source where it lies: no copy
  and no lossless file, except for a sample, joined recordings and mirrored video.
- `general` runs over a quarter faster: TensorRT does its first stages, PyTorch the rest. `x2plus` now does the same
  (a fifth faster), and `x4plus` runs whole in TensorRT, still in full precision (over a third less time per picture).
- Every run starts about 3 seconds sooner, and motion is found up to three times faster in long files.
- Fixed: one video with an odd width or height switched the TensorRT engine of its model off for good.
- The picture stays on the graphics card from colour conversion to NVENC and is encoded once. Colours are 1.2 of 255
  brighter than before, which is the correct value: do not compare with older blind rounds.
- Removed: the video2x engine and `--no-runner`. `realesr-animevideov3` and `realesrgan-plus` now mean `anime` and
  `x4plus`; the default model is `anime`.
- Fixed: one damaged picture no longer fails the whole video. It is left out, and the log and the job's note say so.
- Fixed: a file that appears at the target during a run is never replaced; a result may lack 2 s at most, not 2% of its
  length, and missing pictures are said; the TensorRT engines are never kept in a media folder.
- Web app, fixed: a worker that lost its job to another one changes nothing any more; what a dead worker left of a
  cancelled job is deleted; slow viewers of originals no longer fill the page's memory; a link to a video that is being
  judged blind is refused like the video itself.
- `scripts/build_images.sh` builds the images and checks that they start; `scripts/scan_images.sh` refuses one that was
  not built from the files here.
- Fixed: sound out of step when a file's picture starts later than its sound.
- Hooks for JSON, Dockerfiles and the web app's types, and migration tests on a throwaway PostgreSQL 18.
- One command installs the command line or the web app, finding media folders and stating download sizes;
  `openupscale.sh doctor` checks the machine; help per command and plainer errors.
- `openupscale.sh`: setup, info, preview, compare and upscale of a file or folder.
- Motion detection with inverse telecine, field match and field-rate deinterlacing.
- Web app: media browser, blind model judging, upscale queue; status address and network for OpenSuite.
- Gallery view of videos with a grid or list switch: pictures and titles from Plex (optional), a file beside the
  video, or a still frame.
- AI grade of every version in a blind round, measured against a plain resize. It is hidden until the scores are
  saved, never decides a winner and is marked experimental until it is shown to agree with the owner. `AI_GRADE`
  turns it off; `AI_GRADE_FACES` adds a face check (off by default).
- Optional household sign-in for the web app (`scripts/set_passphrase.sh`), and `docker-compose.gate.yaml` for a home
  sign-in gate. `scripts/scan_images.sh` checks the images for vulnerabilities.
- Web app: PostgreSQL 18 (`scripts/migrate_pg17_to_18.sh` copies an existing database), secrets in files instead of
  `.env`, a separate migration step, read-only containers with limits, and settings checked at start.
- A round can be cancelled, and a failed one says why without naming a model. Queued work shows its motion setting,
  and a chosen one is part of the output's name.
- Fixed: a database outage or a restart of the server no longer leaves work "running" for ever; five playing videos no
  longer stop the app; a download with a wrong checksum is not installed; excerpts and masters of finished rounds are
  deleted; pages of other web sites cannot start work (`ALLOWED_HOSTS` optionally limits the names too).
- Judging shows the original excerpt in step with the versions: alone, side by side or with a wipe, at the same size
  or pixel for pixel. Earlier rounds get theirs from the source.
- Search and filters for videos (title, show, `S07E03`, path, type, resolution, has an upscale), rounds and the queue,
  kept in the address; `/` goes to the search. The downloader indexes the media folders every hour, with or without
  Plex, and now needs them and the output folder mounted read-only (`docker-compose.yml`).
- Model runner for SPAN, Real-ESRGAN (now also `x4plus`) and NVIDIA VSR, a checksummed model manifest and an image
  build script.
- Security: the API image is Alpine based, and the worker image drops its C headers, `pip` and `uv` and updates its packages.
- Fixed: rotated video, MP4 subtitles, DVD LPCM audio, SD to HD colour, and short output being published.
- Fixed: a failed or interrupted run no longer publishes a cut-off file; `gpu_smoke.sh` can now pass.
- Choose how the finished file is written: HEVC, H.264 or AV1, three qualities, 8 or 10-bit, MKV or MP4, original or
  AAC sound; on the Videos page and as `--codec`, `--quality`, `--bits`, `--container` and `--audio`. The worker tries
  its encoders and only offers what works. HDR sources, and picture subtitles in MP4, are refused before the model
  runs. A finished file is skipped or kept beside the new one, never replaced.
- The queue can be steered: move a video to the top, try again, cancel a folder at once, pause after the running file.
  It shows progress, speed, time left and the size of each result, and waits while the output disk is nearly full. A
  folder may hold 2,000 videos. Blind rounds go before the next video instead of behind all of them.
- Presets: say what a video is and press Queue. Each uses the model judged best for its kind of source, or until then
  one that is labelled a suggestion; save your own. Queued work keeps the settings it was queued with.
- Fixed: the model chosen on Judge was never used by the queue.
- Settings page: preferences that are kept in the database, cards, folders and space, connections, and a report to copy
  for help. Media folders that are not used may stay unset, and empty ones are not shown.
- Changed: `.env` is the only settings file. The model store in `config.local` is no longer read; run
  `./setup-openupscale.sh` once, which moves it. The placeholder database password is refused.
- Preview: 3 to 15 seconds of a video with up to three settings, beside a plain resize and the original, played in
  step with a slider. It goes before the next video, says roughly what the whole file would take, and queues it with
  exactly those settings. **Check the result** compares a finished file the same way. A part of a video that is in an
  unscored blind round is refused and hidden. Previews are kept for a week, and at most 20 GB of them.
- Models page: what each model is for and weak at, its terms and size, and its state. Download, check and remove one
  at a time, with progress. Only a file whose checksum is right counts as ready; the app removes only files that it
  downloaded itself. After an update the downloader checks the files that are there once, which takes a few seconds.
- Read-only library inventory and a model list.
- Blind engine comparison, plain-resize control engine and a GPU smoke test.
- Earlier attempts imported with their history under `legacy/`.
- Plans and research under `docs/`.
- TV restoration report and its review.
