# From source to finished file

```mermaid
flowchart TB
  source[Source file] --> decode[Decode<br/>CPU]
  decode --> motion[Repair motion<br/>and clean up]
  motion --> colour
  subgraph card [On the graphics card]
    colour[Colours to RGB] --> model[Model]
    model --> resize[Resize to the<br/>asked height]
    resize --> grain[Grain, optional]
    grain --> nvenc[Encode<br/>NVENC]
  end
  nvenc --> join[Join with sound,<br/>subtitles, chapters]
  source --> join
  join --> check[Check] --> file[Finished file]
```

Decoding, the model and encoding run at the same time. The picture stays on the card from the colour conversion to the encoder, and is encoded once.

## Motion

Old video is often not stored as whole frames. A model would take the comb lines for detail, so they are repaired first. `info` shows what was found, and `--motion` overrides it.

| Mode | The source is | What is done |
| --- | --- | --- |
| `progressive` | whole frames | nothing |
| `ivtc` | film spread over 30 frames a second | the 24 film frames are put back |
| `match` | whole frames stored as mixed fields | the fields are matched again |
| `bob` | true interlaced video | one frame for each field, so 50 or 60 a second |

The file is sampled in five places, and one mode is used for all of it. If parts look different, a note says so. A file that mixes film and video needs a check by eye.

## Shape and colour

- Pixels that are not square are taken into account: 4:3 becomes 1440x1080 at 1080 lines. No black bars are added.
- The result is BT.709, the standard for HD. SD colours are converted, not only relabelled.
- HDR video is refused for now.

## Engines

Each model runs in the fastest form that proves itself:

1. **TensorRT**, built once for each model and kind of card. It is kept in the engine folder and can be deleted at any time.
2. **PyTorch** in half precision.
3. **PyTorch** in full precision, the reference.

Some models use TensorRT for their first stages and PyTorch for the rest. Which form ran is in the log. [How quality is measured](../quality/measuring.md#psnr-against-full-precision) has the limits.

## Photos

A photo goes another way. It is decoded on the processor, turned as the camera noted, and cleaned first if asked. The model takes it in overlapping tiles, so that its size does not depend on the card's memory, in PyTorch. The result is brought to 2x or 4x, the colour of the source is put back, and it is written with the source's colour profile and metadata. It is then read back and checked. [Photos](../photos.md#what-is-kept-converted-and-dropped) lists what is kept.

## Sound, subtitles, chapters

They are copied from the source. Only what the new file type cannot hold is converted. Chapters are kept, and in MKV the fonts of subtitles too. If the picture starts later than the sound, that distance is kept.
