# Install

```bash
git clone https://github.com/davidamacey/OpenUpscale.git && cd OpenUpscale
./setup-openupscale.sh          # the command line
./setup-openupscale.sh --web    # the command line and the web app
```

The repository is not published yet: until it is, use your own copy.

<!-- include: docs/usage.md#install -->

## Check it

```bash
./openupscale.sh doctor
```

Then make your [first upscale](first-upscale.md). All options of setup: `./setup-openupscale.sh --help`.

## Updating

Get the new version, then run:

```bash
./setup-openupscale.sh --rebuild
./openupscale.sh start             # only with the web app
```

The database is brought up to date when the web app starts. Coming from a version that used PostgreSQL 17, read [Updating from PostgreSQL 17](../operations/updating-postgres.md) first.
