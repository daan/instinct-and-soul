#!/bin/zsh
# play.sh — run a spine session and record it with the laptop camera and
# microphone. The recording starts before the spine and stops when it exits.
#
#   tools/play.sh creatures/pebble/playful_first --llm opus --resume
#   tools/play.sh --test          (4 seconds of camera only, no spine)
#
# The video lands in <creature>/logs/video/<start time>.mp4, next to the
# session folder of the same start time. logs/ is gitignored: recordings
# never go into the repository. A .txt beside each video holds the exact
# start and stop times, for lining the video up with journal.log; the
# pebble's hello at the first pick-up is audible as a second sync point.

CAM="MacBook Pro Camera"
MIC="MacBook Pro Microphone"
ROOT="${0:A:h:h}"

# The recorder as one command, so that $! below is ffmpeg itself and not a
# subshell around it (killing a subshell leaves ffmpeg recording forever).
REC_IN=(ffmpeg -hide_banner -loglevel error -nostdin -y
        -f avfoundation -framerate 30 -video_size 1280x720 -pixel_format nv12
        -i "${CAM}:${MIC}")
REC_OUT=(-c:v h264_videotoolbox -b:v 2500k -c:a aac -b:a 96k
         -movflags +frag_keyframe+empty_moov)

if [[ "$1" == "--test" ]]; then
    out="${TMPDIR:-/tmp}/play_test.mp4"
    "${REC_IN[@]}" -t 4 "${REC_OUT[@]}" "$out" \
        && ls -lh "$out" | awk '{print "test ok: " $5 "  " $9}'
    exit
fi

if [[ -z "$1" || ! -d "$1" ]]; then
    echo "usage: tools/play.sh <creature folder> [spine options]"; exit 1
fi

vdir="${1%/}/logs/video"
mkdir -p "$vdir"
stamp=$(date +%Y%m%d_%H%M%S)
out="$vdir/$stamp.mp4"

"${REC_IN[@]}" "${REC_OUT[@]}" "$out" > "$vdir/$stamp.log" 2>&1 &
rec=$!
sleep 1
if ! kill -0 $rec 2>/dev/null; then
    echo "camera did not start (see $vdir/$stamp.log); running without a recording"
    rec=""
else
    date "+started %Y-%m-%d %H:%M:%S %z" > "$vdir/$stamp.txt"
    echo "recording to $out"
fi

stop_recording() {
    [[ -z "$rec" ]] && return
    # TERM, not INT: a background job of a script ignores INT. ffmpeg closes
    # the file on TERM; if it has not gone after 5 s it is killed, and the
    # fragmented mp4 written so far still plays.
    kill -TERM $rec 2>/dev/null
    for _ in {1..50}; do kill -0 $rec 2>/dev/null || break; sleep 0.1; done
    kill -KILL $rec 2>/dev/null
    date "+stopped %Y-%m-%d %H:%M:%S %z" >> "$vdir/$stamp.txt"
    ls -lh "$out" | awk '{print "recorded " $5 "  " $9}'
    rec=""
}
# Ctrl-C ends the spine, not this script: the recorder must still be stopped.
trap ':' INT
trap stop_recording EXIT TERM HUP

"$ROOT/.venv/bin/spine" "$@"
stop_recording
