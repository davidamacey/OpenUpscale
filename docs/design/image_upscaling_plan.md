# Plan: photos in OpenUpscale (0.3.0)

Status, 2026-12-28: plan, nothing built. The owner has approved building it. Models: [image-models-2026-12.md](../research/image-models-2026-12.md).

"Measured" below was run for this plan on the CPU of a busy 48-thread server, with libvips 8.18.8 and generated pictures. "Target" and "estimate" are not measurements. Only the figures under "Tiles" were measured on a graphics card.

## 1. Goal

1. Upscale still pictures correctly: the right way up, in the right colours, with their metadata, without seams.
2. Two complete workflows in the app, **Videos** and **Photos**.
3. Both take files from a mounted folder or by **upload**, and give results back as a download.
4. A long video never blocks a few photos, and the model stays loaded across many photos.

The smallest design that does this: one new CPU package (`photos/`), one new runner program, one extra thread in the worker, a `media` column on the tables that exist, and one upload area that the app treats as one more media folder.

### Not in 0.3.0

| Left out | Why |
| --- | --- |
| RAW (DNG, CR3, NEF, ARW) | developing a RAW is a job of its own, with choices the user must see. Refused with "export it as TIFF or JPEG first" |
| Animated GIF, WebP, PNG; multi-page TIFF; JPEG XL | refused by name. Never quietly take the first frame |
| HDR pictures (PQ or HLG) | refused, as HDR video is. A gain map is dropped, with a note (section 3) |
| Diffusion "redraw detail" (SeedVR2 and others) | does not load in Spandrel and invents content. A later phase of its own, in a separate process (section 10) |
| Face restoration | no face model, as for video ([why](../research/image-models-2026-12.md#6-faces)) |
| Search and index of photos | folder browsing and upload come first. The index probes videos only |
| AI grade of photo rounds | the grader was built for video and is not checked on stills |

## 2. Standards that apply, and how each is checked

| Rule | Here | Checked by |
| --- | --- | --- |
| Database | SQL only in `backend/app/repositories/`; bigint inside, UUID outside; cursor paging; one index and one plan test per query | `tests/db/test_query_plans.py`, `tests/db/test_migrations.py` |
| API | thin handlers; decoding and checks run in a worker, never in a request; contract generated | `tests/backend/test_api_contract.py`, `npm --prefix frontend run types:check` |
| Python | ruff, mypy, one concern per file (warn at 700 lines, fail at 1000) | pre-commit, `scripts/guards/check_file_size.py` |
| Svelte | TypeScript, no hand-written API types, no dead exports | `npm --prefix frontend run check`, `lint`, `knip`, `test` |
| Docker | multi-stage, non-root, read-only containers, pinned and checksummed sources | hadolint, Trivy, `tests/test_images.py`, `scripts/release/check_image.py` |
| Source media is read-only | nothing is written into a mounted folder; uploads and results have their own | `tests/test_place.py`, a new test per writer |
| Tests | each new test is seen failing first; every file has a tier in `scripts/guards/tiers.toml` | the parity, skip, assertion and tier guards |
| Public repository | no paths, names or addresses of a real machine | `scripts/hooks/public_repo_scan.py` |

`backend/app/schemas.py` has 745 lines already: photo and upload types go into new files, `backend/app/schemas_photos.py` and `backend/app/schemas_uploads.py`.

## 3. What "correct" means for a photo

Each row has a test in section 9.

| Subject | Rule | Why, and source |
| --- | --- | --- |
| Orientation | Turn the pixels for all eight values, then write Orientation 1 | A model must see faces upright, and a tag left behind turns the picture twice. libvips [`autorot`](https://www.libvips.org/API/current/method.Image.autorot.html) turns and removes the tag |
| Colour of RGB | Keep the pixel values, and give the result **the same ICC profile, byte for byte**. Do not convert to sRGB | See "Wide gamut" below |
| Untagged | Treat as sRGB and leave untagged. PNG order: cICP, iCCP, sRGB, then gAMA/cHRM ([PNG 3](https://www.w3.org/TR/png-3/)). HEIC and AVIF may carry colour as numbers (nclx) only: P3 numbers become libvips' own P3 profile | A picture without a profile must look the same after |
| Unusual RGB, CMYK, Lab | A linear profile, CMYK and Lab are converted to sRGB with lcms2 (relative colorimetric, 16-bit), and the job says so | Models are trained on sRGB-like values |
| Grey | One channel in, one channel out, with its own grey profile: three equal channels go to the model and are averaged after | A black-and-white scan must not gain a tint |
| 16-bit | Read and written as 16-bit (PNG, TIFF). The model then runs in fp32 | Pillow silently reduces 16-bit RGB to 8 (measured); libvips round-trips it exactly, P3 profile included (measured) |
| Transparency | Alpha is resized with Lanczos, not by the model. Colour hidden under full transparency is first filled from its nearest visible neighbour | Hidden black would bleed into edges |
| Colour drift of the model | Shrink the result to the source size, blur the difference, and add it back. Then refuse a result whose drift is still over the limit | The low frequencies hold the colour: the idea of [StableSR](https://arxiv.org/abs/2305.07015)'s wavelet correction, for any model |
| Metadata | Copy EXIF, XMP and IPTC from the source, with capture date, camera, lens and GPS. Then set what changed (list below) | [ExifTool](https://exiftool.org/faq.html) |
| Gain map, depth map, motion photo | Dropped, with **every tag that promises them**: MPF, `hdrgm`, GContainer directory, motion-photo tags | [Ultra HDR](https://developer.android.com/media/platform/hdr-image-format) readers look for the tags. The normal picture is complete without them |
| JPEG output | Quality 95, chroma 4:4:4 | libvips stops subsampling only [from Q 90](https://www.libvips.org/API/current/method.Image.jpegsave.html): say `subsample_mode=off` |
| Damaged file | Refused, with the reason. libvips `fail_on="truncated"` refuses a JPEG cut in half (measured; the default accepts it, half grey) | No half pictures in an archive |

**Wide gamut.** The research note says a wide profile "must be converted". This plan differs on purpose. Display P3, which phones use, has the same tone curve as sRGB, so the values already look normal to the model; only the meaning of the primaries differs, and the model's job (edges, texture) does not depend on that. Converting to sRGB would cut off the colours outside it for good. Adobe RGB's curve (2.2) is close enough too. P1 proves it: one P3 and one Adobe RGB test picture both ways, and the mean colour difference (ΔE2000, after shrinking) of "keep" may not be larger than that of "convert".

**Tags set after copying.** Orientation 1; `ExifImageWidth`/`Height` and the matching XMP numbers to the new size (measured trap: the source's old height was copied along); the pixel numbers of panorama tags times the scale; thumbnail and preview pictures, C2PA manifest and MPF removed; resolution times the scale when it is a real scan value (150 dpi or more), so that the print size stays. Added: one entry in `xmpMM:History` with program, version, model and scale; IPTC `DigitalSourceType` = [`algorithmicallyEnhanced`](https://cv.iptc.org/newscodes/digitalsourcetype/). "Leave out the location" removes all GPS and location tags.

**Limits.** Source at most 200 MP and 1 GB; result at most 400 MP and, for JPEG, 65,535 pixels a side. The size is read from the header and refused before anything is decoded. A 50 MP photo at 4x (800 MP) is refused with "use 2x".

**Formats.** In: JPEG, PNG, TIFF, WebP, AVIF, HEIC. Out: JPEG, PNG or TIFF. By default a file keeps its format, and HEIC, WebP and AVIF become JPEG, or PNG when they have transparency. Encoding 48 MP took 0.9 s as JPEG, 4.2 s as PNG and 57 s as WebP (measured on a noisy picture), and lossy WebP is [4:2:0 only and at most 16,383 pixels a side](https://developers.google.com/speed/webp/faq).

## 4. Libraries

Checked in the images of 0.2.0: Pillow 13.0.0 (with AVIF and lcms2), OpenCV, PyTorch, Spandrel 0.4.2 and CV-CUDA are in the worker; the api image has ffmpeg and none of these. Pinned versions are the newest of 2026-12-28.

| Library | For | Licence | Published images |
| --- | --- | --- | --- |
| [pyvips](https://github.com/libvips/pyvips) 3.2.0 + [pyvips-binary](https://pypi.org/project/pyvips-binary/) 8.18.8 | read, turn, colour, alpha, write | MIT; LGPL-3.0-or-later | yes, both. Wheels for glibc and musl. No x265 inside: none of the marks of `check_image.py` were found. pyvips itself comes as source only |
| [pillow-heif](https://github.com/bigcat88/pillow_heif) 1.9.0, **built from source** | HEIC, which pyvips-binary cannot decode (tried) | BSD-3-Clause | yes, only built against our own libheif: its wheel bundles x265 (GPL), which `check_image.py` refuses |
| [libheif](https://github.com/strukturag/libheif/releases) 1.23.7, libde265 1.1.3 | decoder under it | LGPL-3.0-or-later | yes. Worker: built from checksummed source without encoders, like FFmpeg in `runner/public.Dockerfile`. Api: Alpine's packages, which are these versions with x265 in a separate package |
| [ExifTool](https://exiftool.org) | metadata | Perl's own (Artistic or GPL) | yes, as a separate program like `ffmpeg`. Ubuntu's 12.76 is outside the range of CVE-2026-151084 (13.20 to 13.67) and the other two of 2026 need macOS or `-ee`. Never use `-ee`; Trivy watches it |
| Spandrel 0.4.2, CV-CUDA | model, final resize on the card | MIT, Apache-2.0 | there already |
| [tuspyserver](https://pypi.org/project/tuspyserver/) 4.4.7 | resumable upload, server | MIT | api |
| [@uppy/core](https://uppy.io/docs/uppy/) 6.5.0, [@uppy/tus](https://uppy.io/docs/tus/) 6.0.3 | resumable upload, browser, without its own look | MIT | frontend |
| [zipstream-ng](https://pypi.org/project/zipstream-ng/) 1.9.3 | archive while it downloads | LGPL-3.0-only | api |

Not used, and why:

- **Pillow for pixels**: loses 16-bit colour. It stays for what uses it now.
- **pi-heif**: discontinued, with a known heap overflow in its bundled libheif (CVE-2026-84383).
- **[nvImageCodec](https://developer.nvidia.com/nvimagecodec)** (Apache-2.0): decodes JPEG, JPEG 2000 and TIFF on the card; its page lists no HEIC. Decoding 12 MP takes 0.3 s on one thread and runs beside the model, so it cannot make a photo faster while the model takes seconds. Look again if P1 shows the card waiting for files.
- **OpenImageIO**: a second library for what libvips does. **MONAI**: its sliding window is right, but a large medical package for some 150 lines.
- **[tusd](https://tus.github.io/tusd/)**, the reference server in Go: one more container, and the passphrase and limits would go through hooks. It is the fallback: same protocol, so the browser part stays.

**Own code, and why.** The tile loop (Spandrel describes a model's tiling but has none), the colour correction, and the supervisor. Everything else is a library's.

**Security of libheif.** It has frequent security releases. The version is one build argument, Trivy scans the image, and `docs/handover.md` gets the step "update libheif on each of its security releases".

## 5. Processing

### New package `photos/` (CPU only, no PyTorch)

Used by the runner and the api, copied into every image as `grader/` is.

| File | Does |
| --- | --- |
| `photos/formats.py` | extensions, first bytes, limits, output format; the one list that CLI, backend and frontend use |
| `photos/inspect.py` | header only: size, orientation, depth, colour, alpha, pages, HDR, gain map; the reason for a refusal |
| `photos/read.py` | to an upright array of 8 or 16 bits, plus alpha and profile |
| `photos/write.py` | encode under a temporary name |
| `photos/metadata.py` | the ExifTool calls of section 3 |
| `photos/check.py` | reads the result back: size, profile, orientation, not black, colour drift |
| `photos/picture.py` | small pictures and areas for the browser, as sRGB, without metadata |

libvips is told once, at import, to block every loader (`operation_block_set("VipsForeignLoad", True)`) and to allow JPEG, PNG, TIFF, WebP and HEIF only. Tried: SVG is then refused. ExifTool gets absolute paths, `-config ""` and an argument list, never a shell.

### Runner

| File | Does |
| --- | --- |
| `runner/upscale_photos.py` | the program: reads jobs as JSON lines, starts and watches the child, prints progress and one result line a photo |
| `runner/photo_run.py` | the child: readers, card, writers |
| `runner/photo_jobs.py` | one job as a line of JSON |
| `runner/photo_batch.py` | the command line's part: names, what is done already, what is said |
| `runner/tiles.py` | cut, run, blend, resize |

- **One process, one model.** The engine is loaded once and kept until the input ends or another model is asked for. Start of the runner takes about 6 s today, so this matters most for small photos.
- **Three stages at once**: 2 reader threads, 1 card thread, 4 writer threads (encode, ExifTool, check). ExifTool took 0.9 s a call on the busy host, beside the card. A budget in megapixels, not a count, bounds what is in memory: 400 MP decoded and waiting.
- **Crash.** A damaged file can kill a C library. The parent has no such library in it: when the child dies, the photos that were open are tried again one at a time, the one that kills it twice fails, and the rest go on. Limits on the child: address space is not limited (CUDA needs it), so the container's memory limit and a time limit a photo apply.
- **Models** load through `load_described` in `runner/weights.py`, in PyTorch. fp16 or bf16 only as the model's descriptor allows (DAT: bf16, not fp16), else fp32. TensorRT is left for later: with one fixed tile size it is easy to add, once P1 shows what it could gain.
- **Precision fallback**: black or non-finite output repeats the tile in fp32, as `runner/checked.py` does for video.

### Tiles

1. Pad the picture by reflection, and cut it in tiles that overlap by a margin on every side.
2. Run the chain on each tile: an optional 1x cleaning model, then the upscaler. The margins of the two add up.
3. For 2x from a 4x model, shrink **each tile** on the card with the Lanczos resize that `runner/on_card.py` has. Tile edges lie on whole pixels at both scales, so the result is that of shrinking the whole, and no 800 MP picture ever exists. This is why sizes are 2x and 4x only.
4. Blend the overlap with a linear ramp into the result, which is in normal memory.
5. Correct the colour drift: accumulate the 1x shrink of each tile, blur the difference (sigma 16 source pixels), add it while writing.

Tile: 512 source pixels, margin 32, both per model in the catalogue once measured. Measured on 2026-12-28 with a generated 12 MP picture at 2x, held to 3 GB, on a busy host; the first number is an RTX A6000, the second an RTX 3080 Ti:

| Model | Tile | Seconds | Memory of the whole process |
| --- | --- | --- | --- |
| `x4plus` | 448, in full precision | 55, 52 | 3.0 GB |
| `webphoto` | 512, in half but for its first layers | 23, 25 | 1.3 GB |
| `bhi-dat2` | 256, in half | 134, 128 | 1.8 GB |

No seams, and the mean colour of every 64-pixel square within 1.7 (CIE76). Tiles begin at multiples of 64, or SCUNet left traces. `x4plus` smooths some areas and not others; it does the same without tiles.

Out of memory: half the tile, down to 128, then fail. The child may use 3 GB (`torch.cuda.set_per_process_memory_fraction`), so an 8 GB card runs a video beside it. Models that Spandrel marks `DISCOURAGED` (SCUNet, SwinIR) get a larger margin and must pass the seam test; `INTERNAL` ones are not offered.

### Command line

```text
./openupscale.sh photo [options] <file or folder>...
  --scale 2|4          default 2
  --engine NAME        default: the photo model
  --clean jpeg|noise   a cleaning model first (off)
  --format same|jpeg|png|tiff    --quality 95    --no-location
```

- `openupscale.sh` has 496 lines, so it only gets the command; the rest is a new `scripts/photos.sh`, and the decisions are in Python.
- Reused from `scripts/place.sh`: `outside_media`, `check_output_dir`, `claim_output`, `check_space`, never overwrite.
- Results: `<output>/<name>.2x.<engine>.jpg`, with the folder's structure below the output folder. Written under a hidden temporary name, checked, then moved. Two sources that would share a name (`a.jpg`, `a.heic`) get the source's extension in it.
- Resume: a finished name is skipped. One made with other settings, read from its XMP history, is reported as for video.
- One bad photo never stops the others. The exit code is 1 when any failed, with a list.
- `upscale` given a photo, and `photo` given a video, name the other command.

## 6. Efficiency and a fair queue

**The photo lane.** Today each card has one worker that does one thing at a time. A second thread, `backend/app/worker/photos.py`, starts in `on_ready` of `backend/app/worker/tasks.py` like `heartbeat` and `recover`. It claims photo work from the database (previews, then rounds, then jobs; `FOR UPDATE SKIP LOCKED`; asked every 2 s, without a message) and feeds the runner child through its standard input. The model leaves the card after 60 s without work.

So photos run **beside** a video, not between videos: CUDA shares the card. Rejected: photos between videos (a film can take hours), and pausing the video (its state is a pipeline of decoder, card and encoder).

- Memory: the lane starts its child only when the card's reserve (`min_free_gpu_mb`), and at least 3 GB, is free, also beside a video. As built: "3 GB more than the reserve" would have kept photos off an idle 8 GB card with the default reserve of 5 GB. Beside `x4plus` video on a 12 GB card there is no room (12.5 GB measured), so photos wait, and the queue says for what. Another card takes them, as it does for videos.
- A photo that the program had not opened when it ended waits again and counts as interrupted; the lane then rests for a minute.
- Up to 4 photos are claimed ahead so that decoding overlaps. All share the lease of `backend/app/worker/lease.py`; `recover.py` queues them again when the worker is gone. Three interruptions fail a photo, as for videos.
- Pause, minimum free disk, and cards that are switched off hold photos too.
- A photo that is cancelled while it runs is finished and thrown away: it takes seconds.

**Measure in P1** with a new `scripts/photo_bench.py`, on both card sizes: 1, 4, 12 and 48 MP; JPEG and HEIC; each model.

| Number | Target |
| --- | --- |
| Card busy while 100 photos of 12 MP run | 85 % or more. Below that, look at readers and nvImageCodec |
| Whole run against the sum of model times | at most 10 % longer |
| First photo done, model loaded; not loaded | model time + 2 s; + 10 s |
| Peak card memory | 3 GB or less for every offered model |
| Memory of the runner | 8 GB or less |
| 10 photos queued while a film runs | the first starts within 5 s |
| The film meanwhile | keeps half its speed or more, and its full speed after |

Speed itself has no target yet. Estimate from the video figures of `x4plus` (1.6 pictures of about half a megapixel a second): 12 MP takes 10 to 20 s. The new models are unmeasured.

## 7. Web app

### Data (migration `0019_photos`, after `0018_interrupted`)

| Table | Change |
| --- | --- |
| `jobs` | `media` (`video` by default), `scale`, `photo_settings` (JSON: format, quality, clean, location), `pixels`; `height` and `motion` may be empty. A check: a video has height and motion, a photo has scale and settings |
| `previews`, `clips` | `media`, and `area_x`, `area_y`, `area_w`, `area_h` in source pixels; the time columns may be empty |
| `preview_outputs` | `scale`, `photo_settings`; `height` may be empty |
| `rounds` | `media`, `scale`; `height`, `motion` may be empty |
| `presets` | `media`, `scale`, `photo_settings` |
| `outputs` | `same_picture`, the extra question of a photo's score |
| `preferences` | `default_photo_preset` |

One job is one photo; a batch is what was queued together. Indexes: partial claim indexes per medium on `(position, id)` where queued; the finished jobs for estimates on `(media, id)`; the lists of one medium on `(media, id)` of `jobs` and `rounds`. The value lists are frozen in the revision. Upgrade adds and relaxes only; the way back refuses while photo rows exist.

Migration `0020_preview_pixels` adds the size of the whole photo to a preview, for its estimates.

Migration `0021_uploads`: `upload_sets` (public id, media, folder name, created, last used) and `upload_files` (set, public id, path in the set, original name, declared bytes, status `receiving`, `checking`, `ready` or `refused`, note), indexed by set and by status.

### API

Existing routes take photos where nothing differs: `GET /api/jobs` and `GET /api/rounds` get `media=`; `/api/media/thumb`, cancel, retry, move, queue, batches, scores and profiles work as they are. Where the question or the answer differs, photos have a route of their own, so that no field of a video becomes optional in a request.

| New route | Does |
| --- | --- |
| `GET /api/photos/options` | the choices in words, extensions and limits, from `photos/formats.py` |
| `GET /api/photos/browse`, `GET /api/photos/info` | a folder, with how many files are not photos; what the header of one says |
| `POST /api/photos/plan`, `POST /api/photos/jobs` | what would be queued, and queue it: files and folders (up to 10,000 photos), scale, engine, options |
| `POST /api/photos/previews` | an area of one photo with up to 3 settings |
| `POST /api/photos/rounds` | a blind round of areas |
| `GET`, `POST /api/photos/presets`, `PUT`, `DELETE /api/photos/presets/{preset_id}` | saved photo settings; one of them can be the default |
| `GET /api/previews/{preview_id}/outputs/{output_id}/picture` | one version, and `/api/previews/{preview_id}/original/picture` |
| `GET /api/outputs/{output_id}/picture`, `GET /api/clips/{clip_id}/original/picture` | the same for a round |
| `GET /api/jobs/{job_id}/picture?of=&area=` | a finished photo or its source: whole at screen size, or an area at full size |
| `GET /api/jobs/{job_id}/file`, `GET /api/batches/{batch_id}/archive` | download one result, or all as a zip |
| `POST`, `GET`, `DELETE /api/uploads` and `/{set_id}` | upload sets |
| `/api/uploads/files/` | the tus routes |

Refactor first, in one commit without a change in behaviour: what `backend/app/services/jobs.py` does for any medium (place, sort out what exists, batch) is shared; what is about video stays. `backend/app/services/photos.py` has the photo recipe.

Decoding in the api is only for small pictures: in a child process with a memory and a time limit, at most two at once, cached, the rules of `backend/app/services/stills.py`. Pictures for the browser are sRGB, without metadata and with a fixed file time, so a round tells nothing about its models.

### Navigation

| Today | New |
| --- | --- |
| Compare: Videos, Judge | **Videos** and **Photos** first, above all groups |
| Upscale: Queue | Work: Queue (both media, with a filter), Judge (a round is for videos or photos) |
| System: Models, Settings | the same; Models has a Videos, Photos filter, Settings a Uploads block |
| `/` opens `/judge` | `/` opens the one of Videos and Photos used last; Videos at first |

Addresses that exist keep working: `/videos`, `/judge/[id]`, `/previews/[id]`, `/queue`. New: `/photos` and `/photos/results/[id]`.

### Both pages, the same five steps

| Step | Photos | Videos |
| --- | --- | --- |
| 1 Pick | two tabs, **Upload** and **Folder**; tiles with pictures; choose one, many, or a folder | the same tabs; Folder is today's list with search |
| 2 Options | 2x or 4x (shows "4000 x 3000 becomes 8000 x 6000"), kind (photo, drawing, text) which sets the model, cleaning, format, location; the rest under "More" | today's form |
| 3 Preview | drag a frame over the photo; the versions and a plain resize, side by side or with a slider, at true pixels | today's preview |
| 4 Queue | "Upscale 24 photos", with time and disk space; then a strip on the same page with progress | today's; the same strip |
| 5 Results | before and after of each photo, download one or all, "again with other settings" | list of finished videos, play, download |

Shared components: the tabs, the upload panel, option rows, the queue strip, results and download. `SyncedViewer` keeps its layouts, zoom and true pixels, and gets `ImagePane` beside `VideoPane`, with no transport bar. A preview's result is at most 2048 x 2048 (an area of 1024 at 2x, 512 at 4x), as lossless WebP; a smaller photo is shown whole.

| State | Shows |
| --- | --- |
| Nothing mounted | the Upload tab opens; Folder says which settings mount one |
| Empty folder | "No photos here", and how many files are not photos |
| Uploads off, or full | why, and the Folder tab |
| Upload broken off | "Waiting for the connection", goes on by itself. After a reload: choose the same files again, and only the rest is sent |
| File refused | its name and the reason, in the list; the others go on |
| Model missing | "Download (30 MB)" in place |
| Photos wait for the card | for what, and an estimate |
| Queue paused, disk nearly full | today's notes |
| A photo failed | the reason in one sentence, "Try again", the log |

Phone: one column, 44 px targets, the camera roll through `<input accept="image/*">`. Do **not** name HEIC in `accept`: Safari then [converts other files to HEIC](https://bugs.webkit.org/show_bug.cgi?id=303803). A folder can be chosen on iPhones [from iOS 18.4](https://developer.apple.com/documentation/safari-release-notes/safari-18_4-release-notes.md); hide the button where `webkitdirectory` is missing. The page may be on plain HTTP: test that nothing needs a secure context.

### Rounds for photos

The same blind flow. A clip is an area of a photo, the player is the image pane, the score sheet is the same with the extra question "Is it still the same picture?". Kinds: `photo`, `web-photo`, `old-photo`, `drawing`, `text`. `backend/app/services/results.py` keeps videos and photos apart.

## 8. Uploads and downloads

### Protocol

[tus 1.0](https://tus.io/protocols/resumable-upload): a file is sent in parts, and after a break the client asks how far it came. A film of 30 GB over WiFi needs that. The server is a router inside the api, so the passphrase and the check against other sites (`backend/app/api/guard.py`) cover it without extra code. tuspyserver has one maintainer: it is pinned, wrapped in one file, and tusd is the fallback. It keeps one request in memory until it is written, so parts are 8 MB (a phone loses little when it breaks off), and nginx and the api refuse more than 16 MB (`proxy_request_buffering off`, since the proxy's `/tmp` is memory). Uploads without a length and joined uploads are refused, and at most 16 parts come in at once.

Relied on: [tuspyserver 4.4.7](https://pypi.org/project/tuspyserver/4.4.7/) (router and its hooks), [Uppy's Tus](https://uppy.io/docs/tus/) (`chunkSize`, `limit`, `retryDelays`, `uploadUrl` to go on), [nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_request_buffering) (`proxy_request_buffering`, `client_max_body_size`).

### Where files are

`UPLOAD_DIR`, by default `./uploads`, outside every media folder and the output folder (checked by setup and `doctor`, as `OUTPUT_DIR` is). Writable for the api and the downloader, read-only for the workers. It appears as media root `uploads`, so browsing, previews, jobs and rounds need no second path. Parts wait in a hidden `.incoming`; a finished and checked file moves to `<date>_<8 characters>/<path as chosen>`.

A browser's file name is only text: `/` and `..` separate folders and are resolved, control characters, leading dots and `\` are replaced, Unicode is NFC, a part has at most 180 bytes and a path 6 levels. The original stays in the database. Equal names in a set get a number.

### What protects the disk

| Bound | Default | Where |
| --- | --- | --- |
| Uploads on or off | on | `UPLOADS` |
| All uploads together | 100 GB. The declared size is booked in one transaction before the first byte | `UPLOAD_MAX_TOTAL_GB` |
| Free space that stays | 10 GB, the existing preference | Settings page |
| Files in a set; at once | 5,000; 4 | constants |
| One photo; one video | 1 GB; what is left of the total | constants |
| Kept | 7 days after last use; unfinished parts 1 day; a folder that no upload knows, 7 days. Never while a job, preview or round needs it | `UPLOAD_KEEP_DAYS` |

Four settings, all with a default. **Without a passphrase** everybody who can open the page can upload, see and download, as they can queue and see videos today. The bounds above hold, other sites are refused, and the page listens on `127.0.0.1` unless the owner changes `APP_BIND`. **With the passphrase** the same routes need the sign-in. Setup says this when both `APP_BIND` is open and no passphrase is set.

### Checking a file

After the last byte: the job queue of the downloader reads the header only (`photos/inspect.py`, or ffprobe with `-protocol_whitelist file`) in a child with limits. The content decides, not the name: a PNG called `.jpg` gets its right extension, and anything unknown is deleted and listed as refused. No archive is unpacked.

### Download

One result as a file with ranges. All of a batch as a zip, stored and not compressed, made while it is sent, with its size known before ([zipstream-ng](https://pypi.org/project/zipstream-ng/)); two at once. Paths come from the database and must lie in the output folder. "Delete upload" removes the originals, and the results too if the box is ticked. The app never deletes results by itself.

## 9. Tests

Fixtures are generated by `tests/photos/make.py`, small, and hold no real photo.

| Fixture | Catches |
| --- | --- |
| Eight JPEGs, Orientation 1 to 8, an arrow with coloured corners | wrong or double turn, mirrored |
| The same as HEIC with `irot` and `imir` | turned by the decoder and again by us |
| P3, Adobe RGB, sRGB, untagged, linear, CMYK with a profile | lost profile, wrong conversion: patches within ΔE 2 |
| 16-bit PNG and TIFF ramp, 65,536 steps | silent 8-bit: more than 256 levels must come back |
| Grey, grey with a profile, black and white TIFF, palette PNG | tint, wrong channel count |
| A disc on hidden black, with alpha | dark fringe |
| JPEG with EXIF, GPS, XMP, IPTC, thumbnail, wrong stored size | each tag kept, updated or removed as in section 3; and without location |
| JPEG with a gain map and MPF; motion photo | tags that promise what is gone |
| Flat colour, soft gradient, fine noise, larger than 3 tiles | seams (below) |
| Half a JPEG, a header saying 60,000 x 60,000, text called `.jpg`, SVG, animated WebP, 3-page TIFF | refusals, each within 2 s and 500 MB |
| Names with a leading `-`, a quote, a line break, `../`, 300 bytes | command and path errors |

- **Seams.** With a test model of a known small receptive field, tiled and untiled results are equal to one level of 255. For real models (card tests in `tests/gpu/`): along tile borders the mean step between neighbours is at most 1.1 times that of elsewhere, on the gradient and on noise.
- **Colour drift.** Shrunk to the source: mean ΔE2000 at most 1, and no 64-pixel block over 3.
- **CLI**: resume, one bad file among ten, never in a media folder, name clash, a child that is killed.
- **Queue**, with a stand-in runner: photos start while a video runs; a preview goes first; a lost lease; a pause; no memory; 10,000 photos queued with a fixed number of statements.
- **Database**: 0018 to 0021 and back, an existing database with jobs, and a plan test for each new query.
- **Uploads**: break and go on, two that together exceed the limit, wrong length, another site, passphrase, clean-up that spares files in use, a 5 GB file with the api's memory below 300 MB.
- **Blind**: `tests/backend/test_api_blind.py` for photo rounds: body, headers, file times and names.
- **Browser** (`frontend/src/tests`): both pages, each state of section 7. By hand, on a phone and a desktop: upload, preview, queue, download.

## 10. Models

Which models, their licences, sources and the bake-off: [image-models-2026-12.md](../research/image-models-2026-12.md). This is only what the plan does with them.

**Engine names** are the model's, not its role, so that the default can change without renaming anything:

| Name | Model | Group in `models/manifest.tsv` |
| --- | --- | --- |
| `webphoto` | 4xNomosWebPhoto_RealPLKSR (CC-BY-4.0) | `photo` |
| `bhi-dat2` | 4xBHI_dat2_real (CC-BY-4.0) | `photo` |
| `anime6b` | RealESRGAN_x4plus_anime_6B (BSD-3-Clause) | `photo` |
| `text2hd` | 2x_Text2HD_v.1-RealPLKSR (CC-BY-SA-4.0) | `photo` |
| `dejpg` | 1xDeJPG_realplksr_otf (CC-BY-4.0), 1x | `photo` |
| `scunet` | SCUNet PSNR (Apache-2.0, MIT), 1x | `photo` |
| `x4plus`, `x2plus`, `general`, `anime`, `span`, `lanczos` | installed | `core` |
| `bhi-dat2-clean`, `public2x`, `hfa2k`, `fbcnn` | 4xBHI_dat2_multiblur, 2xPublic, 4xHFA2k, FBCNN | `photo-trial` |

**Each model is offered where it fits** (owner, 2026-12-28): `media` is decided per model. For both: the six above that are installed, and `webphoto` and `anime6b`, which also run on videos and say that they are untested there. `vsr` and `vsr-ultra` are for videos only for now; cleaning models, `text2hd`, DAT2 and the trial models for photos only.

**A new installation gets the group `photo`** (about 320 MB) with setup and with the app's suggested download, so the choice is there from the start. The default stays `x4plus` until the owner's blind ranking.

HEART and NERVE do not load in Spandrel: leave them until it supports them, rather than add an ONNX path for a trial.

- `models/engines.tsv` gets the columns `media` (`video`, `photo` or both), `step` (`upscale` or `clean`), `tile`, `margin` and `credit`. The Models page and `docs/licences.md` show the credit line that CC-BY asks for, with author, link and licence; a test fails when a CC-BY row has none.
- Weights go into the model store that the app uses (`MODEL_STORE_DIR`), through `scripts/fetch_models.sh` and the Models page, with a pinned address (a commit, not `main`), size and checksum. `weight_groups` in `scripts/checks.sh` adds `photo`, never `photo-trial`. No weights are in an image.
- A model of the user's own (`runner/add_model.py`) gets the choice video, photo or both.
- NVIDIA VSR is not offered for photos. It may join the private trial; its figures are never published.

**Before the bake-off** everything is built with `x4plus` as the default (`DEFAULT_PHOTO_ENGINE` in `photos/formats.py`). **After it**, the change is that constant, the groups in the manifest, the default presets, and the documentation.

**Redraw detail, later.** A phase after 0.3.0 with its own plan: a separate process or image, loaded on request, off by default, with a warning. SeedVR2 is the candidate. Kandinsky is not part of this plan.

## 11. Phases and lanes

Use the `lane-waves` skill: one lane, one agent, one worktree under `.claude/worktrees/`, light checks only (its own tests, `ruff`, `mypy`, or `npm run check` and `test`). The coordinator merges with `--no-ff` in the order given and runs one wave of tests on the result. A file belongs to one lane in a phase.

```text
P1 command line ──> P2 app: Photos ──> P4 bake-off ──> P5 release 0.3.0
                └──> P3 uploads (after lane 2A) ──────┘
```

Everything in P1 to P3 can be built before the bake-off. Each phase can be shipped alone.

### P0 Proofs (coordinator, half a day, nothing merged)

1. Build libde265, libheif and pillow-heif in the two runner images and in the api image. `scripts/release/check_image.py` passes; a HEIC made of several tiles, as phones make them, decodes to the right pixels.
2. pyvips next to PyTorch and pillow-heif in one process (tried without PyTorch: works).
3. `x4plus` and `webphoto` on a 12 MP picture in tiles, held to 3 GB: seams, memory, time.
4. PNG with cICP and HEIC with nclx only: what libvips and pillow-heif report.

Stop and change the plan if 1 or 3 fails. For 1, the fallback is HEIC through the `ffmpeg` program.

**Results of 1, 2 and 4, 2026-12-28**, on generated pictures in the images of this plan, on the CPU. 3 is open.

- **1, passed.** A 1999 x 1333 HEIC of 4 x 3 tiles decodes exactly when lossless (largest difference 0), in the worker and in the api.
- **2, passed**, whichever of PyTorch, pyvips and pillow-heif is imported first. The libvips of pyvips-binary reads AVIF and refuses HEVC, and our libheif reads HEVC only: **HEIC goes through pillow-heif, AVIF through pyvips**.
- **4:** for a PNG with cICP, libvips and Pillow report nothing. For nclx-only HEIC and AVIF, libvips reports nothing either. pillow-heif gives `nclx_profile` (HEIC), and ExifTool reads all three (`PNG-cICP:*`, `QuickTime:ColorPrimaries`, `TransferCharacteristics`). `photos/inspect.py` takes the numbers from these two.

Alpine's `libheif` pulls in a plugin for every codec library that is there, x265 among them, since FFmpeg brings those. `backend/Dockerfile` keeps the HEVC decoder only, and fails to build otherwise.

### P1 Command line

| Lane | Files | Its checks |
| --- | --- | --- |
| 1A images | `runner/Dockerfile`, `runner/public.Dockerfile`, `runner/*requirements.txt`, `backend/worker.Dockerfile`, `backend/Dockerfile`, `backend/requirements.txt`, `scripts/images.sh`, `.dockerignore`, the archive list in `setup-openupscale.sh`, `docs/licences.md`, `tests/test_images.py`, `tests/test_check_image.py`, `tests/test_build_context.py` | hadolint, those tests |
| 1B photo files | `photos/`, `tests/photos/`, development requirements | `pytest tests/photos` |
| 1C tiles and catalogue | `runner/tiles.py`, `runner/weights.py`, `models/*.tsv`, `scripts/checks.sh`, `backend/app/services/engines.py`, `runner/add_model.py`, `scripts/own_models.sh`, `tests/gpu/test_tiles.py`, `tests/test_tiles.py`, `tests/test_engine_catalogue.py` | those tests, on the CPU with the small test model |
| 1D command | `runner/upscale_photos.py`, `runner/photo_run.py`, `scripts/photos.sh`, `openupscale.sh`, `scripts/{help,doctor}.sh`, `tests/test_photo_cli.py`, `scripts/photo_bench.py`, a photo step in `scripts/gpu_smoke.sh` | `pytest tests/test_photo_cli.py` with a stand-in engine, shellcheck |

Agreed before the lanes start, in a first commit with empty bodies:

```python
# photos/read.py
@dataclass(frozen=True)
class Photo:
    pixels: np.ndarray        # H x W x 3 or 1, uint8 or uint16, upright
    alpha: np.ndarray | None  # H x W, same depth
    profile: bytes | None     # goes into the result as it is
    notes: tuple[str, ...]    # what was dropped or converted, for the user

def read(path: Path) -> Photo: ...

# runner/tiles.py
def enlarge(photo: Photo, chain: Sequence[Model], scale: Literal[2, 4], stop: Callable[[], bool]) -> Photo: ...

# runner/upscale_photos.py, one line each way
{"id": "...", "source": "...", "target": "...", "engine": "x4plus", "scale": 2, "clean": null,
 "format": "same", "quality": 95, "location": true, "area": null}
{"id": "...", "state": "started" | "done" | "failed", "note": "...", "seconds": 7.1, "pixels": 12000000}
```

As built (`runner/upscale_photos.py`, `runner/photo_jobs.py`): `area` is `{"x", "y", "w", "h"}`, and its result has no metadata. The program gives `target` the extension of what it writes, and a "done" says the whole name as `target`, with the seconds of each stage as `stages`. `seconds` leaves out waiting, and `pixels` are those of the source. `--work` is a folder of that run alone, on the disk of the results.

Merge: 1A, 1B, 1C, 1D. **Exit**: all of section 9 for files, tiles and the command; `scripts/gpu_tests.sh`; `scripts/photo_bench.py` on both cards with the targets of section 6 met or explained; 50 mixed real photos done and looked at, in the browser and in one colour-managed viewer; a HEIC through the published worker image.

### P2 Photos in the app, from a mounted folder

Lane 2A goes first and alone, because the others build on its contract.

| Lane | Files | Its checks |
| --- | --- | --- |
| 2A data and contract | `backend/app/models.py`, `backend/migrations/versions/0019_photos.py`, `backend/app/schemas_photos.py`, `backend/app/schemas.py`, stub `backend/app/api/photos.py`, `backend/openapi.json`, `frontend/src/lib/api/schema.d.ts`, `tests/db/` | `pytest tests/db`, types check |
| 2B services | `backend/app/api/{photos,media,previews,rounds,jobs}.py`, `backend/app/services/`, `backend/app/repositories/`, `tests/backend/test_photos*.py`, `test_api_blind.py` | its tests |
| 2C worker | `backend/app/worker/`, `tests/backend/test_worker_photos.py` | its tests, stand-in runner |
| 2D pages | `frontend/src/lib/navEntries.ts`, `frontend/src/routes/{photos,videos,queue,models}/`, `+page.ts`, components `photos/`, `queue/`, `shell/` | check, test, lint, knip, build |
| 2E viewer and rounds | `frontend/src/lib/components/{viewer,preview,judge}/`, `frontend/src/routes/{previews,judge}/` | the same |

2C needs claim and progress functions from the repositories: 2B writes them in its first commit, which is merged at once. Merge: 2A, 2B, 2C, 2E, 2D. **Exit**: every state of section 7 opened in a browser, desktop and phone size; a folder of 200 photos queued, paused, cancelled in part and resumed; 10 photos while a film runs, with the figures of section 6; one blind round of photos.

### P3 Uploads and downloads, for both pages

Starts when 2A is merged; 3C after 2D.

| Lane | Files | Its checks |
| --- | --- | --- |
| 3A uploads | `backend/migrations/versions/0021_uploads.py`, `backend/app/models.py`, `backend/app/schemas_uploads.py`, `backend/app/api/uploads.py`, `backend/app/services/uploads.py`, `backend/app/repositories/uploads.py`, `backend/app/worker/{uploads,recover,cleanup,tasks}.py`, `backend/app/config.py`, `tests/backend/test_uploads*.py`, `tests/db/` | its tests |
| 3B downloads and deployment | `backend/app/api/downloads.py`, `backend/app/services/downloads.py`, `docker-compose*.yml`, `.env.example`, `frontend/nginx/nginx.conf`, `setup-openupscale.sh`, `scripts/{doctor,place}.sh`, `scripts/guards/guards.toml` (prefix `UPLOAD`), `tests/test_{nginx,setup,place}.py`, `tests/backend/test_result_downloads.py` | its tests |
| 3C pages | `frontend/src/lib/upload/`, components `upload/` and `results/`, the two pages, Settings, `frontend/package.json` | check, test, lint, knip, build |

Merge: 3A, 3B, 3C. **Exit**: a phone sends 20 photos over WiFi and downloads the zip; a 20 GB video survives a reload, a sleeping laptop and `docker compose restart api`; the limit, a full disk and the clean-up were each seen; the passphrase covers every new route; an update from 0.2.0 with the setup script keeps everything and adds the folder.

### P4 Bake-off (coordinator and owner; needs P2)

Section 10 of the research file: pictures, four tests, the rule. Work to do: `scripts/photo_quality.py` for "shrink and restore", from `scripts/quality.py`; the trial models through the group `photo-trial`; blind rounds in the app. Pictures and results stay out of the repository. **Exit**: the owner's ranking is in, the default is set, models that lost are out of the catalogue, and the licence page has the credits.

If it takes too long, 0.3.0 can go out with `x4plus`, and the better default follows in 0.3.1.

### P5 Documentation and release

`docs/photos.md` (use, what is kept and dropped), README, `docs/{handover,testing,models,licences,roadmap}.md`, the documentation site, `CHANGELOG.md`, release notes. Then an outside review of the whole change, the `release-round` skill, `scripts/release/build_push.sh`, and a fresh installation plus an update from Docker Hub.

### All checks, on the merged tree

```bash
.venv/bin/pre-commit run --all-files && .venv/bin/pre-commit run --all-files --hook-stage pre-push
.venv/bin/pytest
npm --prefix frontend run check && npm --prefix frontend test && npm --prefix frontend run knip && npm --prefix frontend run build
nvidia-smi && scripts/gpu_tests.sh && scripts/gpu_smoke.sh   # the cards are shared: look first
scripts/build_images.sh --check
```

## 12. Decisions

### For the owner

None of these stops P0 to P3.

| # | Question | Recommendation |
| --- | --- | --- |
| 1 | **Default photo model.** | Decide after the bake-off, by your blind ranking. Until then `x4plus` |
| 2 | **Models under CC-BY and CC-BY-SA.** Both best candidates are CC-BY. Commercial use is allowed with a credit, but where the author's training pictures came from is not known | Accept, with the credit in the app. The app only downloads them, and no image contains them. If not: `x4plus`, or 2xPublic (public-domain pictures) |
| 3 | **Uploads without a passphrase** when the page is open to the network | On, within the limits of section 8, with a clear note in setup. The stricter choice is off until a passphrase is set |
| 4 | **HEIC, WebP and AVIF come back as JPEG**, larger than the source, since almost everything opens JPEG | Yes; PNG and TIFF are a choice |
| 5 | **Place and date stay in the result**, as in the original | Keep, with a switch for the location. Results are private files until somebody shares them |

### Decided here

| Choice | Reason |
| --- | --- |
| Default size 2x, and only 2x and 4x | 12 MP at 4x is 192 MP, which few need; whole factors keep tiles exact |
| Photos beside the video on the card, not a second queue service | no hours of waiting, no new container |
| One `jobs` table for both | queue, lease, retry and batches are the same; a second table would copy them |
| Upload area as a media root | no second way to a file |
| tus inside the api | same sign-in and limits; the protocol allows a change of server |
| Colours kept, not converted | converting loses them (section 3) |
| Cleaning steps off by default, only suggested | a wrong guess removes real detail |
| Say in the metadata that the picture was enhanced | honest, and the standard's own word for it |
| Damaged files refused, not repaired | a half-grey picture in an archive is worse than a message |
| 7 days for uploads, 100 GB in all | the results stay; a set in use is never removed |

## 13. Risks

| Risk | Answer |
| --- | --- |
| New photo models show seams or colour drift | both are measured for each model before it is offered |
| Two programs on one card slow the film too much | measured in P1; if it loses over half, the lane rests between photos |
| libheif security releases | one version argument, Trivy at every release, a step in the handover |
| tuspyserver is abandoned | one wrapper file, tusd as fallback |
| Safari changes photos on upload (HEIC to JPEG, EXIF lost) | cannot be fixed by us: test on a real phone, and say in the documentation that AirDrop or a mounted folder keeps the original |
| The archive list in setup misses `photos/` | `tests/test_install.py` installs from the archive and runs `photo --help` |
