#!/usr/bin/env bash
# Optional clean-up around the model, off unless --clean asks: deblock, denoise and dehalo before it, as filters here,
# and grain after it, which the runner adds to the finished picture (GRAIN in runner/colour.py).
# Sourced by openupscale.sh. One strength each, starting values measured on a few clips (docs/usage.md), not yet
# judged by eye. Only filters that every build of ffmpeg has, also the one inside the runner's PyAV, which lacks the
# GPL ones such as hqdn3d. https://ffmpeg.org/ffmpeg-filters.html

clean=""
# The order in which they run: block edges first, while they are still where the encoder put them, and halos last,
# since taking those away spreads whatever else is wrong.
CLEAN_NAMES=(deblock denoise dehalo grain)

clean_filter() { # clean_filter <name>
    case $1 in
        deblock) echo "deblock=filter=weak" ;;
        # Each picture on its own: with its neighbours (prev, next) it is hardly better and four times slower.
        denoise) echo "fftdnoiz=sigma=4" ;;
        # The opposite of the sharpening that draws halos. It softens a picture that has none.
        dehalo) echo "unsharp=5:5:-0.6" ;;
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
