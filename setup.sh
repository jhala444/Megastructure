#!/usr/bin/env bash
# Downloads and verifies Blender and installs what a headless GitHub runner needs.
set -euo pipefail
f="$BLENDER.tar.xz"
[ -f "$f" ] || curl -fL --retry 5 --retry-delay 20 --retry-all-errors -o "$f" "https://download.blender.org/release/Blender5.3/$f"
echo "$BLENDER_SHA256  $f" | sha256sum -c
tar -xf "$f"
sudo apt-get update -q
sudo apt-get install -y -q libxi6 libxxf86vm1 libxfixes3 libxrender1 libgl1 libegl1 libxkbcommon0 libsm6 ffmpeg python3-numpy
