#!/usr/bin/env python3
"""FLEURS clip export: catalogue or extract rows of the test split.

Dataset: FLEURS (Conneau et al., 2022), CC BY 4.0.
https://huggingface.co/datasets/google/fleurs   (license: cc-by-4.0)

Two loaders:

  gcs (default)  streams the official release tarball
                 https://storage.googleapis.com/xtreme_translations/FLEURS102/<config>.tar.gz
                 The tarball starts with <config>/dev.tsv, then audio/dev/*.wav,
                 audio/test/*.wav, audio/train/*.wav and finally train.tsv and
                 test.tsv, so the whole archive is streamed once (never stored);
                 only the requested split's audio is decoded.  Works from the
                 development sandbox and from CI.
  hf             google/fleurs through the `datasets` library, or the
                 auto-converted parquet files through the datasets-server API.

Two modes:

  catalog --configs fa_ir en_us --split test --out catalog.json
      For every row of the split: the dataset annotations (FLEURS text id,
      file name, gender, raw and normalized transcription, number of samples)
      and acoustic statistics (duration, speech rate, leading/trailing
      silence, internal pauses).  No audio is written.

  extract --selection selection.json --out-dir clips
      selection.json = {"fleurs": {"fa_ir": {"split": "test", "files": ["<id>.wav", ...]}}}
      Writes the original WAV bytes of the selected rows (unchanged) to
      out-dir/<file name> and out-dir/fleurs_clips.json with the annotations.

FLEURS does not publish speaker ids; rows are identified by file name and
FLEURS text id.
"""

import argparse
import hashlib
import io
import json
import os
import sys
import tarfile
import time
import urllib.request

import numpy as np
import soundfile as sf

HF_DATASET = "google/fleurs"
GCS_BASE = "https://storage.googleapis.com/xtreme_translations/FLEURS102/"
UA = {"User-Agent": "Talky-benchmark-samples/1.0 (+https://github.com/Amirmpm/Talky)"}


# --------------------------------------------------------------------------- stats


def acoustic_stats(x, sr):
    x = np.asarray(x, dtype=np.float32)
    dur = len(x) / sr
    hop = int(0.02 * sr)
    n = len(x) // hop
    if n == 0:
        return {"duration_sec": round(dur, 3)}
    fr = x[: n * hop].reshape(n, hop)
    rms = np.sqrt((fr ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    peak = float(db.max())
    voiced = db > peak - 35
    runs = []
    i = 0
    while i < n:
        if not voiced[i]:
            j = i
            while j < n and not voiced[j]:
                j += 1
            runs.append((i, j))
            i = j
        else:
            i += 1
    lead = runs[0][1] * 0.02 if runs and runs[0][0] == 0 else 0.0
    trail = (n - runs[-1][0]) * 0.02 if runs and runs[-1][1] == n else 0.0
    internal = [(a, b) for a, b in runs if a > 0 and b < n]
    long_p = [(a, b) for a, b in internal if (b - a) * 0.02 >= 0.5]
    speech = dur - lead - trail - sum((b - a) * 0.02 for a, b in long_p)
    out = {
        "duration_sec": round(dur, 3),
        "peak_dbfs": round(peak, 2),
        "rms_dbfs": round(float(20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9)), 2),
        "leading_silence_sec": round(lead, 3),
        "trailing_silence_sec": round(trail, 3),
        "pauses_ge_0.5s": len(long_p),
        "pauses_ge_1.0s": sum(1 for a, b in internal if (b - a) * 0.02 >= 1.0),
        "pause_total_sec": round(sum((b - a) * 0.02 for a, b in long_p), 3),
        "speech_sec_no_pauses": round(speech, 3),
    }
    out.update(f0_stats(x, sr, peak))
    return out


def f0_stats(x, sr, peak_dbfs):
    """Median / inter-quartile range of the fundamental frequency over loud frames (autocorrelation,
    60-400 Hz). FLEURS has no speaker ids; the F0 median is used only as a proxy to pick clips that
    most likely come from different speakers."""
    frame = int(0.04 * sr)
    hop = int(0.02 * sr)
    n = (len(x) - frame) // hop + 1
    if n < 5:
        return {"f0_median_hz": None, "f0_iqr_hz": None}
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    fr = x[idx] * np.hanning(frame)
    rms = np.sqrt((fr ** 2).mean(axis=1) + 1e-12)
    fr = fr[20 * np.log10(rms + 1e-9) > peak_dbfs - 30]
    if len(fr) < 5:
        return {"f0_median_hz": None, "f0_iqr_hz": None}
    fr = fr - fr.mean(axis=1, keepdims=True)
    spec = np.fft.rfft(fr, axis=1, n=2 * frame)
    ac = np.fft.irfft(spec * np.conj(spec), axis=1)[:, :frame]
    ac = ac / (ac[:, :1] + 1e-9)
    lo, hi = int(sr / 400), int(sr / 60)
    seg = ac[:, lo:hi]
    k = seg.argmax(axis=1) + lo
    best = seg.max(axis=1)
    good = best > 0.6
    if good.sum() < 5:
        return {"f0_median_hz": None, "f0_iqr_hz": None}
    f0 = sr / k[good]
    q25, q50, q75 = np.percentile(f0, [25, 50, 75])
    return {"f0_median_hz": round(float(q50), 1), "f0_iqr_hz": round(float(q75 - q25), 1), "f0_voiced_frames": int(good.sum())}


def decode(b):
    x, sr = sf.read(io.BytesIO(b), dtype="float32", always_2d=True)
    return x.mean(axis=1), sr


def finish_row(ann, st):
    text = ann.get("transcription") or ""
    nchar = len("".join(text.split()))
    st.update(
        fleurs_id=ann.get("id"),
        file=ann.get("filename"),
        path=ann.get("path") or ann.get("filename"),
        speaker_id=ann.get("speaker_id"),
        gender=ann.get("gender"),
        transcription=text,
        raw_transcription=ann.get("raw_transcription"),
        num_samples=ann.get("num_samples"),
        sample_rate=ann.get("sample_rate") or st.get("sample_rate"),
        n_chars=nchar,
        chars_per_sec=round(nchar / st["duration_sec"], 2) if st.get("duration_sec") else None,
        chars_per_sec_speech=round(nchar / st["speech_sec_no_pauses"], 2) if st.get("speech_sec_no_pauses") else None,
    )
    return st


# --------------------------------------------------------------------------- gcs loader


def parse_tsv(text):
    """FLEURS tsv columns: id, filename, raw_transcription, transcription, <words>, num_samples, gender, ..."""
    rows = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        f = line.split("\t")
        if len(f) < 3:
            continue
        rows[f[1]] = {
            "id": f[0],
            "filename": f[1],
            "raw_transcription": f[2],
            "transcription": f[3],
            "num_samples": int(f[5]) if len(f) > 5 and f[5].isdigit() else None,
            "gender": f[6] if len(f) > 6 else None,
        }
    return rows


def stream_gcs(config, split, on_audio):
    """Stream the official tarball; call on_audio(filename, bytes) for every wav of `split`.

    Returns the annotation dict (file name -> row) for `split`.
    """
    url = GCS_BASE + config + ".tar.gz"
    sys.stderr.write("streaming %s\n" % url)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as resp:
        tf = tarfile.open(fileobj=resp, mode="r|gz")
        t0 = time.time()
        ann = {}
        n = 0
        prefix = "%s/audio/%s/" % (config, split)
        tsv_name = "%s/%s.tsv" % (config, split)
        for member in tf:
            name = member.name
            if not member.isfile():
                continue
            if name == tsv_name:
                ann = parse_tsv(tf.extractfile(member).read().decode("utf-8"))
                sys.stderr.write("  %s: %d annotation rows\n" % (tsv_name, len(ann)))
            elif name.startswith(prefix) and name.lower().endswith(".wav"):
                n += 1
                on_audio(os.path.basename(name), tf.extractfile(member).read())
                if n % 200 == 0:
                    sys.stderr.write("  %d %s files, %.0fs\n" % (n, split, time.time() - t0))
    return ann


def gcs_catalog(configs, split, out):
    result = {}
    for cfg in configs:
        stats = {}

        def on_audio(fname, b, stats=stats):
            try:
                x, sr = decode(b)
                stats[fname] = acoustic_stats(x, sr)
                stats[fname]["sample_rate"] = sr
            except Exception as e:  # noqa: BLE001
                stats[fname] = {"error": "%s: %s" % (type(e).__name__, e)}

        ann = stream_gcs(cfg, split, on_audio)
        rows = []
        for fname, st in stats.items():
            a = ann.get(fname, {})
            st["sample_rate"] = a.get("sample_rate", st.get("sample_rate"))
            rows.append(finish_row(a, st))
        missing = [f for f in ann if f not in stats]
        rows.sort(key=lambda r: r["file"])
        result[cfg] = {"dataset": "FLEURS (xtreme_translations/FLEURS102 on storage.googleapis.com)", "config": cfg, "split": split, "loader": "gcs", "n_rows": len(rows), "annotations_without_audio": missing, "rows": rows}
        print("%s/%s: %d rows (gcs)" % (cfg, split, len(rows)))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)


def gcs_extract(sel, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    clips = []
    ok = True
    for cfg, s in sel.items():
        wanted = {os.path.basename(x) for x in s["files"]}
        got = {}

        def on_audio(fname, b, got=got):
            if fname in wanted:
                got[fname] = b

        ann = stream_gcs(cfg, s["split"], on_audio)
        for fname in sorted(got):
            with open(os.path.join(out_dir, fname), "wb") as f:
                f.write(got[fname])
            x, sr = decode(got[fname])
            a = ann.get(fname, {})
            clips.append(
                {
                    "config": cfg,
                    "split": s["split"],
                    "file": fname,
                    "fleurs_id": a.get("id"),
                    "speaker_id": None,
                    "gender": a.get("gender"),
                    "transcription": a.get("transcription"),
                    "raw_transcription": a.get("raw_transcription"),
                    "num_samples": a.get("num_samples"),
                    "sample_rate": sr,
                    "duration_sec": round(len(x) / sr, 3),
                    "sha256": hashlib.sha256(got[fname]).hexdigest(),
                }
            )
        missing = wanted - set(got)
        ok = ok and not missing
        print("%s/%s: extracted %d, missing %d" % (cfg, s["split"], len(got), len(missing)))
        if missing:
            sys.stderr.write("MISSING in %s/%s: %s\n" % (cfg, s["split"], sorted(missing)))
    with open(os.path.join(out_dir, "fleurs_clips.json"), "w", encoding="utf-8") as f:
        json.dump(clips, f, ensure_ascii=False, indent=1)
    return ok


# --------------------------------------------------------------------------- hf loader


def http_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def iter_rows_hf(config, split):
    """Yield dict rows (annotations + decoded audio + original bytes) from google/fleurs."""
    try:
        import datasets

        ds = datasets.load_dataset(HF_DATASET, config, split=split)  # decoded audio
        raw = ds.cast_column("audio", datasets.Audio(decode=False))  # original file bytes
        for i in range(len(ds)):
            rr = raw[i]
            dd = ds[i]
            arr = np.asarray(dd["audio"]["array"], dtype=np.float32)
            yield {
                "id": str(rr.get("id", i)),
                "filename": os.path.basename(rr["audio"].get("path") or rr.get("path") or ""),
                "path": rr["audio"].get("path") or rr.get("path") or "",
                "gender": rr.get("gender"),
                "transcription": rr.get("transcription"),
                "raw_transcription": rr.get("raw_transcription"),
                "audio_bytes": rr["audio"]["bytes"],
                "audio_array": arr,
                "sample_rate": dd["audio"].get("sampling_rate", ds.features["audio"].sampling_rate),
                "loader": "datasets",
            }
        return
    except Exception as e:  # noqa: BLE001 - fall back to parquet
        sys.stderr.write("datasets loader failed for %s/%s (%s: %s); falling back to parquet\n" % (config, split, type(e).__name__, e))
    import pyarrow.parquet as pq

    urls = http_json("https://huggingface.co/api/datasets/%s/parquet/%s/%s" % (HF_DATASET, config, split))
    for url in urls:
        sys.stderr.write("  parquet %s\n" % url)
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=600) as r:
            data = r.read()
        table = pq.read_table(io.BytesIO(data))
        cols = table.column_names
        for batch in table.to_batches():
            d = batch.to_pydict()
            for i in range(batch.num_rows):
                au = d["audio"][i]
                arr, sr = decode(au["bytes"])
                yield {
                    "id": str(d["id"][i]) if "id" in cols else str(i),
                    "filename": os.path.basename(au.get("path") or (d["path"][i] if "path" in cols else "")),
                    "path": au.get("path") or (d["path"][i] if "path" in cols else ""),
                    "gender": d["gender"][i] if "gender" in cols else None,
                    "transcription": d["transcription"][i] if "transcription" in cols else None,
                    "raw_transcription": d["raw_transcription"][i] if "raw_transcription" in cols else None,
                    "audio_bytes": au["bytes"],
                    "audio_array": arr,
                    "sample_rate": sr,
                    "loader": "parquet",
                }


def hf_catalog(configs, split, out):
    result = {}
    for cfg in configs:
        rows = []
        loader = None
        for r in iter_rows_hf(cfg, split):
            loader = r["loader"]
            st = acoustic_stats(r["audio_array"], r["sample_rate"])
            st["sample_rate"] = r["sample_rate"]
            rows.append(finish_row(r, st))
        result[cfg] = {"dataset": HF_DATASET, "config": cfg, "split": split, "loader": loader, "n_rows": len(rows), "rows": rows}
        print("%s/%s: %d rows (%s)" % (cfg, split, len(rows), loader))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)


def hf_extract(sel, out_dir):
    import hashlib

    os.makedirs(out_dir, exist_ok=True)
    clips = []
    ok = True
    for cfg, s in sel.items():
        wanted = {os.path.basename(x) for x in s["files"]}
        seen = set()
        for r in iter_rows_hf(cfg, s["split"]):
            fname = r["filename"]
            if fname in wanted:
                with open(os.path.join(out_dir, fname), "wb") as f:
                    f.write(r["audio_bytes"])
                clips.append(
                    {
                        "config": cfg,
                        "split": s["split"],
                        "file": fname,
                        "fleurs_id": r["id"],
                        "speaker_id": None,
                        "gender": r["gender"],
                        "transcription": r["transcription"],
                        "raw_transcription": r["raw_transcription"],
                        "sample_rate": r["sample_rate"],
                        "duration_sec": round(len(r["audio_array"]) / r["sample_rate"], 3),
                        "sha256": hashlib.sha256(r["audio_bytes"]).hexdigest(),
                    }
                )
                seen.add(fname)
        missing = wanted - seen
        ok = ok and not missing
        print("%s/%s: extracted %d, missing %d" % (cfg, s["split"], len(seen), len(missing)))
        if missing:
            sys.stderr.write("MISSING in %s/%s: %s\n" % (cfg, s["split"], sorted(missing)))
    with open(os.path.join(out_dir, "fleurs_clips.json"), "w", encoding="utf-8") as f:
        json.dump(clips, f, ensure_ascii=False, indent=1)
    return ok


# --------------------------------------------------------------------------- cli


def load_selection(path):
    """selection.json may wrap the FLEURS part under "fleurs" (shared file) or contain it directly."""
    with open(path, encoding="utf-8") as f:
        sel = json.load(f)
    if "fleurs" in sel:
        sel = sel["fleurs"]
    return sel


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="mode", required=True)
    c = sub.add_parser("catalog")
    c.add_argument("--configs", nargs="*", default=None)
    c.add_argument("--split", default="test")
    c.add_argument("--out", required=True)
    c.add_argument("--loader", choices=["gcs", "hf"], default="gcs")
    e = sub.add_parser("extract")
    e.add_argument("--selection", required=True)
    e.add_argument("--out-dir", required=True)
    e.add_argument("--loader", choices=["gcs", "hf"], default="gcs")
    a = p.parse_args()
    if a.mode == "catalog" and not a.configs:
        p.error("catalog needs --configs")
    if a.mode == "catalog":
        (gcs_catalog if a.loader == "gcs" else hf_catalog)(a.configs, a.split, a.out)
    else:
        ok = (gcs_extract if a.loader == "gcs" else hf_extract)(load_selection(a.selection), a.out_dir)
        if not ok:
            sys.exit(1)


if __name__ == "__main__":
    main()
