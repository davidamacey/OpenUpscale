# Install

```bash
git clone https://github.com/davidamacey/OpenUpscale.git && cd OpenUpscale
./setup-openupscale.sh --published    # the command line and the web app, with the images from Docker Hub
```

Setup asks whether you accept NVIDIA's terms for some parts that [others may not simply pass on](../operations/licences.md). With your yes, your machine gets them from NVIDIA. Without them the `vsr` models are off and most others are slower.

To build the images on your machine instead, SeedVR2 included:

```bash
./setup-openupscale.sh          # the command line
./setup-openupscale.sh --web    # the command line and the web app
```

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

Get the new version with `git pull`, then run:

```bash
./setup-openupscale.sh --rebuild
./openupscale.sh start             # only with the web app
```

The database is brought up to date when the web app starts. Coming from a version that used PostgreSQL 17, read [Updating from PostgreSQL 17](../operations/updating-postgres.md) first.
