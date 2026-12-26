# Plan: OpenUpscale web app

Status: planned 2026-12-25, not started. One app, built once and grown in slices: blind judging first, because the
[roadmap](../roadmap.md) pilot needs it, then everything else in the same interface. No separate throwaway viewer.

## Goal

Judge models blind, choose one per kind of source, then upscale shows and files with that choice and watch progress.
Judging stays in the app for good: every new model or setting is compared the same way before it is used.

## Shape (same as the other Open* apps)

- SvelteKit + TypeScript frontend; FastAPI backend; Celery + Redis with one worker per GPU; PostgreSQL.
- Look and layout: the same UI standard as the other Open* apps; copy the frontend layout, components and theme of
  OpenSpeakers.
- `docker compose`, `openupscale.sh` as the one entry script, `setup-openupscale.sh` for a fresh machine.
- The worker runs the stage 2 Python runner, so there is one implementation for the app and the command line. The
  runner sits behind a job interface, so the later Rust pipeline replaces it without changing the app.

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

### 1. Blind judge (roadmap stage 3)

- Pick clips and engines, queue the renders, judge when ready.
- Same excerpt per engine, in sync: flip in place, side by side, zoom, pause, frame step. Audio from the source.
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
- Queue with progress, cancel, resume and the finished-file checks.

### Open question

Setup from the web page (GPU check, model downloads), or only through the setup script.

## Standards and checks

API, database, Python, Svelte and Docker rules apply: typed contract generated from the backend, integer keys
with public UUIDs, SQL only in the repository layer, cursor paging, query-plan tests, `npm run check` and build,
Trivy gate before images ship. A test proves that no engine name reaches the browser before a round is scored.

## Before coding

Read and cite the pinned docs for SvelteKit, FastAPI and Celery; copy the working layout of OpenSpeakers.
