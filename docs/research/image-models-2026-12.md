# Still-image models (2026-12-28)

Which models OpenUpscale should offer for photos, scans and drawings. **Nothing was run here**: no GPU job and no weight download. Facts come from repositories, licence files, model cards, release assets and papers read on this date.

How to read it: "claimed" = the model's own authors; "small test" = somebody else, but few pictures; `UNVERIFIED` = not confirmed; "Design" = my judgement. Licence notes are a reading of the texts, not legal advice. File sizes are decimal MB or GB.

## 1. Short answer

| Use | Offer | Weights licence | Size | Runs in today's runner |
| --- | --- | --- | --- | --- |
| **Photo, default** | `4xNomosWebPhoto_RealPLKSR` | CC-BY-4.0 | 30 MB | Spandrel loads it; large photos need tiling (section 9) |
| Photo, slower and more careful | `4xBHI_dat2_real` (DAT2) | CC-BY-4.0 | 140 MB | same |
| Drawing or anime | `RealESRGAN_x4plus_anime_6B` | BSD-3-Clause repository | 18 MB | same |
| Text and documents | plain resize first; `2x_Text2HD_v.1-RealPLKSR` as a choice | CC-BY-SA-4.0 | 30 MB | same |
| Optional first step: JPEG blocks | `1xDeJPG_realplksr_otf`, or FBCNN with a strength setting | CC-BY-4.0; Apache-2.0 | 30 MB; 288 MB | same; the 1x step is new |
| Optional first step: noise | SCUNet (PSNR version) | Apache-2.0 code, MIT release repository | 72 MB | same |
| "Redraw detail", off by default, with a warning | **SeedVR2** (3B or 7B), against **Kandinsky ImageSR 2.0** | Apache-2.0; MIT | 3.4 to 8.3 GB; 2.1 to 7.9 GB | no: needs its own process |
| Faces | **no face model** | | | |

These are candidates for the bake-off in section 10, not proven winners. **No independent test on a fair number of real old photos was found for any of them.** The default is picked for training on the right kind of damage, a clear licence, small size, and because another open-source app chose it for photos. `RealESRGAN_x4plus` and `general`, both installed already, are the baseline to beat.

Three points decide most of this:

1. **Fast models keep what is there; diffusion models redraw it.** In every independent test found, diffusion models changed letters, eyes or patterns (section 4).
2. **Many of the popular models cannot be used freely.** UltraSharp, Remacri, SUPIR, HYPIR, InvSR and CodeFormer are non-commercial (section 7).
3. **The missing part is tiling, not a model.** The runner gives the model the whole picture in one call. A 12-megapixel photo at 4x is 192 megapixels.

## 2. Per kind of picture

| Picture | First choice | Second choice | Avoid |
| --- | --- | --- | --- |
| Clean but small | `4xBHI_dat2_multiblur` or `4xNomos2_hq_dat2` (made for undamaged input) | default photo model | `4xNomos2_hq_*` on damaged pictures: the author says non-degraded input only |
| JPEG-compressed, web or phone | default photo model: JPEG and WebP recompression were in its training | DeJPG first, then a clean model | clean-input models: they sharpen the blocks |
| Noisy (old digital camera) | `4xBHI_dat2_real` or the default | SCUNet at 1x, then a clean model; `general` with its denoise blend | `4xBHI_dat2_multiblurjpg`: not trained on noise |
| Blurry or old scan | default photo model: honest, will stay soft | SeedVR2, or Kandinsky at creativity 0 to 2, labelled as redrawn | promising a repair: no upscaler here removes scratches or creases |
| Anime or drawing | `RealESRGAN_x4plus_anime_6B` | `4xHFA2k` (ESRGAN, 67 MB, CC-BY-4.0); `anime` (installed) for speed | photo models: they add texture to flat colour |
| Text or document | plain Lanczos, or Text2HD | default photo model | every diffusion model: they can swap letters |
| Faces, small or blurred | same model as the rest of the photo | none | face restorers, and diffusion without a warning |

An app cannot be sure which row a picture belongs to. Design: let the user pick photo, drawing or text, and only suggest the JPEG and noise steps.

## 3. Fast models

All load in Spandrel 0.4.2, the pinned and newest release, unless noted. Memory grows with the size of the tile, so with tiling all should fit 8 GB cards (**UNVERIFIED** on ours). Repository measurement: `x4plus` takes 12.5 GB as wired for video, on whole pictures ([models.md](../models.md)).

| Model | Licence: code / weights | Download | Made for | Notes |
| --- | --- | --- | --- | --- |
| **4xNomosWebPhoto_RealPLKSR** | MIT / CC-BY-4.0 | [Hugging Face](https://huggingface.co/Phips/4xNomosWebPhoto_RealPLKSR), 30 MB | photos with noise, lens blur, JPEG and WebP recompression | LocalSR's "Best" photo model; RePixel's "Web photo" |
| **4xBHI_dat2_real** | Apache-2.0 / CC-BY-4.0 | [Hugging Face](https://huggingface.co/Phips/4xBHI_dat2_real), 140 MB | "handles realistic noise, some realistic blur, and webp and jpg (re)compression" | RePixel's Photo default since 2026-11, about 3 times slower than x4plus there. LocalSR measured DAT2 at about 10 times RealPLKSR on an M1 Pro. bf16 yes, fp16 no |
| `4xBHI_dat2_multiblur`, `4xBHI_dat2_multiblurjpg` | same | same author, 140 MB | clean; clean plus JPEG | |
| `4xNomos2_hq_` dat2, atd, drct-l, mosr | Apache-2.0 or MIT / CC-BY-4.0 | [author's releases](https://github.com/Phhofm/models/releases), 17 to 243 MB | undamaged input only | |
| **2xPublic_realplksr_dysample_layernorm_real_nn** | MIT / Apache-2.0 | [release](https://github.com/Phhofm/models/releases/tag/2xPublic_realplksr_dysample_layernorm_real_nn), 30 MB | 2x; blur, JPEG, sharpening halos; leaves noise alone on purpose | Trained only on public-domain pictures, but just 4,297 tiles |
| **HEART 4x OTF GAN** (Sept 2026) | Apache-2.0 / Apache-2.0 | [Hugging Face](https://huggingface.co/Phips/HEART), 67 MB | sharpest "real-world" version of a new HAT-like network | Trained only on CC0 pictures. **Spandrel: not yet** ([open PR 334](https://github.com/chaiNNer-org/spandrel/pull/334)); ONNX files exist. Claimed: RTX 3060, 256-pixel tile, 0.81 s, 679 MB in fp16 |
| NERVE 4x OTF GAN (Sept 2026) | same | [Hugging Face](https://huggingface.co/Phips/NERVE), 7 MB | small, fast sibling | same ([PR 333](https://github.com/chaiNNer-org/spandrel/pull/333)) |
| RealESRGAN_x4plus | BSD-3 / not stated separately | [releases](https://github.com/xinntao/Real-ESRGAN/releases), 67 MB | general photos (2021) | Installed. Smooths skin |
| realesr-general-x4v3 and its `wdn` pair | same | same, 4.9 MB each | general, with adjustable denoise by blending the two files | First file installed as `general` |
| RealESRGAN_x4plus_anime_6B | same | [v0.2.2.4](https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.2.4), 18 MB | anime stills | LocalSR's "Quick" anime model |
| 4xHFA2k (ESRGAN) | / CC-BY-4.0 | [release](https://github.com/Phhofm/models/releases/tag/4xHFA2k), 67 MB | anime | LocalSR found it keeps flat colour, white paper and line art; its newer RealPLKSR sibling can soften lines and darken paper |
| 2x-ModernSpanimationV1 | / MIT | [OpenModelDB](https://openmodeldb.info/models/2x-ModernSpanimationV1), 16 MB | modern anime | fast |
| 2x_Text2HD_v.1-RealPLKSR | / CC-BY-SA-4.0 | [author's repository](https://github.com/starinspace/StarinspaceUpscale), 30 MB | scanned books and text | Struggles with very small text; RePixel's Text model |
| HAT `Real_HAT_GAN_SRx4` | Apache-2.0 / not stated separately | [HAT](https://github.com/XPixelGroup/HAT), Google Drive only, about 160 MB | real photos | No stable download address. Code last changed 2024-06 |
| SwinIR real-world GAN | Apache-2.0 / same | [releases](https://github.com/JingyunLiang/SwinIR/releases), 67 or 142 MB | real photos (2021) | Spandrel discourages its tiling for some versions |
| DRCT `Real-DRCT-GAN` | MIT / not stated separately | [DRCT](https://github.com/ming053l/DRCT), Google Drive | real photos | as HAT |
| Official HAT-L, DAT, [ATD](https://github.com/CVL-UESTC/Adaptive-Token-Dictionary), RGT, DRCT-L, [SPAN](https://github.com/hongyuanyu/SPAN) weights | Apache-2.0 or MIT | authors | clean pictures shrunk with bicubic | **Not for real photos**: benchmark weights. Use community weights on the same networks |
| AuraSR v2 | Apache-2.0 / Apache-2.0 | [Hugging Face](https://huggingface.co/fal/AuraSR-v2), 2.5 GB | AI-generated pictures | wrong target |

**Maintenance.** Real-ESRGAN has had no release since 2022. HAT, DRCT and SwinIR are finished research code. The community author behind most of this table is active (last push this week). A weight file does not rot, so what matters is that Spandrel keeps loading it.

**CC-BY needs a credit** for each model in the app and in [licences.md](../licences.md). The author's cards license the weights; **where the training pictures came from was not checked** for the Nomos, BHI and HFA2k sets. HEART, NERVE and 2xPublic are the only ones here that say CC0 or public-domain pictures only, so they are the cleanest on rights. None has an independent quality test yet.

## 4. Diffusion restorers

**No model in this section loads in Spandrel**, in the main or the extra package. Each needs its own code and, for Kandinsky, `diffusers>=0.41` and `transformers>=5.20`: a separate process or image.

### Can be used

| | SeedVR2 | Kandinsky ImageSR 2.0 | VOSR 2.0 |
| --- | --- | --- | --- |
| Links | [code](https://github.com/ByteDance-Seed/SeedVR), [weights](https://huggingface.co/Comfy-Org/SeedVR2) | [code](https://github.com/kandinskylab/kandinsky-image-sr), [weights](https://huggingface.co/kandinskylab/Kandinsky-ImageSR-2.0) | [code](https://github.com/cswry/VOSR), [weights](https://huggingface.co/CSWRY/VOSR) |
| Code / weights licence | Apache-2.0 / Apache-2.0 | MIT / MIT; bundled VAE Apache-2.0 | Apache-2.0 / Apache-2.0; parts have their own terms |
| Released | 2025 | 2026-11-24; "Flash" 2026-12-18 | 2026-08-22 |
| Files | 3B: 6.8 GB fp16, 3.4 GB fp8. 7B: 16.5 GB fp16, 8.3 GB int8. VAE 0.5 GB | 4B: 7.9 GB, Q8 4.2 GB. Flash 2B: 4.1 GB, int8 2.1 GB. VAE 0.2 GB | 1.4B: 5.6 GB, plus 1.4 GB of helpers |
| Memory | small test, tiled and capped at 7 GiB: 3B 5.1 GB for 2560x1920, 7.2 GB for 3840x2880; 7B 12.3 GB for 3840x2880. Untiled 12.5 and 17 GB | claimed, 4096x4096 out: 11.2 GiB; 9.4 compiled; 5.9 with Q8; Flash 8.4 | not published |
| 8 GB card | 3B with tiling | Q8 or Flash int8; streaming from system memory is possible | UNVERIFIED |
| Speed | small test, RTX 5090, 640x480 to 4x: 1.9 s (3B), 2.1 s (7B) | claimed, H100, 1024 to 4096: 8.0 s; Flash 4.6 s. Small test, RTX 4070 Ti 12 GB: 25 s a picture | claimed: 0.095 s for 512x512 on an A100 (v1) |
| Control | none that matters | creativity 0 to 8, default 4; same input gives same output | none that matters |
| Maintained | code quiet since 2026-01; ComfyUI supports it natively | active | last push 2026-09 |
| Known faults | noise in flat areas, tile marks, black output with some quantised files, colour shift, misspelled words | invents texture, letters and faces; removes grain | [neighbouring tiles that differ](https://github.com/cswry/VOSR/issues/13), [worse at large sizes](https://github.com/cswry/VOSR/issues/10), [regular dots](https://github.com/cswry/VOSR/issues/11) |

SeedVR2 was taken out of the video engines in 0.2.0 for being too slow. That reason does not hold for one still.

**Kandinsky: an owner decision comes first.** Its publisher's [Kandinsky 5 page](https://github.com/kandinskylab/kandinsky-5) announces the models on Sberbank's company blog, and Kandinsky is widely reported as a Sber project. Sberbank is reported to be under [US blocking sanctions](https://sanctionssearch.ofac.treas.gov/Details.aspx?id=17018); I did not confirm today's status, nor whether it matters for a free MIT download. The training data is not described, and no paper or quality benchmark is published. This is why SeedVR2 stands first here.

### What independent tests show

All are small, and most used AI-made or modern pictures. None settles the question.

| Test | Finding |
| --- | --- |
| [note.com, five pictures, RTX 5090](https://note.com/hikoza2045/n/n9c8c0cfeb13f?hl=en) | LPIPS (lower is better), clean input: Kandinsky at 0 best (0.200), SeedVR2 7B 0.231, Kandinsky at 4 0.235. JPEG input: Kandinsky at 4 0.216, SeedVR2 0.238. Face picture: SeedVR2 better (0.155 against 0.204). Lines of small Japanese text fully right, of 10, in two runs: SeedVR2 6 and 7, Kandinsky 3 and 8, Real-ESRGAN 3 and 6, SUPIR 1 and 3. Kandinsky added wrinkles and pores and reddened a child's lips |
| [dev.to, two real photos, RTX 5090](https://dev.to/furkangozukara/best-local-ai-image-upscaler-seedvr2-supir-upscayl-tested-4p08). The author sells apps built on SeedVR2 and SUPIR | PSNR on three inputs: Lanczos 27.3 / 30.8 / 27.2; x4plus 24.9 / 26.5 / 28.9; UltraSharpV2 25.5 / 28.3 / 29.3; SeedVR2 3B 23.5 / 25.4 / 26.2; 7B 24.7 / 27.1 / 26.7; SUPIR 24.0 / 28.1 / 26.3. SeedVR2 misspelled words, SUPIR drew different glasses, UltraSharpV2 (DAT2) kept every letter |
| [note.com, one AI portrait, 12 GB card](https://note.com/gat1/n/n72d5f341c111) | Kandinsky sharper but opened the eyes wider; SeedVR2 softer and closer to the face |
| [MindStudio, old photos, no measurements](https://www.mindstudio.ai/blog/kandinsky-image-sr-2-upscaler-test/) | Kandinsky keeps scratches, dust and creases, or makes them clearer; turned a blurred background into invented people and buildings |
| [LocalSR's notes](https://github.com/HerRei/local-upscale/blob/main/docs/models/kandinsky-imagesr.md) | Sharper than its fast models at every level. At 4x, **even creativity 0** drew whole faces from a few blurred pixels: "they look real, but they are not the people in the photo" |

The authors agree in part. Kandinsky: "Fine textures and lettering can be synthesized". VOSR: the result "should not be treated as a faithful recovery". The app should say so next to the choice.

## 5. JPEG, noise, scratches and colour

| Tool | Licence: code / weights | Size | Spandrel | Verdict |
| --- | --- | --- | --- | --- |
| [1xDeJPG_realplksr_otf](https://huggingface.co/Phips/1xDeJPG_realplksr_otf) | MIT / CC-BY-4.0 | 30 MB | yes | bake-off; used by RePixel |
| [FBCNN](https://github.com/jiaxi-jiang/FBCNN) colour | Apache-2.0 / same release | 288 MB | yes | bake-off; estimates the JPEG quality or takes it as a setting |
| [SCUNet](https://github.com/cszn/SCUNet) real, PSNR or GAN | Apache-2.0 / released in [KAIR](https://github.com/cszn/KAIR/releases/tag/v1.0) (MIT) | 72 MB | yes, tiling discouraged | bake-off; the PSNR version invents less |
| 1xDeNoise_realplksr_otf | MIT / CC-BY-4.0 | 30 MB | yes | reserve |
| [NAFNet](https://github.com/megvii-research/NAFNet) denoise, deblur | MIT / same | 464 and 272 MB | yes | no: LocalSR saw unstable results on some scans and a noisy photo |
| DRUNet, SwinIR colour JPEG, Restormer | MIT, Apache-2.0, MIT | 103 to 131 MB | yes, yes, extra package | no gain expected over the above |
| [Bringing Old Photos Back to Life](https://github.com/microsoft/Bringing-Old-Photos-Back-to-Life) (scratches) | MIT / "pretrained model" MIT | 2.7 GB | no | **archived**; made for 256x256. Not in the first version |
| LaMa (fill a painted area) | Apache-2.0 | about 200 MB (UNVERIFIED) | yes, but our torchvision stand-in blocks it | later: the user paints the scratch, the rest of the photo stays untouched |
| FLUX.2-klein-4B, Qwen-Image-Edit, Z-Image-Turbo | Apache-2.0 | 8 to 41 GB | no | general editors: they redraw the whole photo |
| [DDColor](https://github.com/piddnad/DDColor) (colour) | Apache-2.0 / Apache-2.0 | 0.9 GB | extra package only | note only: the colours are guesses |

## 6. Faces

Offer no face model. This matches the choice already made for video.

- **Licences.** [CodeFormer](https://github.com/sczhou/CodeFormer) is non-commercial. [GFPGAN](https://github.com/TencentARC/GFPGAN) is Apache-2.0 "except for the third-party components", which include NVIDIA's StyleGAN2 terms ("non-commercially means for research or evaluation purposes only") and a CC BY-NC-SA part; a [question about the v1.4 weights](https://github.com/TencentARC/GFPGAN/issues/652) is open. OSDFace is "solely for non-commercial academic research"; GPEN is non-commercial. RestoreFormer++ and PMRF have free code but state no licence for the weights. The usual training set, [FFHQ](https://github.com/NVlabs/ffhq-dataset), is itself CC BY-NC-SA as a collection.
- **Identity.** GFPGAN's own page warns of "a slight change on identity". In the [NTIRE 2026 face challenge](https://arxiv.org/abs/2604.10532) one of ten entries failed the identity check, and entries that passed still lost up to 10 of 450 faces.
- **Instead**, compare faces before and after with YuNet and SFace, which are already in `models/manifest.tsv`, and warn when they differ. A tiny blurred face cannot be checked this way, and that is exactly where models invent one.

## 7. Left out because of the licence

| Model | Why |
| --- | --- |
| [SUPIR](https://github.com/Fanghua-Yu/SUPIR) | "strictly for non-commercial purposes". Also slow and large: about 15 s and 30 GB in the dev.to test |
| [HYPIR](https://github.com/XPixelGroup/HYPIR) | same wording in the repository; the Hugging Face card says `apache-2.0`. Contradictory, so treat as non-commercial |
| [InvSR](https://github.com/zsyOAOA/InvSR), StableSR, ResShift, CodeFormer | S-Lab licence: "Redistribution and use for non-commercial purpose". InvSR also needs sd-turbo |
| [S3Diff](https://github.com/ArcticHare105/S3Diff) | own code and weights Apache-2.0, but built on sd-turbo: Stability AI Community License (free under US$1M revenue, "Powered by Stability AI") |
| [OSEDiff](https://github.com/cswry/OSEDiff), [PiSA-SR](https://github.com/csslc/PiSA-SR), SeeSR, FiDeSR | Usable with conditions, but dated. Need Stable Diffusion 2.1 (OpenRAIL++ use limits; the original download is gone, only mirrors) and, for the first two, a 5.6 GB tagger. PiSA-SR says Apache-2.0 but has no licence file |
| SinSR | "academic research use only" |
| [NVIDIA PiD](https://github.com/nv-tlabs/PiD) | code Apache-2.0, weights "may only be used for non-commercial" purposes |
| [4x-UltraSharpV2](https://openmodeldb.info/models/4x-UltraSharpV2), UltraSharp, Remacri, AnimeSharp, AnimeJaNai, IllustrationJaNai | CC-BY-NC-SA-4.0. UltraSharpV2 did well on fidelity above; it is a DAT2, like our second choice |
| GenDR, PixRestore | no licence at all |

[OpenModelDB](https://openmodeldb.info) listed 672 models, of which 280 are non-commercial Creative Commons and 27 have no licence. Its licence field can be out of date, so check the author's own page. A user can still bring a file of their own through the app's existing import, which is limited to `.safetensors`, 1 GB, and what Spandrel loads.

## 8. NVIDIA VSR on a single picture

Probably works: it takes one frame per call, with no documented use of neighbouring frames ([docs](https://docs.nvidia.com/maxine/vfx/latest/Filters/VideoSuperResolution.html)). But it is made for compressed video, the documentation never mentions photos, 360 lines is the recommended minimum, scale stops at 4x, and no size limit or tiling is documented. It is proprietary, and its licence does not let us publish results. Design: include it in the private blind test since it is installed, but do not make it the photo default.

## 9. Spandrel, and what our runner lacks

[Spandrel](https://github.com/chaiNNer-org/spandrel) is MIT. The pinned 0.4.2 (2026-02) **is the latest release**; the only architecture added since is DIS, unreleased. Upgrading gains nothing today.

- **Loads (main package):** ESRGAN, Compact, SPAN, HAT, DRCT, SwinIR, Swin2SR, DAT, ATD, RGT, PLKSR and RealPLKSR, OmniSR, MoSR, RCAN, FDAT, AuraSR, FBCNN, SCUNet, NAFNet, DRUNet, GFPGAN, RestoreFormer, LaMa and others.
- **Extra package only (restrictive or once restrictive licences):** CodeFormer, DDColor, Restormer, SRFormer, MAT and others.
- **Not at all:** HEART, NERVE, and every diffusion model in section 4.
- **Precision:** HAT, DRCT, DAT, ATD and SwinIR support bf16 but not fp16. Turing cards have no fast bf16, so they need fp32.

Needed for photos, whichever model wins:

1. **Tiling** with overlap and blending, a tile size chosen from free memory, and a retry with smaller tiles. Test for seams in flat sky.
2. **A 1x step** before the upscale, and output at any scale (run at 4x, then shrink).
3. **Photo files:** EXIF rotation, colour profile, transparency, 16-bit scans, greyscale kept grey, and a limit on decoded size. The models work in 8-bit-like sRGB, so a wide-gamut profile must be converted.
4. **Weights as `.safetensors`** where the author offers them. The Real-ESRGAN files are `.pth`; the manifest's checksums already cover those.
5. **Diffusion apart from the main runner**, loaded on request, never on by default.

## 10. Bake-off

### Candidates

| Set | Engines |
| --- | --- |
| Controls | Lanczos, `x4plus`, `general` |
| Photo | NomosWebPhoto RealPLKSR, BHI DAT2 real, 2xPublic, HEART OTF GAN (through ONNX) |
| Clean photo | Nomos2_hq_dat2 or BHI DAT2 multiblur |
| First step | none, DeJPG RealPLKSR, FBCNN, SCUNet PSNR |
| Redraw | SeedVR2 3B and 7B; Kandinsky at 0, 2 and 4, and Flash, if the owner allows it; VOSR 2.0 only if both disappoint |
| Drawing | anime_6B, HFA2k, `anime` |
| Text | Lanczos, Text2HD, the photo default |

### Pictures

About eight for each kind in section 2, all the owner's own or public domain, kept outside the repository. Include small faces in a group, a readable sign, plain sky, hair, grass, a halftone print and a black-and-white scan.

### Four tests

1. **Shrink and restore.** Take sharp modern photos, damage them (shrink, blur, noise, JPEG at quality 30, 60 and 90, and JPEG twice), restore, and compare with the original. `scripts/quality.py` does this for video.
2. **Real pairs.** Scan one print at 150 and 600 dpi; shoot one scene with an old phone and a good camera. Slower to prepare, and the most honest full-reference test. Align the pair first.
3. **Real old photos, no original.** Shrink the result and compare it with the input; compare faces with SFace; read text with the reader already in the manifest; look for seams.
4. **Blind ranking** by the owner at 100 percent zoom, with the existing blind comparison. **This decides.** The numbers only reject.

Also record seconds and peak memory for 1, 4 and 12 megapixels on both card types, with a run held to 8 GB.

### What each measure cannot tell

| Measure | Useful for | Blind to |
| --- | --- | --- |
| PSNR, SSIM | colour shift, shifted or changed structure | looks: they reward blur. Lanczos won PSNR on two of three inputs in the dev.to test |
| LPIPS, DISTS | closeness to the original as people see it | meaning: a wrong letter scores about the same as a right one (note.com test). Needs an original |
| Shrunk result against input | colour drift, large inventions | anything smaller than an input pixel, which is where invention happens |
| ARNIQA, MUSIQ, CLIP-IQA, NIQE | finding clear failures | truth: they reward invented sharp detail |
| SFace similarity | a changed face | faces too small to recognise; similarity to the blurred input is not proof |
| Text reading | swapped letters | text unreadable before; other alphabets |
| Blind ranking | what the owner likes | invention: people tend to prefer it. Show the input beside it and ask separately "is it still the same?" |

The evidence for caution: in a study of 2,496 pictures ([arXiv 2503.13074](https://arxiv.org/abs/2503.13074)) agreement with people on real photos was **below zero** for PSNR and SSIM, about zero for LPIPS and DISTS, and at best about 0.45 for the no-reference measures. A paper on [hallucination in upscaling](https://arxiv.org/abs/2507.14367) finds that existing measures do not capture it well. Do not add the scores into one number.

Tools: torchmetrics (Apache-2.0), which the grader uses already, has PSNR, SSIM and LPIPS; [DISTS](https://github.com/dingkeyan93/DISTS) is MIT. **Do not ship IQA-PyTorch (`pyiqa`)**: PolyForm Noncommercial plus an S-Lab licence.

### Rule to choose

Reject a model that changes a readable word or a recognisable face, shows seams, or shifts colour. Of the rest, take the owner's blind favourite. If two tie, take the faster. The default must also beat Lanczos and `x4plus`; if none does, keep `x4plus`.

## 11. Other open-source apps

| App | State | Default | Notes |
| --- | --- | --- | --- |
| [Upscayl](https://github.com/upscayl/upscayl) (AGPL-3.0) | last release v2.15.0, 2024-12-25 | `upscayl-standard-4x`, scale 4 (confirmed in its code) | Real-ESRGAN family; scored nearly the same as x4plus in the dev.to test. Bundles UltraSharp and Remacri. No diffusion, JPEG, noise or face step |
| [chaiNNer](https://github.com/chaiNNer-org/chaiNNer) (GPL-3.0) | v0.26.1, 2026-10-27 | none: bring a model | Uses Spandrel, points to OpenModelDB |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) (GPL-3.0) | v0.50.0, 2026-12-23 | none: templates | Native SeedVR2 (its 7B int8 image template is the most used upscaler), Kandinsky ImageSR since 2026-12, SUPIR; Real-ESRGAN x4plus in the simple template |
| [RePixel](https://github.com/juansebsol/re-pixel) (MIT or Apache-2.0) | new in 2026 | General: `realesr-general-x4v3`; Photo: `4xBHI_dat2_real` | Replaced x4plus for photos in 2026-11. GFPGAN only after the user accepts its terms |
| [LocalSR](https://github.com/HerRei/local-upscale) (AGPL-3.0) | new in 2026, active | Quick: SPAN; Best: NomosWebPhoto RealPLKSR | Kandinsky, VOSR and SeedVR2 under "Labs" |

The two newest apps reached the same two photo models as section 1. That is a hint, not proof: both chose under the same licence limits.

## 12. What is not known

1. **Quality on real old photos.** No fair independent test exists; the largest found had five pictures.
2. **Memory and speed on an A6000, a 3080 Ti and an 8 GB card.** Nothing measured for photos.
3. **Rights in the training pictures** behind the CC-BY models, and behind Kandinsky and SeedVR2.
4. **Whether Kandinsky is acceptable to the owner**, given its publisher.
5. **HEART and NERVE.** Three months old, tested only by their author. If they hold up they are the best choice on rights, and Spandrel support may come.
6. **SeedVR2 on heavy damage.** Its paper admits weak results there, and oversharpening on lightly damaged input.
