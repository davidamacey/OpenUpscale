# All models

These are the models that the command line and the web app offer. The name in brackets is what `--model` takes. How fast each one is: [Models measured](measured.md).

<!-- generate: models -->

## Downloads

Setup downloads the `core` group. Every file is checked against its checksum before it is used.

```bash
scripts/fetch_models.sh seedvr2        # a group, or the name of one file
```

On the **Models** page you can also download, check and remove each one.

<!-- generate: weights -->

The `grading` groups are not for upscaling: the [AI grade](../quality/ai-grade.md) uses them.
