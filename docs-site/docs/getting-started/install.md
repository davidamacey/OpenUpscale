# Install

```bash
curl -fsSL https://raw.githubusercontent.com/davidamacey/OpenUpscale/main/setup-openupscale.sh | bash
```

It downloads the files that run OpenUpscale into `./openupscale`, checks your machine, asks a few questions, pulls the images and starts the app. Then open <http://127.0.0.1:5480>.

Setup asks whether you accept NVIDIA's terms for TensorRT and NVIDIA's own upscaler. Both are in the image and [stay off until you do](../operations/licences.md); without them the `vsr` models
are off and most others are slower.

:::warning[There is no sign-in until you turn it on]

The web page therefore listens on your own machine only. Before you open it to your home network, [set a passphrase](../web-app/access.md). Do not put it on the internet.

:::

<!-- include: docs/usage.md#install -->

## Check it

```bash
./openupscale.sh doctor
```

Then make your [first upscale](first-upscale.md). All options of setup: `./setup-openupscale.sh --help`.

## Updating

Run the same command again, from the folder that holds `openupscale/`. Settings, models and videos are kept. In a clone, get the new version with `git pull`, then:

```bash
./setup-openupscale.sh             # add --rebuild if you build the images
./openupscale.sh start             # only with the web app
```

The database is brought up to date when the web app starts. Coming from a version that used PostgreSQL 17, read [Updating from PostgreSQL 17](../operations/updating-postgres.md) first.

## Going back

Setup saves the database to `results/backups/` before it updates a running installation; the old version cannot read the database that the new one has changed. To go back, install the old version again, put the saved file back, and start:

```bash
curl -fsSL https://raw.githubusercontent.com/davidamacey/OpenUpscale/main/setup-openupscale.sh | bash -s -- --version X.Y.Z --no-start   # from 0.2.0
cd openupscale
scripts/backup.sh --restore results/backups/THE_FILE.dump
./openupscale.sh start
```

In a clone: `git checkout vX.Y.Z`, `./setup-openupscale.sh` (0.1.x: `./setup-openupscale.sh --published`), then the last two commands. Your videos, models and settings are not touched.
