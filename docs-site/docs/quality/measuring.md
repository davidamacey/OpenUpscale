# How quality is measured

No single number says whether an upscale is good. OpenUpscale uses different measures for different questions, and your eyes for the last one.

| Question | Measure | Where |
| --- | --- | --- |
| Is this model better on my videos? | your blind ranking | [Judging](../web-app/judging.md) |
| Does a version have a defect that I may have missed? | the AI grade, shown after you score | [The AI grade](ai-grade.md) |
| Is the fast engine the same as the model? | PSNR and the largest difference | every run |
| How much did the encoder lose? | VMAF, and CAMBI for banding | [Encoding](encoding.md) |
| Is the file whole? | length, pictures, sound and subtitle tracks | every run |

## Blind ranking

It answers the real question, and it is the only measure here that decides anything.

**Limits.** One person's taste, on the screen used, for the clips chosen. A few clips of one show say little about another. That is why the rule asks for eight held-out clips, and why a mix of titles is better than many clips of one.

## PSNR against full precision

Faster forms of a model (TensorRT, half precision) round differently. The first 8 pictures of every run are compared with the same model in full precision. An engine passes at 50 dB or more with no value further off than 3 of 255. If one fails, the next takes over: TensorRT, then PyTorch, then PyTorch in full precision.

**Limits.** It shows that the engine does what the model does, not that the model does something good. A normal run checks its first pictures only.

## VMAF and CAMBI

VMAF compares the encoded file with the lossless pictures that the model made. It was used to set the three quality words, and does not run on your files. CAMBI, part of VMAF, measures banding: 0 is none, and from about 5 it annoys.

**Limits.** VMAF says how near the file is to the model's picture, not whether that picture is good. It must not be used alone to compare models: an old video has no perfect original to compare with, and sharpening can raise it. The figures per model below come from good pictures that were made bad for the test. The same number from two codecs can still look different.

## The AI grade

It compares each version with a plain resize of the same clip. See [The AI grade](ai-grade.md) for what goes into it.

**Limits.** It is experimental. Its limits were set on three real clips and have not been shown to agree with a person's rankings.

## Checks on every file

A result gets its name only after its length, pictures, sound and subtitle tracks were compared with the source. It may be 2 seconds shorter at most, and missing pictures are reported. Another check stops a run whose pictures suddenly become much brighter or darker than the source.

**Limits.** These find broken files, not ugly ones.

<!-- include-if-present: docs/quality.md -->
