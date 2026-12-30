#!/usr/bin/env bash
# Convert the WebM recorded by make_gif.py into an optimised GIF.
# Usage: tests/web/make_gif.sh <video.webm> <out.gif>
set -euo pipefail
ffmpeg -hide_banner -loglevel error -y -i "$1" \
  -vf "fps=10,scale=880:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128:stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=5" \
  -loop 0 "$2"
ls -la "$2"
