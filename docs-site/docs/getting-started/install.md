# Install

```bash
git clone https://github.com/davidamacey/OpenUpscale.git && cd OpenUpscale
./setup-openupscale.sh          # the command line
./setup-openupscale.sh --web    # the command line and the web app
./setup-openupscale.sh --web --published    # the same, with less to build: two images come from Docker Hub
```

One of the three is enough. The part that runs the models holds NVIDIA's libraries and is always [put together on your machine](../operations/licences.md).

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
