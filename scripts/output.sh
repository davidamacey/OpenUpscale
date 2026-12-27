#!/usr/bin/env bash
# How the finished file is written: codec, depth, quality, container, sound and subtitles. Sourced by
# openupscale.sh. Nothing else chooses an encoder or its arguments, and the web app asks here what works.

codec=hevc
bits=8
quality=balanced
container=mkv
audio=copy

check_output_options() {
    [[ $codec =~ ^(hevc|h264|av1|av1-cpu)$ ]] || die "--codec must be hevc, h264, av1 or av1-cpu"
    [[ $bits =~ ^(8|10)$ ]] || die "--bits must be 8 or 10"
    [[ $codec != h264 || $bits == 8 ]] || die "h264 has no 10-bit that common players can show: use hevc"
    [[ $container =~ ^(mkv|mp4)$ ]] || die "--container must be mkv or mp4"
    [[ $audio =~ ^(copy|aac)$ ]] || die "--audio must be copy or aac"
    [[ $quality =~ ^([0-9]+|smaller|balanced|best)$ ]] \
        || die "--quality must be smaller, balanced, best or a number"
}

# The first encoder that the runner tries for the chosen codec (runner/encode.py, which also has its arguments).
# OPENUPSCALE_ENCODER=x265 keeps the graphics card out of it.
encoder_name() {
    local listed name=${codec}_nvenc
    listed=$(ffmpeg -hide_banner -encoders 2> /dev/null)
    if [[ $codec != av1-cpu && ${OPENUPSCALE_ENCODER:-} != x265 && $listed == *hevc_nvenc* ]]; then
        echo "$name"
        return
    fi
    case $codec in
        hevc) echo libx265 ;;
        h264) echo libx264 ;;
        *) echo libsvtav1 ;;
    esac
}

# Arguments of the container itself. hvc1 is the tag that Apple's players ask for.
container_args() { # container_args <finished video>
    [[ $container == mp4 ]] || return 0
    printf '%s' "-movflags +faststart"
    [[ $(codec_names "$1" v:0) != hevc ]] || printf '%s' " -tag:v hvc1"
}

codec_names() { # codec_names <file> <a|s|v:0>
    ffprobe -v error -select_streams "$2" -show_entries stream=codec_name -of default=nw=1:nk=1 "$1"
}

# Refuse what would come out wrong, before the model runs.
check_source() { # check_source <file>
    local transfer
    transfer=$(probe "$1" color_transfer)
    [[ $transfer != smpte2084 && $transfer != arib-std-b67 ]] \
        || die "HDR video is not supported yet: its colours would come out wrong ($1)"
    if [[ $container == mp4 ]] && codec_names "$1" s | grep -qE '^(dvd|dvb|hdmv_pgs)_subtitle$|^xsub$'; then
        die "mp4 cannot hold the picture subtitles of this video: use mkv ($1)"
    fi
}

# Sets stream_args: copy audio and subtitles, converting only what the container cannot hold.
# With "between": for the lossless file between two steps, which is always mkv.
set_stream_args() { # set_stream_args <file> [between]
    local sound words into=$container
    [[ -z ${2:-} ]] || into=mkv
    sound=$(codec_names "$1" a)
    words=$(codec_names "$1" s)
    stream_args=(-c:a copy -c:s copy)
    if [[ $into == mp4 ]]; then
        stream_args[3]=mov_text
        ! grep -qvxE 'aac|ac3|eac3|mp2|mp3|alac|opus|dts|' <<< "$sound" || stream_args[1]=aac
    else
        ! grep -qxE 'pcm_dvd|pcm_bluray|pcm_s8|adpcm_ima_qt' <<< "$sound" || stream_args[1]=flac
        ! grep -qx mov_text <<< "$words" || stream_args[3]=srt
    fi
    [[ $audio != aac || -n ${2:-} ]] || stream_args[1]=aac
    # Used by openupscale.sh.
    : "${stream_args[@]}"
}

# The card may lack the encoder that was asked for: the runner then writes HEVC, which every card has.
note_codec() { # note_codec <finished video>
    [[ $codec == av1 && $(codec_names "$1" v:0) == hevc ]] || return 0
    echo "note: this card has no AV1 encoder (RTX 40 and newer have one): the file is HEVC"
}

# Tries each encoder on a few frames: ffmpeg also lists those that the card or driver lacks.
# One line each: <codec> <bits> <encoder> <yes|no>.
cmd_encoders() {
    local pair codec bits name format works
    for pair in "hevc 8" "hevc 10" "h264 8" "av1 8" "av1 10" "av1-cpu 8" "av1-cpu 10"; do
        read -r codec bits <<< "$pair"
        name=$(encoder_name)
        ((bits == 8)) && format=yuv420p || format=yuv420p10le
        [[ $name != *_nvenc || $bits == 8 ]] || format=p010le
        works=no
        ! ffmpeg -nostdin -v error -f lavfi -i color=size=256x256:duration=0.1 -c:v "$name" -pix_fmt "$format" -f null - \
            > /dev/null 2>&1 || works=yes
        echo "$codec $bits $name $works"
    done
}
