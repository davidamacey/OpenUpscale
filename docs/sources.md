# Which videos are worth upscaling

General advice for a collection of old video. The groupings are judgement from file headers and reading, **not tested**: blind rounds decide.
Take stock of your own with `scripts/inventory.py` ([testing](testing.md#inventory)).

## TV and films

| Kind | Advice |
| --- | --- |
| Live-action sitcoms and dramas from DVD or tape | The real candidates. Test a live-action 2x model against the plain resize. |
| Shows of the last twenty years that you have in SD | Most were produced in HD: get an HD copy instead. |
| Drawn animation | The cheapest, and usually the best result: `anime`. |
| Archive, documentary, tape | Careful: repair the motion and resize plainly first. A model can invent detail in archive footage. |
| Widely released films | An official HD disc usually beats upscaling. Upscale what cannot be bought. |
| 720p or higher already | Leave alone. |

Check for an official HD release before spending weeks of a graphics card on a long show: several old series have been rescanned from film.

What old rips look like: mostly XviD (`.avi`) or H.264 at about 1 Mbps, so compression damage matters as much as size. Many are under 400 lines, and
one show can have a dozen frame sizes. Headers often leave out the field order, and a few give a wrong length: run `./openupscale.sh info` on one episode first.

## Home videos

| What | Codec, size | Notes |
| --- | --- | --- |
| Early digital camera | Motion JPEG, 640x480 or 320x240 | noisy, progressive; a good first test |
| Old Windows exports | WMV or MS-MPEG4, 320x240 | heavily compressed; look for the original |
| Very old phone or web clips | 176x144 to 352x288 | below the 360 lines that NVIDIA advises for its model; expect little |
| DV camcorder | `dvvideo`, 720x480 or 720x576 | interlaced: one picture per field (`bob`) |
| MPEG-1 and MPEG-2 | 352x240 to 720x576 | check the field order of each file |
| HD camcorder, interlaced | 1080 lines | may need only deinterlacing, not upscaling |

Clips of a few seconds beside photos are usually the motion part of a phone picture: leave them. Rotation, uneven frame times and camcorder formats are
handled; try one of each kind first, and keep the originals. Do not use face restoration on people you know without comparing the faces with the source.

## How long it takes

Measure one episode, then calculate:

- hours of work = hours of video / speed, where speed is hours of video finished per hour, start-up and checks included;
- days = hours of work / (24 x the share of the day that the card is free);
- size in GB = hours of video x Mbps x 0.45;
- energy in kWh = hours of work x watts of the whole machine / 1000.

True interlaced video gives 2.5 times as many pictures as film from the same minute, so it takes that much longer.
