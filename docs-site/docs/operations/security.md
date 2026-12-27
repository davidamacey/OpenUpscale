# Security

<!-- include: SECURITY.md -->

## What protects your files

- Media folders are mounted read-only, and the scripts refuse to write inside them.
- Models run without network access.
- Weights are checked against their checksums. A [model of your own](../models/own-model.md) must be `.safetensors`, which cannot run code when it is opened.
- Secrets are files that only you can read, not settings. `doctor` checks that.

Who can open the page, sign-in and reverse proxies: [Who can open it](../web-app/access.md).

## Checking the images

<!-- include: docs/usage.md#checking-the-images -->
