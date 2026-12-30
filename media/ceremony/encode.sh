#!/bin/bash
# 그림 묶음을 영상과 정지 그림으로 만든다. encode.sh <작업 폴더> [frontend/public/ceremony]
set -euo pipefail
work=$1
out=${2:-"$(dirname "$0")/../../frontend/public/ceremony"}
mkdir -p "$out"
film() { # 폴더, 이름, 화질(작을수록 좋음), 정지 그림으로 쓸 장면
  [ -d "$work/$1" ] || return 0
  ffmpeg -y -loglevel error -framerate 24 -i "$work/$1/%04d.png" -an -c:v libx264 -preset slow -crf "$3" -profile:v high -level 4.0 -g 48 \
    -vf "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p" -colorspace bt709 -color_primaries bt709 -color_trc bt709 -movflags +faststart "$out/$2.mp4"
  ffmpeg -y -loglevel error -i "$work/$1/$(printf %04d "$4").png" -vf "scale='min(1280,iw)':-2" -q:v 4 "$out/$2.jpg"
}
film open movie-open 21 150
film stage movie-stage 21 0
film trophy movie-trophy 21 0
film end movie-end 21 112
film friends-open friends-open 22 84
film friends-stage friends-stage 22 10
film friends-end friends-end 22 24
du -ch "$out"/* | tail -1
