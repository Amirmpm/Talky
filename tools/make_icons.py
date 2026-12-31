#!/usr/bin/env python3
"""Talky's icons, all from the one logo (assets/logo-source.jpg).

    python3 tools/make_icons.py

The logo is a rounded tile on a dark background; the tile is cut out here (a rounded mask a little outside its
rim, so the rim's glow stays) and written at every size the apps and the site use:

  assets/logo.png, assets/icon-192.png, assets/icon-512.png      the site (favicon, brand, the installed app)
  desktop/src-tauri/icons/*.png, icon.ico, icon.icns              the desktop app's icon (window, taskbar, tray,
                                                                 installer; desktop/sync.js copies icon.png into the window)
The sizes are deterministic, so re-running this changes nothing unless the logo does.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "assets" / "logo-source.jpg"
TAURI = ROOT / "desktop" / "src-tauri" / "icons"
SOURCE_SIZE = 1254  # the logo as supplied; the mask below is in its pixels
TILE = (104, 104, 1150, 1150)  # the mask's box (left, top, right, bottom): the tile is at 136..1118
RADIUS = 236


def tile() -> Image.Image:
    """The logo as RGBA with everything outside the rounded tile transparent."""
    im = Image.open(SOURCE).convert("RGB")
    if im.size != (SOURCE_SIZE, SOURCE_SIZE):
        sys.exit(f"{SOURCE}: expected {SOURCE_SIZE}×{SOURCE_SIZE}, got {im.size}")
    scale = 4  # a supersampled mask: smooth edges at every size
    mask = Image.new("L", (SOURCE_SIZE * scale, SOURCE_SIZE * scale), 0)
    box = [v * scale for v in TILE]
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=RADIUS * scale, fill=255)
    mask = mask.resize((SOURCE_SIZE, SOURCE_SIZE), Image.LANCZOS)
    out = im.convert("RGBA")
    out.putalpha(mask)
    return out


def resized(master: Image.Image, size: int) -> Image.Image:
    # straight to the size: LANCZOS from the full-resolution master keeps the ring and the bars crisp
    return master.resize((size, size), Image.LANCZOS)


def main() -> None:
    master = tile()
    assets = ROOT / "assets"
    resized(master, 128).save(assets / "logo.png", optimize=True)
    resized(master, 192).save(assets / "icon-192.png", optimize=True)
    resized(master, 512).save(assets / "icon-512.png", optimize=True)
    TAURI.mkdir(parents=True, exist_ok=True)
    for name, size in [("32x32.png", 32), ("64x64.png", 64), ("128x128.png", 128), ("128x128@2x.png", 256),
                       ("Square30x30Logo.png", 30), ("Square44x44Logo.png", 44), ("Square71x71Logo.png", 71),
                       ("Square89x89Logo.png", 89), ("Square107x107Logo.png", 107), ("Square142x142Logo.png", 142),
                       ("Square150x150Logo.png", 150), ("Square284x284Logo.png", 284), ("Square310x310Logo.png", 310),
                       ("StoreLogo.png", 50), ("icon.png", 512)]:
        resized(master, size).save(TAURI / name, optimize=True)
    big = resized(master, 1024)
    big.save(TAURI / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    big.save(TAURI / "icon.icns")
    print("icons written:", ", ".join(p.name for p in sorted(TAURI.glob("*"))))


if __name__ == "__main__":
    main()
