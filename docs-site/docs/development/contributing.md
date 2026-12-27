# Contributing

<!-- include: CONTRIBUTING.md -->

## This site

```bash
cd docs-site
npm ci
npm start          # http://localhost:3000/OpenUpscale/
npm run build      # fails on a broken link or anchor
```

Text is written once. If the repository has a document for it, the page includes that document or a section of it; model, settings, command and API pages are made from the files the program reads. `docs-site/plugins/repo-content.ts` explains the comments that do this. Change the source, not the page.
