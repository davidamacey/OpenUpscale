# Plan: OpenUpscale web app

Status: slices 0 to 3 built 2026-12-26 ([build plan](web_build_plan.md)). One app, built once and grown in slices: blind judging first, because the
[roadmap](../roadmap.md) pilot needs it, then everything else in the same interface. No separate throwaway viewer.

## Goal

Judge models blind, choose one per kind of source, then upscale shows and files with that choice and watch progress.
Judging stays in the app for good: every new model or setting is compared the same way before it is used.

## Shape (same as the other Open* apps)

- SvelteKit + TypeScript frontend; FastAPI backend; Celery + Redis with one worker per GPU; PostgreSQL.
- Look and layout: the same UI standard as the other Open* apps; copy the frontend layout, components and theme of
  OpenSpeakers.
- Dark theme only (2026-12-27): videos are judged against a dark surround, and a light page around them changes how
  bright they look. A light theme needs only a second set of the tokens in `frontend/src/app.css`.
- `docker compose`, `openupscale.sh` as the one entry script, `setup-openupscale.sh` for a fresh machine.
- The worker runs the stage 2 Python runner, so there is one implementation for the app and the command line. The
  runner sits behind a job interface, so the later Rust pipeline replaces it without changing the app.

## Run everything from the UI

Day to day, nothing needs a terminal once `openupscale.sh` has started the stack. The setup script only prepares a
fresh machine.

| Page | Does |
| --- | --- |
| Settings | GPU check and which cards to use, mounted folders and free space, engine smoke test |
| Models | list, download with checksum, enable, show licence and size; select for a round or a profile |
| Videos | browse the mounted media, see size, length and motion type, select files, folders or an excerpt |
| Judge | blind rounds and results |
| Queue | submit, watch progress, cancel, resume, review finished files |

## Folders and containers

Follow OpenSpeakers: paths come from a git-ignored `.env`, documented with placeholders in `.env.example`.

| Folder | Mounted | Rule |
| --- | --- | --- |
| Media roots (TV, movies, home videos) | read-only | the app can never change a source |
| Output | read-write | a separate folder, never inside a media root; finished files appear only after the checks |
| Model store | read-only for workers | a separate download step writes it |
| Work space (excerpts, intermediates, review copies) | read-write | on fast disk, size shown and cleaned up |

- A missing media folder is an error at start; Docker must not create an empty one (`create_host_path: false`).
- Containers run as the owner's user ID, not root. GPU workers get one card each.
- The browser sends record IDs, never paths; the server resolves them inside the mounted roots only.
- A development override mounts the source for hot reload, so models and pages can be worked on in the running stack.

## What it stores

| Record | Holds |
| --- | --- |
| Engine | name, version, weights checksum, settings; a new model is a new record, not new screens |
| Clip | source file, time range, kind of source, tuning or held out |
| Round | the clips and engines compared, with a shuffled hidden label for each output |
| Score | per clip and label: rank or tie, severe defect flag, note |
| Profile | the engine and settings chosen for a kind of source, and the round that chose it |
| Job | file, profile, GPU, progress, checks on the finished file |

## Slices, in order

### 0. The stack

Compose services, the mounts above, Settings, Models and Videos pages. The later slices add to these.

### 1. Blind judge (roadmap stage 3)

- Pick clips and engines, queue the renders, judge when ready.
- Same excerpt per engine, in sync: flip in place, side by side, zoom, pause, frame step. Audio from the source.
- The original excerpt beside them, unscored (2026-12-27): made by the worker with only the motion repair, kept with
  the review copies, and made again from the source for rounds that lack it (`backend/app/worker/originals.py`).
- Names and timings stay on the server until the scores for the round are saved, then are revealed.
- Review copies the browser can play (H.264 MP4) at high quality; keep the lossless outputs for checking.
- Results per kind of source, with the roadmap's acceptance rule applied (six of eight held-out clips, no severe
  defect).

### 2. Choose and re-judge

- Set the winner as the profile for a kind of source.
- When a model is added, run it against the current choice on the same held-out clips. It replaces the choice only
  if it passes the same rule.

### 3. Upscale

- Library browser over a read-only mount, preview with a before and after slider.
- Search over an index of the media folders, the rounds and the queue (2026-12-27). A task of the download worker
  makes the index each hour and reads only what changed; names come from the path
  ([guessit](https://github.com/guessit-io/guessit)), and the api adds Plex's titles when it loads its library, so
  only the api talks to Plex. Words are found with PostgreSQL trigram indexes and lists are paged by a cursor, as in
  OpenAudio; the search box and the address as in OpenSuite.
- Queue with progress, cancel, resume and the finished-file checks.

## Standards and checks

API, database, Python, Svelte and Docker rules apply: typed contract generated from the backend, integer keys
with public UUIDs, SQL only in the repository layer, cursor paging, query-plan tests, `npm run check` and build,
Trivy gate before images ship. A test proves that no engine name reaches the browser before a round is scored.

## Before coding

Read and cite the pinned docs for SvelteKit, FastAPI and Celery; copy the working layout of OpenSpeakers.
