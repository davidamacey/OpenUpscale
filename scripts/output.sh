#!/usr/bin/env bash
# How the finished file is written: codec, depth, quality, container, sound and subtitles. Sourced by
# openupscale.sh. Nothing else chooses an encoder or its arguments, and the web app asks here what works.

codec=hevc
bits=8
quality=balanced
container=mkv
audio=copy

# The words as each encoder's own number. Starting values, still to be judged by eye; 20 was always the default.
# The numbers of two encoders do not compare. https://ffmpeg.org/ffmpeg-codecs.html
quality_number() {
    case $quality:$codec in
        [0-9]*) echo "$quality" ;;
        smaller:hevc) echo 26 ;;
        balanced:hevc) echo 20 ;;
        best:hevc) echo 16 ;;
        smaller:h264) echo 24 ;;
        balanced:h264) echo 19 ;;
        best:h264) echo 15 ;;
        smaller:av1) echo 36 ;;
        balanced:av1) echo 28 ;;
        best:av1) echo 20 ;;
    esac
}

check_output_options() {
    [[ $codec =~ ^(hevc|h264|av1)$ ]] || die "--codec must be hevc, h264 or av1"
    [[ $bits =~ ^(8|10)$ ]] || die "--bits must be 8 or 10"
    [[ $codec != h264 || $bits == 8 ]] || die "h264 has no 10-bit that common players can show: use hevc"
    [[ $container =~ ^(mkv|mp4)$ ]] || die "--container must be mkv or mp4"
    [[ $audio =~ ^(copy|aac)$ ]] || die "--audio must be copy or aac"
    [[ $quality =~ ^([0-9]+|smaller|balanced|best)$ ]] \
        || die "--quality must be smaller, balanced, best or a number"
}

# The encoder for the chosen codec. OPENUPSCALE_ENCODER=x265 keeps the graphics card out of it.
encoder_name() {
    case $codec in
        # Only recent cards encode AV1, so the CPU does.
        av1) echo libsvtav1 ;;
        *)
            if [[ ${OPENUPSCALE_ENCODER:-} != x265 ]] \
                && grep -q "${codec}_nvenc" <<< "$(ffmpeg -hide_banner -encoders 2> /dev/null)"; then
                echo "${codec}_nvenc"
            elif [[ $codec == hevc ]]; then
                echo libx265
            else
                echo libx264
            fi
            ;;
    esac
}

encoder_args() {
    local name number format=yuv420p
    name=$(encoder_name)
    number=$(quality_number)
    if ((bits == 10)); then
        [[ $name == *_nvenc ]] && format=p010le || format=yuv420p10le
    fi
    case $name in
        *_nvenc) echo "-c:v $name -preset p6 -rc vbr -cq $number -b:v 0 -pix_fmt $format" ;;
        libsvtav1) echo "-c:v libsvtav1 -preset 6 -crf $number -pix_fmt $format" ;;
        *) echo "-c:v $name -preset medium -crf $number -pix_fmt $format" ;;
    esac
}

# Arguments of the container itself. hvc1 is the tag that Apple's players ask for.
container_args() {
    [[ $container == mp4 ]] || return 0
    printf '%s' "-movflags +faststart"
    [[ $codec != hevc ]] || printf '%s' " -tag:v hvc1"
}

codec_names() { # codec_names <file> <a|s>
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

# Tries each encoder on a few frames: ffmpeg also lists those that the card or driver lacks.
# One line each: <codec> <bits> <encoder> <yes|no>.
cmd_encoders() {
    local pair codec bits args works
    for pair in "hevc 8" "hevc 10" "h264 8" "av1 8" "av1 10"; do
        read -r codec bits <<< "$pair"
        read -r -a args <<< "$(encoder_args)"
        works=no
        ! ffmpeg -nostdin -v error -f lavfi -i color=size=256x256:duration=0.1 "${args[@]}" -f null - \
            > /dev/null 2>&1 || works=yes
        echo "$codec $bits $(encoder_name) $works"
    done
}
