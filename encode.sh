#!/usr/bin/env bash
# usage: bash encode.sh <frames dir> <out.mp4>   (needs audio.wav)
set -euo pipefail
ffmpeg -y -loglevel error -framerate 24 -i "$1/f%04d.png" -i audio.wav -filter_complex \
"[0:v]format=gbrp,split[a][b];[b]curves=all='0/0 0.78/0 1/1',gblur=sigma=16[g];[a][g]blend=all_mode=screen:all_opacity=0.6,eq=saturation=1.06,vignette=PI/5.5,fade=t=in:d=0.6,fade=t=out:st=29.2:d=0.8,noise=alls=3:allf=t,format=yuv420p[v]" \
-map "[v]" -map 1:a -c:v libx264 -preset slow -crf 17 -af loudnorm=I=-14:TP=-1.5 -ar 48000 -c:a aac -b:a 192k -shortest -movflags +faststart "$2"
