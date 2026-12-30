#!/usr/bin/env bash
# Local Linux build of the desktop app without root: Tauri's Linux dependencies (WebKitGTK 4.1, GTK 3,
# libsoup, ALSA) come from a user-space sysroot built by scripts/tauri_sysroot.sh (see desktop/README.md); after it, repair dev symlinks that point at libraries already installed on the host:
#   for l in "$SYSROOT"/root/usr/lib/x86_64-linux-gnu/*.so; do [ -L "$l" ] && [ ! -e "$l" ] && ln -sfn "/usr/lib/x86_64-linux-gnu/$(readlink "$l")" "$l"; done
#   bash desktop/build-linux.sh [--release] [--run]
set -euo pipefail
cd "$(dirname "$0")/.."
export RUSTUP_HOME=${RUSTUP_HOME:-/tmp/rustup} CARGO_HOME=${CARGO_HOME:-/tmp/cargo}
export PATH="$CARGO_HOME/bin:$PATH"
SYSROOT=${SYSROOT:-/tmp/sysroot/root}
LIB="$SYSROOT/usr/lib/x86_64-linux-gnu"
export PKG_CONFIG_PATH="$LIB/pkgconfig:$SYSROOT/usr/share/pkgconfig:${PKG_CONFIG_PATH:-}"
export PKG_CONFIG_SYSROOT_DIR="$SYSROOT"
export BINDGEN_EXTRA_CLANG_ARGS="-I$SYSROOT/usr/include -I$SYSROOT/usr/include/x86_64-linux-gnu"
export LD_LIBRARY_PATH="$LIB:$SYSROOT/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-/tmp/talky-desktop-target}
REL=""; [ "${1:-}" = "--release" ] && REL="--release"
if [ "${CLIPPY:-}" = "1" ]; then
  cargo clippy $REL --manifest-path desktop/src-tauri/Cargo.toml --all-targets "${@:3}"
else
  cargo build $REL --manifest-path desktop/src-tauri/Cargo.toml "${@:3}"
fi
if [ "${1:-}" = "--run" ] || [ "${2:-}" = "--run" ]; then exec "$CARGO_TARGET_DIR/${REL:+release}${REL:-debug}/talky"; fi
