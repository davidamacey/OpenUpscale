# Architecture

The command line is one script. For each video it starts a container with the model, and joins the new picture with the old sound. The web app adds a queue, a database and pages around the same script.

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
  script --> gpu{{Graphics card}}
  api -. titles, optional .-> plex([Plex])
```

## Services

| Service | Does | Can write to |
| --- | --- | --- |
| `frontend` | serves the pages and passes `/api` on | nothing |
| `api` | answers the pages; hands long work to the queue | database, output, work |
| `migrate` | brings the database up to date, once at each start | database |
| `worker`, `worker-2`, `worker-3` | upscales, renders rounds and previews, and grades; one task at a time on one card | output, work, engines |
| `downloader` | fetches weights and indexes the media folders | model store |
| `postgres` | jobs, rounds, scores, presets and the media index | its own volume |
| `redis` | messages between the services, and sign-ins | its own volume |

Media folders are mounted read-only everywhere. Every container has a read-only file system and no added privileges. The API, the workers and the downloader run as you, not as root.

## Code

| Folder | What |
| --- | --- |
| `openupscale.sh`, `scripts/` | the command line, motion detection, checks |
| `runner/` | the model runner: decoding, engines, encoding; one file for each concern |
| `grader/` | the measurements behind the AI grade and Suggest settings |
| `backend/` | API and workers (FastAPI, Celery, SQLAlchemy) |
| `frontend/` | the pages (SvelteKit) |
| `models/` | the lists of models and weights |

## When something stops

- Jobs are rows in the database, so a restart loses none. A running video starts again from its beginning.
- Each task renews a lease while it works. If a worker dies, its work is queued again once the lease has run out.
- Work whose card is full or switched off waits, or goes to another card with room.
- A finished file is written under another name first, and renamed only after its checks. A file that is already there is never replaced.
