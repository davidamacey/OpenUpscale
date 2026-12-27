# Upscaling files and folders

<!-- include: docs/usage.md#what-it-does -->

## What to expect

<!-- include: docs/usage.md#what-to-expect -->

## Several cards

Start one run for each card on the same folder. They share the work, and no file is made twice:

```bash
./openupscale.sh upscale "My Show/" --gpu 0
./openupscale.sh upscale "My Show/" --gpu 2     # in another terminal
```

The numbers are those of `nvidia-smi`.
