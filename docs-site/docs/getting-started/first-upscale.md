# First upscale

## 1. Look at the file

```bash
./openupscale.sh info "episode.avi"
```

This shows the codecs, size, shape and frame rate, and how the frames were stored: `progressive`, `ivtc`, `match` or `bob`. [Motion](../how-it-works/pipeline.md#motion) explains the four.

## 2. Preview 30 seconds

```bash
./openupscale.sh preview "episode.avi"
./openupscale.sh preview "episode.avi" --model span --start 600
```

You get the sample and a side-by-side picture in `output/previews/`: a plain resize on the left, the model on the right. The default model, `anime`, was made for animation. For live action, try `--model span`.

## 3. Upscale

```bash
./openupscale.sh upscale "episode.avi"
./openupscale.sh upscale "My Show/" -o /path/out
```

A folder keeps its structure in the output. Stop it at any time and run the same command again: finished files are skipped.

The first run of a model on a card is slower, because its engine is built once for that kind of card.

## Next

- Not sure which model? [Compare them blind](../command-line/compare.md).
- Files too large, or for an older player? [The finished file](../quality/finished-file.md).
- Rather use a page than a terminal? [The web app](../web-app/overview.md).
- Photos? [Photos](../photos.md).
