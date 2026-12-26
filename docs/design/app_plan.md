# Plan: OpenUpscale web app

Status: proposed 2026-12-24, not started. Build after the model pilot in [the roadmap](../roadmap.md), so the
app is built around models that are known to look good.

## Goal

Pick a show or file in the browser, see a before/after preview, choose a preset, queue it, watch progress.

## Shape (same as the other Open* apps)

- SvelteKit + TypeScript frontend; FastAPI backend; Celery + Redis with one worker per GPU; PostgreSQL.
- `docker compose`, `openupscale.sh` as the one entry script, `setup-openupscale.sh` for a fresh machine.
- The worker calls the same engine steps as the command line (probe, deinterlace, model, encode), moved into one
  Python package so there is one implementation. The CLI then calls that package.

## Look and layout

The same UI standard as the other Open* apps: copy the frontend layout, components and theme of OpenSpeakers.

## First piece: blind review page (needed for the pilot, before the rest of the app)

Plays one excerpt per engine under hidden labels, in sync: flip in place, side by side, zoom, frame step, score,
reveal. Encode review copies the browser can play (H.264 MP4) at high quality.

## First version

1. Library browser over a read-only mount.
2. Preview job with before/after slider.
3. Upscale queue with progress, cancel and resume.

## Standards and checks

API, database, Python, Svelte and Docker rules apply: typed contract generated from the backend, integer keys
with public UUIDs, cursor paging, query-plan tests, `npm run check` and build, Trivy gate before images ship.

## Before coding

Read and cite the pinned docs for Celery, FastAPI and the chosen engine; copy the working layout of OpenSpeakers.
