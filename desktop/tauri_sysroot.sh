#!/usr/bin/env bash
# Build a local sysroot with Tauri's Linux build dependencies without root:
# download the .deb closure, skip installed packages, extract into $SYSROOT.
set -euo pipefail
SYSROOT=${SYSROOT:-/tmp/sysroot}
mkdir -p "$SYSROOT/debs" "$SYSROOT/root"
cd "$SYSROOT/debs"
ROOTS="libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev patchelf libssl-dev libsoup-3.0-dev javascriptcoregtk-4.1-dev libxdo-dev libgbm-dev libasound2-dev libudev-dev"
mapfile -t ALL < <(apt-cache depends --recurse --no-recommends --no-suggests --no-conflicts --no-breaks --no-replaces --no-enhances $ROOTS 2>/dev/null | grep -E "^[a-z0-9]" | sort -u)
echo "closure: ${#ALL[@]} packages"
TODO=()
for p in "${ALL[@]}"; do
  if dpkg -s "$p" >/dev/null 2>&1 && [ "$(dpkg -s "$p" | grep -c 'Status: install ok installed')" = 1 ]; then continue; fi
  TODO+=("$p")
done
echo "to download: ${#TODO[@]}"
for p in "${TODO[@]}"; do
  f=$(ls "${p}"_*.deb 2>/dev/null | head -1 || true)
  if [ -n "$f" ]; then continue; fi
  apt-get download "$p" >/dev/null 2>&1 || echo "skip (not downloadable): $p"
done
for d in *.deb; do dpkg -x "$d" "$SYSROOT/root"; done
echo "extracted $(ls *.deb | wc -l) debs into $SYSROOT/root"
du -sh "$SYSROOT/root"
