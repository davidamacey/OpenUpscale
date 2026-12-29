# Architecture

The command line is one script. For each video it starts a container with the model, and joins the new picture with the old sound; for photos, one container takes them all, with the model kept loaded. The web app adds a queue, a database and pages around the same programs.

```mermaid
flowchart TB
  browser([Browser]) --> frontend[frontend<br/>nginx, SvelteKit]
  frontend --> api[api<br/>FastAPI]
  api --> postgres[(postgres)]
  api --> redis[(redis)]
  redis --> worker[worker<br/>one for each card]
  redis --> downloader[downloader<br/>weights, media index]
  worker --> postgres
  downloader --> postgres
  worker --> script[openupscale.sh<br/>and the model runner]
  worker --> photos[the photo runner]
  script --> gpu{{Graphics card}}
  photos --> gpu
  api -. titles, optional .-> plex([Plex])
```

## Services

| Service | Does | Can write to |
| --- | --- | --- |
| `frontend` | serves the pages and passes `/api` on | nothing |
| `api` | answers the pages, takes uploads and sends downloads; hands long work to the queue | database, output, work, uploads |
| `migrate` | brings the database up to date, once at each start | database |
| `worker`, `worker-2`, `worker-3` | upscales videos and photos, renders rounds and previews, and grades; one card each, where photos run beside a video when there is room | output, work, engines |
| `downloader` | fetches weights, indexes the media folders and checks uploaded files | model store, uploads |
| `postgres` | jobs, rounds, scores, presets and the media index | its own volume |
| `redis` | messages between the services, and sign-ins | its own volume |

Media folders are mounted read-only everywhere, and uploads are read-only for the workers. Every container has a read-only file system and no added privileges. The API, the workers and the downloader run as you, not as root.

## Code

| Folder | What |
| --- | --- |
| `openupscale.sh`, `scripts/` | the command line, motion detection, checks |
| `runner/` | the model runner: decoding, engines, encoding, and the photo runner; one file for each concern |
| `photos/` | reading, checking and writing photos: formats, colour, metadata |
| `grader/` | the measurements behind the AI grade and Suggest settings |
| `backend/` | API and workers (FastAPI, Celery, SQLAlchemy) |
| `frontend/` | the pages (SvelteKit) |
| `models/` | the lists of models and weights |

## When something stops

- Jobs are rows in the database, so a restart loses none. A running video starts again from its beginning.
- Each task renews a lease while it works. If a worker dies, its work is queued again once the lease has run out.
- Work whose card is full or switched off waits, or goes to another card with room.
- A finished file is written under another name first, and renamed only after its checks. A file that is already there is never replaced.
