# Photos

Make photos twice or four times as wide and high, on the command line or in the web app. The photos you give are only read; the results are new files in the output folder.

A model draws what is probably there. It can draw it wrong: see [small lettering](#small-lettering-can-come-out-as-nonsense). Keep your originals, and look at a preview before a large batch.

## On the command line

```bash
./openupscale.sh photo ~/Pictures/2004                       # a folder and everything below it, 2x
./openupscale.sh photo old.jpg --scale 4 --clean jpeg -o /path/out
./openupscale.sh photo ~/Pictures/2004 --dry-run             # what would happen
```

| Option | What it does |
| --- | --- |
| `-o DIR` | Output folder (default `./output`; never inside a media folder) |
| `--scale N` | `2` (default) or `4` |
| `--engine NAME` | The [model](#which-model): `x4plus` (default), `webphoto`, `bhi-dat2`, `anime6b`, `text2hd`, `general`, `x2plus`, `span`, `anime`, `lanczos` (plain resize), or `own-...` |
| `--clean WHAT` | `jpeg` or `noise`, removed [before the model](#cleaning-first); off by default |
| `--format F` | `same` (default), `jpeg`, `png` or `tiff` |
| `--quality N` | Of a JPEG, 1 to 100 (default 95) |
| `--no-location` | Leave out where the photo was taken |
| `--gpu N` | Graphics card (default 0, or `OPENUPSCALE_GPU`) |

`./openupscale.sh help photo` prints the same list.

A result is named after its photo, the scale and the model, as in `holiday.2x.x4plus.jpg`, in the same folders below the output folder. Two photos of one name in a folder (`a.jpg` and `a.heic`) keep their old endings in the new names.

Run the command again and finished photos are skipped, with a note when one was made with other settings. A photo that fails does not stop the others; the run then ends with an error and says which. The model stays loaded from photo to photo, so give many at once.

`photo` takes photos and `upscale` takes videos. Given the wrong kind, each names the other.

## In the web app

The **Photos** section has two tabs, **Upscale** and **Results**. This is the whole way, with the waiting cut out:

![A photo is uploaded, set to 4x, previewed beside a plain resize, queued, and compared with its original](../docs-site/static/img/app/upscale-a-photo.gif)

Photograph: Russell Lee, 1940, FSA/OWI Collection, [Library of Congress](https://www.loc.gov/item/2017877751/) (no known restrictions).

### Choose the photos

- **Upload**: drop photos or a folder on the page, or choose them. A large upload goes in parts and goes on after a lost connection. [Uploading and downloading](usage.md#uploading-and-downloading) has the limits and how long uploads are kept.
- **Folder**: choose one photo, several, or a whole folder from the pictures folder (`MEDIA_PICTURES` in `.env`). Your files are only read.

![The Photos page: an uploaded folder of eight photos is chosen, with the size, kind and file type beside it](../docs-site/static/img/app/photos.webp)

The photographs are from the Library of Congress and Wikimedia Commons; [Licences](licences.md#pictures-on-the-documentation-site) names their makers.

### Choose how

The panel says what each photo will become: its size, format and colours, what is changed on the way, or why it cannot be taken.

- **Size**: 2x or 4x.
- **What is it?**: a photo, a photo from the web, an old photo, a drawing or text. Each has a suggested model, until you choose one after [blind rounds](#judge-models-on-your-own-photos).
- **Clean first**: nothing, compression marks, or noise.
- **File type**: as the photo, JPEG, PNG or TIFF.
- **Keep where it was taken**: clear it to leave the location out.
- **More**: the model, the quality of a JPEG, what to do when the finished file is there, and the graphics card if you have more than one.

A model that is not downloaded yet has a button for it. Settings that you use often can be saved as a preset.

### Look at a part first

Choose one photo in the folder and drag a frame over the part that matters: a face, lettering, fine texture. The preview shows up to three settings and a plain resize of that part, at true size. A preview shows at most 2048 pixels a side, so the part is at most 1024 pixels wide and high at 2x, and 512 at 4x. From a preview card you can upscale the photo or use its settings for all you chose.

![A preview with a line to drag: a plain resize on the left, x4plus at 4x on the right, where the lettering on the awning is sharper](../docs-site/static/img/app/preview.webp)

Photograph: Russell Lee, 1937, FSA/OWI Collection, [Library of Congress](https://www.loc.gov/item/2017735819/) (no known restrictions).

### Queue them

The plan says about how long the batch takes and how much room it needs, and what is left out and why. Then **Upscale N photos**. The **Queue** page shows photos beside videos and can show one kind only. A finished job has **Before and after** and **Download**.

### Results and downloads

Finished photos appear under **Results**, failed ones first with the reason. Open one to compare the whole photo with a wipe, or a part at true size, to download it, or to run it again with other settings. **Download all** gives a batch as one zip.

![A finished photo: the original on the left of the line, the result on the right, and a small picture to choose the part](../docs-site/static/img/app/result.webp)

Photograph: Russell Lee, 1940, FSA/OWI Collection, [Library of Congress](https://www.loc.gov/item/2017877751/) (no known restrictions).

### Judge models on your own photos

On the preview, **Add this part to a blind round** collects up to 8 areas. On the **Judge** page, a round shows them made by 2 to 6 models under the names A, B and so on. For photos there is one more question: is it still the same picture? With the results of scored rounds you choose the model for each kind of photo. There is no AI grade for photos.

A photo that is part of a round that is not scored yet cannot be downloaded, so that the files do not give away which model is which.

## Which model

| Your photo | Start with |
| --- | --- |
| From a camera or phone, or an old scan | `x4plus` |
| From the web or a messenger, small or compressed | `webphoto`; `x4plus`, or `--clean jpeg`, when it is heavily compressed |
| Drawing, cartoon, anime | `anime6b` |
| Printed text, a screenshot with lettering | `text2hd` |
| One that matters, and time does not | `bhi-dat2`, very slow |

No model has been chosen for photos by a blind test yet, so these are starting points. What we saw on a few photos:

- `x4plus` gives a lot of detail and can invent texture.
- `webphoto` leaves faint ghost rings on heavily compressed JPEGs. Cleaning the compression first, or `x4plus`, avoids them. A blurred photo stays soft with it.
- `general` makes film photographs look painted, and takes grain for noise.
- `text2hd` is for lettering only, and fails on very small text.
- `public2x` and `bhi-dat2-clean` sharpen foliage too much. They are on trial: setup does not download them.

`bhi-dat2` takes about seven times the work of `webphoto`. Every model has its own size (`webphoto` enlarges 4x, `text2hd` 2x); the difference to the size you asked for is made up by a plain resize, so `text2hd` at 4x is half plain resize.

The [list of photo models](models.md#photo-models) has their files, and [Licences](licences.md#photo-models-and-whom-to-name) whom to name when you pass on what they made.

### Cleaning first

`--clean jpeg` (**Compression marks**) takes the blocks and ringing of strong JPEG compression away before the model sees them. `--clean noise` (**Noise**) does the same for the noise of an old digital camera, and can take film grain and fine texture with it. Both cost fine detail on photos that have no such damage, so both are off unless you ask.

### Small lettering can come out as nonsense

A part of a photograph from 1940, enlarged 4x: on the left a plain resize, on the right `x4plus`. The headline is sharper. The small print was unreadable before, and now reads as letters that were never there. Do not rely on enlarged lettering, numbers or faces that were only a few pixels wide.

![Left, soft but faithful lettering; right, a sharp headline above small print turned into nonsense signs](../docs-site/static/img/samples/small-print.jpg)

Photograph: Louise Rosskam, FSA/OWI Collection, [Library of Congress](https://www.loc.gov/item/2017764717/) (no known restrictions).

## Which files

It takes JPEG (`.jpg`, `.jpeg`, `.jpe`, `.jfif`), PNG, TIFF, WebP, AVIF and HEIC (`.heic`, `.heif`, `.hif`), and writes JPEG, PNG or TIFF. The content of a file counts, not its name.

With `same`, a JPEG, PNG or TIFF keeps its format. HEIC, WebP and AVIF become JPEG, or PNG when they have transparency.

Refused, with the reason:

- Camera RAW files: export them as TIFF or JPEG first.
- GIF and JPEG XL.
- HDR photos (PQ or HLG).
- Animations, bursts, and files with several pictures, such as a multi-page TIFF.
- Damaged, cut-off or empty files, and pictures with other than 8 or 16 bits a channel.
- A transparent photo when you ask for JPEG.

## What is kept, converted and dropped

### Kept

- Colours: pixel values and the colour profile stay as they are, so Display P3 and Adobe RGB photos stay what they were. Grey stays grey.
- 16 bits, in PNG and TIFF. A JPEG has 8.
- Transparency.
- The metadata: date taken, camera, location, captions and keywords. Print size stays the same when the file states a resolution of 150 dpi or more.

### Converted

- A rotation that the camera noted is applied to the pixels.
- Colours of unusual kinds (CMYK, Lab, linear light, some PNG colour chunks) become sRGB. A profile that does not fit the picture is dropped, with a note.
- 10 and 12-bit AVIF becomes 16-bit.

### Dropped

- Built-in thumbnails and previews, which would show the old picture.
- Content credentials (C2PA): their signature is of the old file.
- Gain maps, depth maps, the video of a motion photo and other extra pictures.
- With `--no-location`: the location tags, place names, and the camera maker's private notes, which can hold a location.

Every result notes in its history which model and settings made it, and marks itself as algorithmically enhanced (IPTC). The command line leaves a cleaning step out of the file name; the web app puts it in (`.clean-jpeg`).

Each result is read back and checked for size, profile, direction, black pictures and colour drift before it counts as done. A photo that fails the check is reported as failed.

## Limits

| What | Limit |
| --- | --- |
| A photo given | 200 megapixels and 1 GB |
| A result | 400 megapixels: take 2x for large photos |
| A JPEG result | 65,535 pixels a side |
| Photos in one request of the web app | 10,000 |
| Previews waiting | 10 |

Uploads have [limits of their own](usage.md#uploading-and-downloading).

The graphics card needs 3 GB free. In the web app, photos wait until the card has the larger of 3 GB and **Card memory to find free** (Settings, 5 GB at first), so on a card that a large video model fills they wait for the video. A paused queue holds photo jobs too; previews still run.

## Who can see uploaded photos

There are no accounts. Until you turn on sign-in, everyone who can open the page can upload, look at and download every photo in it, yours too. The page listens on your own machine only until you change that. Read [who can open it](usage.md#who-can-open-it) before you let others reach it, or set `UPLOADS=off` in `.env`.
