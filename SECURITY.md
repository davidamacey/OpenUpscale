# Security

Report a vulnerability through GitHub's private vulnerability reporting once the repository is published.
OpenUpscale runs locally. The images it uses are pinned by digest and scanned with `scripts/scan_images.sh`; the web app's containers run read-only and without privileges. Sign-in is off until you set a passphrase: see [docs/usage.md](docs/usage.md#who-can-open-it).
