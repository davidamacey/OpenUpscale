# Judging models blind

Which model is best depends on the material and on your eyes. Videos and photos are judged in rounds of their own, and their results are kept apart; [Photos](../photos.md#judge-models-on-your-own-photos) says what differs for photos. A blind round shows you the same excerpts from several models as A, B, C and so on, in random order. You rank them, and only then see which is which.

![A blind round of photos: the original beside the versions A, B and C, without the names of the models](/img/app/judge.webp)

Photograph: Frances Benjamin Johnston, 1900, Library of Congress, via [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Log_farmhouse,_Roanoke_County,_Virginia_LCCN96505728.jpg) (public domain).

## Make a round and rank it

<!-- include: docs/testing.md#test-a-short-segment-in-the-web-app -->

- A round holds up to 8 clips of 2 to 60 seconds each.
- Keep **Plain resize** among the models: one that does not beat it is not worth its time.
- Tick **Held-out clips** if you did not use these clips to try things out. Only those count for the rule below.
- Rank 1 is best, and ties are allowed. Tick **Severe defect** for something you could not accept.
- Your marks stay in the browser until you save them. Saving reveals the models and cannot be undone.

## Viewer keys

<!-- include: docs-site/snippets/viewer-keys.md -->

## How a model passes

**Results** counts, for each kind of source, the clips each model won. A model passes when it has at least eight held-out clips, wins six of eight of them or more, and had no severe defect.

## The model for each kind of source

Under **Model used for each kind of source** you choose the model yourself; passing does not choose it for you. Your presets for that kind use it from the next video you queue. Videos already in the queue keep the model they had.

## What keeps it blind

- The server does not send model names or grades of a round until its scores are saved, so they are not in the page either.
- No preview can be made of a part of a video that is in a round without scores, and an earlier one is hidden, since previews name their models.
- After rendering, the app may also [measure the versions](../quality/ai-grade.md). It says nothing about the result before you have scored.
