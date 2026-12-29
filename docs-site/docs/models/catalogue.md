# All models

These are the models that the command line and the web app offer. The name in brackets is what `--model` takes for videos and `--engine` for [photos](../photos.md#which-model). How fast each one is: [Models measured](measured.md).

<!-- generate: models -->

## Downloads

Setup downloads the groups `core` and `photo`. `photo-trial` is for comparing models only. Every file is checked against its checksum before it is used.

```bash
scripts/fetch_models.sh core photo      # what setup downloads
scripts/fetch_models.sh photo-trial     # the models on trial
```

On the **Models** page you can also download, check and remove each one.

<!-- generate: weights -->

The `grading` groups are not for upscaling: the [AI grade](../quality/ai-grade.md) uses them.
