# Using OpenUpscale

## Install

`./setup-openupscale.sh` checks the machine, says what it will download and how big it is, then installs only what is missing. Run it again at any time. After updating OpenUpscale, add `--rebuild` to build the images again. Settings are saved only when the whole run succeeds.

| Installed | Download | On disk |
| --- | --- | --- |
| video2x engine (default model) | 1.9 GB | 3 GB |
| model runner and weights (`span`, `x2plus`, `anime`, `general`, `vsr`; skip with `--no-runner`) | 4.9 GB | 8.6 GB |
| web app, with `--web` | about 1 GB | 2 GB |

For scripts, add `--yes` (nothing is asked) and give the choices as options:

```bash
./setup-openupscale.sh --web --yes --media /mnt/media --movies /mnt/films --port 5480
```

`--media DIR` looks for `tv`, `movies`, `home` and `pictures` folders inside `DIR`. A kind that is not found gets an empty folder, so no file needs editing. `--models-dir DIR` puts the weights elsewhere. `--dry-run` shows the downloads and changes nothing.

Docker, the NVIDIA driver, the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html) and ffmpeg need administrator rights, so setup does not install them: it says which is missing and how to add it.

## When something is wrong

`./openupscale.sh doctor` checks ffmpeg and NVENC, Docker and its NVIDIA runtime, the GPUs and their free memory, images, weights, disk space and the web app. Every problem comes with a fix line.

## What it does

- Keeps the picture's shape (4:3 becomes 1440x1080, with no black bars baked in).
- Restores how frames were stored: inverse telecine for film, field-rate deinterlacing for interlaced video.
- Copies audio and subtitles unchanged.
- Never modifies source files, and refuses to write inside the source folder.
- Writes each file completely before giving it its name, and skips finished files.

## What to expect

- Preview before a long run. The default model was made for animation: on live action it sharpens edges and removes noise, but can make skin, wood and fabric look smooth or painted and can distort small text.
- It is not quick: a 30 s 640x480 sample took about 3 minutes on an RTX A6000 that other jobs were also using.
- Motion detection is automatic but not infallible. Check `info` and a preview; override with `--motion`.

## Web app

```bash
./openupscale.sh start   # then open http://127.0.0.1:5480
./openupscale.sh status
./openupscale.sh logs api
./openupscale.sh stop
```

Settings are in `.env`, which setup writes (`.env.example` explains each). There is no sign-in: the page listens on this machine only unless `APP_BIND` says otherwise. To have [OpenSuite](https://github.com/davidamacey/OpenSuite) check it, add `docker-compose.suite.yaml` to `COMPOSE_FILE`. Set `PLEX_URL` and `PLEX_TOKEN` for titles and artwork from Plex; without them the browser uses pictures beside the videos or a still frame.
