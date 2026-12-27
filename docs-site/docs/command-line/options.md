# Commands and options

This is what `./openupscale.sh help` prints. `./openupscale.sh help <command>` has examples for one command.

<!-- generate: help -->

## Environment

These change a single run. They are for testing and problems, not for daily use.

| Variable | Effect |
| --- | --- |
| `OPENUPSCALE_GPU` | the card when `--gpu` is not given |
| `OPENUPSCALE_ENCODER` | `x265` keeps encoding on the processor, for every codec |
| `OPENUPSCALE_DECODE` | `card` decodes on the graphics card where that gives the same pictures; it is no faster, and it does not notice damaged files |
| `OPENUPSCALE_CHECK` | how many pictures are compared with the model in full precision (8); `0` compares all |
