# Backup and cleaning up

## What to keep

| What | Where | Can it be made again? |
| --- | --- | --- |
| finished files | `OUTPUT_DIR` | yes, in the time it took |
| uploaded files | `UPLOAD_DIR` | upload them again; they are deleted after a while anyway ([Uploading and downloading](../web-app/uploads.md)) |
| rounds, scores, video and photo presets, queue | the database | no |
| secrets | `secrets/` | no: the database password cannot be shown again |
| settings | `.env` | yes, by setup |
| weights and engines | `MODEL_STORE_DIR` | yes, downloaded or built |

Your source videos and photos are never changed.

## Save the database

```bash
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > openupscale.dump
```

## What cleans itself up

- Excerpts and lossless pictures of a round go once it is rendered and graded; the versions you judged stay.
- Previews go after a week, or sooner when they pass 20 GB together.
- Uploads go after `UPLOAD_KEEP_DAYS` without use; screen pictures of finished photos after a week.
- What a stopped worker left behind is removed.

`./openupscale.sh stop` keeps all data. The `engines` folder in the model store may be deleted at any time; the engines are built again when they are needed.
