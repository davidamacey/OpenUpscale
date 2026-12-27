#!/usr/bin/env bash
# Optional clean-up around the model, off unless --clean asks: deblock, denoise and dehalo before it, grain after it.
# Sourced by openupscale.sh. One strength each, starting values measured on a few clips (docs/usage.md), not yet
# judged by eye. Only filters that every build of ffmpeg has, also the one inside the runner's PyAV, which lacks the
# GPL ones such as hqdn3d. https://ffmpeg.org/ffmpeg-filters.html

clean=""
# The order in which they run: block edges first, while they are still where the encoder put them, and halos last,
# since taking those away spreads whatever else is wrong.
CLEAN_NAMES=(deblock denoise dehalo grain)
grain_encoder="" # set while one runs

clean_filter() { # clean_filter <name>
    case $1 in
        deblock) echo "deblock=filter=weak" ;;
        # Each picture on its own: with its neighbours (prev, next) it is hardly better and four times slower.
        denoise) echo "fftdnoiz=sigma=4" ;;
        # The opposite of the sharpening that draws halos. It softens a picture that has none.
        dehalo) echo "unsharp=5:5:-0.6" ;;
        # New in every picture, and in the brightness only.
        grain) echo "noise=c0s=6:c0f=t" ;;
    esac
}

has_clean() { # has_clean <name>
    [[ ,$clean, == *",$1,"* ]]
}

# Puts what --clean asked for in the order in which it runs.
check_clean() { # check_clean <list>
    local asked=$1 name found=() IFS=,
    [[ $asked =~ ^(deblock|denoise|dehalo|grain)(,(deblock|denoise|dehalo|grain))*$ ]] \
        || die "--clean must be one or more of deblock, denoise, dehalo and grain, with commas between them"
    for name in "${CLEAN_NAMES[@]}"; do
        [[ ,$asked, != *",$name,"* ]] || found+=("$name")
    done
    clean="${found[*]}"
}

# What the runner does to each picture before the model: motion first, since the others would mix two fields.
picture_filters() { # picture_filters <mode> <parity>
    local steps=() name IFS=,
    steps=("$(motion_filter "$1" "$2")")
    [[ -n ${steps[0]} ]] || steps=()
    for name in deblock denoise dehalo; do
        ! has_clean "$name" || steps+=("$(clean_filter "$name")")
    done
    echo "${steps[*]}"
}

# make_picture <source> <finished video> <width> <mode> <parity>: run_engine, with grain on its way to the encoder.
# The runner then writes lossless pictures into a pipe, so nothing large is stored and the picture is still encoded once.
make_picture() {
    if ! has_clean grain; then
        run_engine "$@"
        return
    fi
    local pipe="${work:?}/plain.mkv" encoder args=()
    # On a line of its own, so that a failure stops the run: without arguments ffmpeg would choose a codec itself.
    encoder=$(encoder_args)
    read -r -a args <<< "$encoder"
    mkfifo "$pipe"
    # ffmpeg 6 brings 10-bit pictures to 8 for this filter; the grain hides the steps.
    ffmpeg -nostdin -v error -y -copyts -i "$pipe" -map 0:v:0 -vf "$(clean_filter grain)" \
        -fps_mode passthrough -enc_time_base 1:1000 "${args[@]}" "$2" &
    grain_encoder=$!
    run_engine "$1" "$pipe" "${@:3}"
    wait "$grain_encoder"
    grain_encoder=""
}

# A runner that failed leaves the encoder waiting at the pipe, where ffmpeg does not listen to a plain kill.
stop_grain() {
    [[ -z $grain_encoder ]] || kill -KILL "$grain_encoder" 2> /dev/null || true
}
