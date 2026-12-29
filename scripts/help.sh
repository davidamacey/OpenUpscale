#!/usr/bin/env bash
# Help texts of openupscale.sh, one per command. Sourced by openupscale.sh.

usage() {
    cat << 'EOF'
OpenUpscale: make old SD video sharper and bigger.

  ./openupscale.sh setup [options]           install what is needed (same as ./setup-openupscale.sh)
  ./openupscale.sh doctor                    check this machine and say how to fix what is wrong
  ./openupscale.sh encoders                  try the video encoders of this machine
  ./openupscale.sh info    <file>            show size, shape and interlacing
  ./openupscale.sh preview <file> [options]  30 s sample plus a side-by-side picture
  ./openupscale.sh upscale <file|folder> [options]
  ./openupscale.sh compare <file> [options]  blind test of several engines on one excerpt
  ./openupscale.sh photo <file|folder>... [options]  upscale photos (options: ./openupscale.sh help photo)
  ./openupscale.sh add-model <file> [options]  use a model of your own
  ./openupscale.sh start|stop|status|logs    the web app
  ./openupscale.sh help <command>            options and examples of one command

Options
  -o DIR             output folder (default: ./output)
  --height N         480, 720, 1080 (default) or 2160
  --gpu N            GPU number (default 0, or OPENUPSCALE_GPU)
  --model NAME       lanczos (plain resize, no model: the control)
                     anime (default), general, span, x2plus, x4plus (very slow),
                     anime6b and webphoto (made for photos, untested on video, slow),
                     vsr, vsr-ultra (docs/testing.md),
                     own-... (one that you added with add-model)
  --models A,B       engines for compare (default: all three)
  --seconds N        length of each compare excerpt (default 10)
  --motion M         auto (default), progressive, ivtc, match or bob
  --parity P         auto (default), tff or bff
  --quality Q        smaller, balanced (default), best, or the encoder's own number (lower is better)
  --codec C          hevc (default), h264 (plays anywhere, larger files), av1 (needs an RTX 40 or newer card;
                     others write HEVC) or av1-cpu (AV1 on the processor: a tenth smaller, slow)
  --bits N           8 (default) or 10: much less banding at the same size, for players from about 2017 on
  --container C      mkv (default, keeps every subtitle) or mp4 (phones, browsers, Apple)
  --audio A          copy (default) or aac
  --aspect A         source (default), 4:3 or 16:9: the shape of the whole picture, where the file has it wrong
  --clean A,B        off by default: deblock, denoise and dehalo before the model, grain after it (docs/usage.md)
  --start SEC        where a preview or compare begins (default 300, or a third into a short video)
  --force            also upscale a video that has the asked height or width already
  --dry-run          print what would happen, change nothing

Photo options
  -o DIR             output folder (default: ./output; never inside a media folder)
  --scale N          2 (default) or 4
  --engine NAME      x4plus (default); the others: ./openupscale.sh help photo
  --clean WHAT       jpeg (blocks of strong compression) or noise, removed before the model; off by default
  --format F         same (default), jpeg, png or tiff. With same, HEIC, WebP and AVIF become JPEG or PNG
  --quality N        of a JPEG, 1 to 100 (default 95)
  --no-location      leave out where the photo was taken
  --gpu N            GPU number (default 0, or OPENUPSCALE_GPU)
  --dry-run          print what would happen, change nothing

Audio and subtitles are copied (converted only if the container cannot hold them). Source files are never modified, and
finished outputs are skipped, so a stopped folder run can simply be started again.
EOF
}

# The options that preview, upscale and compare share.
render_help() {
    cat << 'EOF'
  -o DIR       output folder (default: ./output; never inside a media folder)
  --height N   480, 720, 1080 (default) or 2160
  --gpu N      GPU number (default 0, or OPENUPSCALE_GPU)
  --motion M   auto (default), progressive, ivtc, match or bob
  --parity P   auto (default), tff or bff
  --quality Q  smaller, balanced (default), best, or the encoder's own number
  --codec C    hevc (default), h264, av1 or av1-cpu; --bits 8 (default) or 10
  --container C  mkv (default) or mp4; --audio copy (default) or aac
  --aspect A   source (default), 4:3 or 16:9, for a file with the wrong shape
  --clean A,B  any of deblock, denoise, dehalo (before the model) and grain (after it); off by default
  --force      also when the video has the asked height or width already
  --dry-run    print what would happen, change nothing
EOF
}

# command_help <command>
command_help() {
    case $1 in
        setup) "$ROOT/setup-openupscale.sh" --help ;;
        doctor)
            cat << 'EOF'
./openupscale.sh doctor [--gpu N] [-o DIR]

Checks ffmpeg and NVENC, Docker and its NVIDIA runtime, GPUs and free memory, images, model weights, disk space
and the web app. Every problem comes with a fix. Changes nothing, prints no secrets. Exits 1 if anything fails.
EOF
            ;;
        encoders)
            cat << 'EOF'
./openupscale.sh encoders

Tries every codec and bit depth on a few frames, and prints: codec, bits, encoder, yes or no.
EOF
            ;;
        info)
            cat << 'EOF'
./openupscale.sh info <file>

Shows codecs, size, shape, frame rate, duration and how the frames were stored (progressive or interlaced).
EOF
            ;;
        preview)
            printf '%s\n\n' "./openupscale.sh preview <file> [options]" \
                "Upscales 30 seconds and writes a side-by-side picture: plain resize left, the model right." \
                | head -c -1
            render_help
            printf '%s\n' "  --model NAME engine (see ./openupscale.sh help)" \
                "  --start SEC  where the sample begins (default 300)" "" \
                "Example: ./openupscale.sh preview episode.avi --start 60"
            ;;
        upscale)
            printf '%s\n\n' "./openupscale.sh upscale <file|folder> [options]" \
                "Upscales one file, or every video below a folder. Finished files are skipped on a rerun." \
                | head -c -1
            render_help
            printf '%s\n' "  --model NAME engine (see ./openupscale.sh help)" "" \
                'Example: ./openupscale.sh upscale "My Show/" -o /path/out'
            ;;
        compare)
            printf '%s\n\n' "./openupscale.sh compare <file> [options]" \
                "Runs several engines on one excerpt, names them A, B, C at random; key.csv says which is which." \
                | head -c -1
            render_help
            printf '%s\n' "  --models A,B engines, 2 to 6 (default: lanczos,anime,x4plus)" \
                "  --seconds N  length of each excerpt (default 10)" "  --start SEC  where it begins (default 300)" \
                "" "Example: ./openupscale.sh compare episode.avi --models lanczos,span,x2plus"
            ;;
        photo)
            cat << 'EOF'
./openupscale.sh photo [options] <file or folder>...

Upscales photos: JPEG, PNG, TIFF, WebP, AVIF and HEIC. Results are named like holiday.2x.x4plus.jpg, below the output
folder. They keep the colours, the date and the other metadata. The model stays loaded, so give many at once. Finished
photos are skipped on a rerun, and one that fails does not stop the others.

  -o DIR         output folder (default: ./output; never inside a media folder)
  --scale N      2 (default) or 4
  --engine NAME  x4plus (default), webphoto (from the web or a phone), bhi-dat2 (most careful, very slow),
                 anime6b (drawings), text2hd (printed text), general, x2plus, span, anime, lanczos (plain resize),
                 own-... (one that you added with add-model)
  --clean WHAT   jpeg (blocks of strong compression) or noise, removed before the model; off by default
  --format F     same (default), jpeg, png or tiff. With same, HEIC, WebP and AVIF become JPEG, or PNG with transparency
  --quality N    of a JPEG, 1 to 100 (default 95)
  --no-location  leave out where the photo was taken
  --gpu N        GPU number (default 0, or OPENUPSCALE_GPU)
  --dry-run      print what would happen, change nothing

Example: ./openupscale.sh photo ~/Pictures/2004 --clean jpeg -o /path/out
EOF
            ;;
        add-model)
            cat << 'EOF'
./openupscale.sh add-model <file.safetensors> --name NAME --licence TEXT --source URL [--media M] [--gpu N]

Adds an upscaling model that Spandrel can read, for example one from openmodeldb.info. It is tried on a test picture
first and kept only if that works. --media says what for: video (default), photo or both. Then use it as --model own-name, in compare, and in the web app, where it appears
by itself. Only .safetensors, up to 1 GB: other formats can run code when opened. To remove one, delete its two files
from own/ in the model store.

Example: ./openupscale.sh add-model 2x_Mine.safetensors --name "Mine 2x" --licence CC-BY-4.0 \
           --source https://openmodeldb.info/models/2x-Mine
EOF
            ;;
        start | stop | status | logs)
            cat << 'EOF'
./openupscale.sh start|stop|status|logs [service]

The web app, after ./setup-openupscale.sh --web. start runs it in the background, stop keeps its data,
status lists the services, logs shows the last 200 lines. Services: postgres, redis, api, worker, downloader,
frontend, and worker-2 and worker-3 for more cards. Then open http://127.0.0.1:5480 (APP_PORT in .env).
EOF
            ;;
        *) die "no help for $1 (try ./openupscale.sh help)" ;;
    esac
}
