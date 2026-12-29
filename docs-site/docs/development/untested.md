# Roadmap and what is untested

## What is untested

| What | State |
| --- | --- |
| which model is best for each kind of source | not settled: blind rounds on held-out clips have to show it. The presets start with suggestions |
| the AI grade | limits set on three real clips; agreement with a person not shown |
| clean-up strengths | set by measuring a few clips with known damage; not judged by eye |
| AV1 on the graphics card | built, never run: the machine it was made on has no card with an AV1 encoder (RTX 40 or newer). Its quality numbers are derived from HEVC's |
| split-frame encoding above 2112 lines | built; the gain on cards with several encoders is not measured |
| uploads of many GB, and from phones | the parts, breaks and limits are tested with small files on one machine |
| the web app on a real phone | laid out for narrow screens, not tried on real phones |
| which model is best for each kind of photo, and the default `x4plus` | no blind test yet; the advice comes from a few photos looked at by eye |
| speed of photos | only measured on a busy machine, so no figures are given |
| photos from many cameras and phones | formats, colour and metadata are tested on generated files |
| motion detection | tested on generated clips; not confirmed on a range of real episodes. Fast pans in interlaced video and mostly still film are the weak spots |
| files that mix film and video | one motion mode for the whole file |
| HDR | refused |
| a whole season | whole episodes ran through the queue, on one card and on two at once; a season in one go did not |
| other machines | developed on one Linux server with RTX A6000 and RTX 3080 Ti cards; other distributions and cards are not tried |

Encoding was measured on short clips, and speeds on one machine. The pages with the numbers say how.

## What is next

1. A pilot: blind rounds for each kind of source and of photo, to replace the suggestions by results.
2. A full season from start to end, with playback and restarts checked.
3. Models that look at several pictures at once, for scenes that single-picture models fail on.
4. Measurements on newer cards, AV1 first.
5. More speed, where the measurements show time is lost.

Not planned: upscaling SD to 4K by default, and face restoration unless the owner of the machine switches it on.

The working plan with its details is in the repository: [docs/roadmap.md](../../../docs/roadmap.md).
