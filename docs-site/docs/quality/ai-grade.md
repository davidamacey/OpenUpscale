# The AI grade

<!-- include: docs/testing.md#the-ai-grade lead -->

## What goes into it

Every measurement is a difference from the plain resize of the same clip.

| Part of the grade | Weight | What it looks at |
| --- | --- | --- |
| blockiness | 40% | the 8-pixel blocks of strong compression |
| sharpness | 20% | how blurred edges are |
| ARNIQA | 20% | a learned score for single pictures |
| UVQ | 20% | Google's learned score for video |

| Guard | Raises a flag when |
| --- | --- |
| halo | edges get bright or dark lines that the source does not have |
| drift | the picture moves too far from the source |
| invented | the content no longer matches |
| lettering | text reads differently |
| flicker | neighbouring pictures change more than the motion explains |
| face (optional) | a face no longer matches the same person |

The scale runs from 0 to 100, with 50 for the plain resize. A version with a flag gets 45 at most. If a measurement fails there is no grade, rather than a guess.

## What it may and may not do

- It is **never shown before you have scored** the round. While you judge, the page does not even say that a grade exists for a version.
- It **never decides a winner**, and has no part in **Suggest settings**.
- It is marked **experimental** until it orders versions as you do. That takes at least 24 held-out clips from 8 titles with 75% agreement, 10 severe defects of which it flagged 80%, and doing better than simple rules such as "the sharpest wins". **Judge** shows how far it is.

It runs on your machine. Settings: `AI_GRADE` and `AI_GRADE_FACES`, in the [settings file](../reference/settings.md).
