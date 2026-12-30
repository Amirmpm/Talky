#!/usr/bin/env python3
"""MUSAN noise subset: catalogue and extraction by streaming the OpenSLR archive.

MUSAN: A Music, Speech, and Noise Corpus (David Snyder, Guoguo Chen, Daniel
Povey, 2015), OpenSLR resource 17, CC BY 4.0.
https://www.openslr.org/17/   https://openslr.elda.org/resources/17/musan.tar.gz

The archive is ~11 GB.  Only the noise subset (``musan/noise/**.wav``, about
6 hours) is needed, so this script streams the tar.gz over HTTP (it is never
stored on disk), decodes every noise file with libsamplerate-free numpy
statistics and stops reading as soon as the archive moves past the noise
folder.  Two modes:

  catalog --out musan_noise_catalog.json
      per-file acoustic statistics (duration, level, spectral centroid and
      flatness, band-energy fractions, level stationarity).  No audio leaves
      the runner.

  extract --selection noise_selection.json --out-dir noise --max-sec 60
      writes the selected files (mono, 16 kHz, first --max-sec seconds) as WAV
      together with noise_files.json.  selection = ["noise-free-sound-0000.wav", ...]
"""

import argparse
import io
import json
import os
import sys
import tarfile
import time
import urllib.request

import numpy as np
import soundfile as sf

MIRRORS = [
    "https://openslr.elda.org/resources/17/musan.tar.gz",
    "https://www.openslr.org/resources/17/musan.tar.gz",
    "https://openslr.trmal.net/resources/17/musan.tar.gz",
    "https://openslr.magicdatatech.com/resources/17/musan.tar.gz",
]
NOISE_PREFIX = "musan/noise/"
SR = 16000


def open_stream(url):
    urls = [url] if url else MIRRORS
    last = None
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Talky-benchmark-samples/1.0"})
            resp = urllib.request.urlopen(req, timeout=300)  # per-read timeout; the archive is streamed, never stored
            # Force a first read so that an HTTP error surfaces here.
            return resp
        except Exception as e:  # noqa: BLE001
            last = e
            sys.stderr.write("mirror failed %s: %s\n" % (url, e))
    raise SystemExit("no MUSAN mirror reachable: %s" % last)


def decode(b):
    x, sr = sf.read(io.BytesIO(b), dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    if sr != SR:
        raise RuntimeError("unexpected sample rate %d" % sr)
    return x


def band_fraction(spec, freqs, lo, hi):
    m = (freqs >= lo) & (freqs < hi)
    return float(spec[:, m].sum() / (spec.sum() + 1e-12))


def stats(x):
    dur = len(x) / SR
    hop = int(0.02 * SR)
    n = len(x) // hop
    if n < 5:
        return {"duration_sec": round(dur, 3), "too_short": True}
    fr = x[: n * hop].reshape(n, hop) * np.hanning(hop)
    pow_spec = np.abs(np.fft.rfft(fr, axis=1)) ** 2
    freqs = np.fft.rfftfreq(hop, 1.0 / SR)
    rms = np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    # 0.5 s level series for stationarity
    k = 25
    m = n // k
    lev = db[: m * k].reshape(m, k).mean(axis=1) if m > 0 else db
    centroid = float((pow_spec * freqs).sum() / (pow_spec.sum() + 1e-12))
    # spectral flatness (geometric / arithmetic mean of power per frame, median over frames)
    ps = pow_spec + 1e-12
    flat = float(np.median(np.exp(np.log(ps).mean(axis=1)) / ps.mean(axis=1)))
    silent = float((db < db.max() - 50).mean())
    return {
        "duration_sec": round(dur, 3),
        "rms_dbfs": round(float(20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9)), 2),
        "peak_dbfs": round(float(db.max()), 2),
        "spectral_centroid_hz": round(centroid, 1),
        "spectral_flatness": round(flat, 4),
        "band_lt300_hz": round(band_fraction(pow_spec, freqs, 0, 300), 4),
        "band_300_3400_hz": round(band_fraction(pow_spec, freqs, 300, 3400), 4),
        "band_gt3400_hz": round(band_fraction(pow_spec, freqs, 3400, SR / 2), 4),
        "level_std_db_0.5s": round(float(lev.std()), 2),  # low = stationary (hum, air conditioner), high = fluctuating (street, crowd)
        "level_range_db_0.5s": round(float(lev.max() - lev.min()), 2),
        "fraction_below_peak_minus_50db": round(silent, 4),
    }


def stream(a, on_file, on_other):
    resp = open_stream(a.url)
    tf = tarfile.open(fileobj=resp, mode="r|gz")
    t0 = time.time()
    seen_noise = False
    others_after_noise = 0
    n_noise = 0
    n_other = 0
    for member in tf:
        name = member.name
        if member.isfile() and name.startswith(NOISE_PREFIX) and name.lower().endswith(".wav"):
            seen_noise = True
            others_after_noise = 0
            f = tf.extractfile(member)
            b = f.read()
            n_noise += 1
            on_file(os.path.basename(name), b)
            if n_noise % 100 == 0:
                sys.stderr.write("  %d noise files, %.0fs\n" % (n_noise, time.time() - t0))
        else:
            if member.isfile():
                n_other += 1
                on_other(name, tf.extractfile(member) if member.size < 1_000_000 else None)
                if n_other % 2000 == 0:
                    sys.stderr.write("  skipped %d other files (%s), %.0fs\n" % (n_other, name, time.time() - t0))
                if seen_noise and not name.startswith(NOISE_PREFIX):
                    others_after_noise += 1
                    if others_after_noise >= 100:
                        # the noise folder is followed by other subsets (alphabetical order: speech); stop streaming
                        sys.stderr.write("100 files past the noise subset (at %s); stopping the stream\n" % name)
                        break
    sys.stderr.write("done: %d noise files, %d other files, %.0fs\n" % (n_noise, n_other, time.time() - t0))
    return n_noise


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="mode", required=True)
    c = sub.add_parser("catalog")
    c.add_argument("--out", required=True)
    c.add_argument("--url", default=None, help="archive URL (default: try the OpenSLR mirrors in order)")
    c.add_argument("--save-dir", default=None, help="also write the first --max-sec seconds of every noise file here (16 kHz mono PCM16), so that a selection can be made without streaming the archive twice")
    c.add_argument("--max-sec", type=float, default=60.0)
    e = sub.add_parser("extract")
    e.add_argument("--selection", required=True)
    e.add_argument("--out-dir", required=True)
    e.add_argument("--max-sec", type=float, default=60.0)
    e.add_argument("--url", default=None)
    a = p.parse_args()

    if a.mode == "catalog":
        rows = {}
        others = []

        n_saved = 0

        def on_file(fname, b):
            nonlocal n_saved
            try:
                x = decode(b)
                rows[fname] = stats(x)
                if a.save_dir:
                    os.makedirs(a.save_dir, exist_ok=True)
                    sf.write(os.path.join(a.save_dir, fname), x[: int(a.max_sec * SR)], SR, subtype="PCM_16")
                    n_saved += 1
            except Exception as ex:  # noqa: BLE001
                rows[fname] = {"error": "%s: %s" % (type(ex).__name__, ex)}

        def on_other(name, f):
            base = os.path.basename(name)
            if base.lower().startswith("readme") and f is not None:
                others.append({"name": name, "text": f.read().decode("utf-8", "replace")})

        stream(a, on_file, on_other)
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"source": "MUSAN (OpenSLR 17), musan/noise subset", "licence": "CC BY 4.0", "readmes": others, "files": rows}, f, indent=1)
        print("catalog:", len(rows), "noise files;", n_saved, "saved to", a.save_dir if a.save_dir else "-")

    else:
        with open(a.selection, encoding="utf-8") as f:
            sel = json.load(f)
        if isinstance(sel, dict) and "musan" in sel:  # shared selection.json
            sel = sel["musan"]
        wanted = set(sel)
        os.makedirs(a.out_dir, exist_ok=True)
        got = {}

        def on_file(fname, b):
            if fname in wanted:
                full = decode(b)
                x = full[: int(a.max_sec * SR)]
                dest = os.path.join(a.out_dir, fname)
                sf.write(dest, x, SR, subtype="PCM_16")
                got[fname] = {"file": fname, "source_duration_sec": round(len(full) / SR, 3), "written_sec": round(len(x) / SR, 3), "stats": stats(full)}

        stream(a, on_file, lambda name, f: None)
        with open(os.path.join(a.out_dir, "noise_files.json"), "w", encoding="utf-8") as f:
            json.dump({"source": "MUSAN (OpenSLR 17), musan/noise subset", "licence": "CC BY 4.0", "max_sec": a.max_sec, "files": got, "missing": sorted(wanted - set(got))}, f, indent=1)
        print("extracted", len(got), "missing", sorted(wanted - set(got)))
        if wanted - set(got):
            sys.exit(1)


if __name__ == "__main__":
    main()
