#!/usr/bin/env python3
"""Build the 20-sample TinyASR benchmark set (16 kHz mono WAV + metadata.json).

Sources (directory given with --sources, see test-results/samples/README.md):

  <sources>/fleurs-clips/    original FLEURS test-split WAVs, written by
                             `python3 tools/ci/fleurs_export.py extract ...`
  <sources>/musan-noise/     MUSAN noise files (first 60 s, 16 kHz mono), written by
                             `python3 tools/ci/musan_catalog.py extract ...`
  <sources>/librispeech/     LibriSpeech dev-clean, extracted from
                             https://www.openslr.org/resources/12/dev-clean.tar.gz
  <sources>/commons/         three recordings from Wikimedia Commons (downloaded
                             automatically with --fetch, sha1-verified)

The clips to use and their roles are read from test-results/samples/selection.json.
Reference transcripts come only from the datasets' own annotations (FLEURS tsv,
LibriSpeech trans.txt) or from the lyrics/captions published by the source
(Wikimedia Commons file page / TimedText pages); nothing is transcribed here.

Processing (always documented in metadata.json):
  clean                      resampled to 16 kHz mono, nothing else
  noise                      clean speech + a segment of a MUSAN noise file, scaled to a
                             given SNR (power of the speech / power of the noise segment,
                             both over the whole clip), then peak-limited to -1 dBFS if needed
  reverb                     clean speech convolved with a synthetic room impulse response
                             (exponentially decaying noise, RT60 and direct-to-reverberant
                             ratio as given, fixed seed), peak-limited to -1 dBFS
  excerpt                    a time range of a longer source recording (songs)
"""

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import subprocess
import sys

import numpy as np
import soundfile as sf
from scipy.signal import fftconvolve

SR = 16000
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SELECTION = os.path.join(HERE, "..", "..", "test-results", "samples", "selection.json")

LIBRISPEECH_URL = "https://www.openslr.org/resources/12/dev-clean.tar.gz"
LIBRISPEECH_SHA256 = "76f87d090650617fca0cac8f88b9416e0ebf80350acb97b343a85fa903728ab3"
FLEURS_URL = "https://storage.googleapis.com/xtreme_translations/FLEURS102/{config}.tar.gz"

# Recordings from Wikimedia Commons: upload URL, sha1 reported by the Commons API
# (a re-download is verified against it) and the file page that documents the licence.
COMMONS = {
    "joje_jooje_talaee.ogg": {
        "url": "https://upload.wikimedia.org/wikipedia/commons/2/2a/%D8%AC%D9%88%D8%AC%D9%87_%D8%B7%D9%84%D8%A7%DB%8C%DB%8C.S85105.ogg",
        "sha1": "20108dcad159c27803d73b328b3a0e5b69fd80b7",
        "page": "https://commons.wikimedia.org/wiki/File:%D8%AC%D9%88%D8%AC%D9%87_%D8%B7%D9%84%D8%A7%DB%8C%DB%8C.S85105.ogg",
    },
    "daisy_bell_favor_denoised.ogg": {
        "url": "https://upload.wikimedia.org/wikipedia/commons/0/07/Daisy_Bell_sung_by_Edward_M._Favor_denoised.ogg",
        "sha1": "28cf9f8097612997af10ca14c639a83ef7716607",
        "page": "https://commons.wikimedia.org/wiki/File:Daisy_Bell_sung_by_Edward_M._Favor_denoised.ogg",
    },
    "grand_old_flag_murray.ogg": {
        "url": "https://upload.wikimedia.org/wikipedia/commons/5/50/Billy_Murray_-_You%27re_a_Grand_Old_Flag.ogg",
        "sha1": "9a3b7cb2b365859a33cc4a9fd22a4ea6b46a67f0",
        "page": "https://commons.wikimedia.org/wiki/File:Billy_Murray_-_You%27re_a_Grand_Old_Flag.ogg",
    },
}

# Lyrics as published by the source (verbatim). Times come from the TimedText caption pages.
SONGS = {
    "fa-song-1": {
        "file": "joje_jooje_talaee.ogg",
        "start": 24.0,
        "end": 40.5,
        "lyrics_source": "https://commons.wikimedia.org/wiki/File:%D8%AC%D9%88%D8%AC%D9%87_%D8%B7%D9%84%D8%A7%DB%8C%DB%8C.S85105.ogg (section 'Lyrics', stanza 1)",
        "captions": "https://commons.wikimedia.org/wiki/TimedText:%D8%AC%D9%88%D8%AC%D9%87_%D8%B7%D9%84%D8%A7%DB%8C%DB%8C.S85105.ogg.fa.srt",
        "caption_window": "25.0-39.0 s (stanza 1)",
        "lines": ["جوجه جوجه طلائی نوکت سرخ و حنائی", "تخم خود را شکستی چگونه بیرون جستی", "تخم خود را شکستی چگونه بیرون جستی"],
        "title": "جوجه طلایی (Golden Chick), Persian children's song",
        "licence": "Public domain (anonymous work made available to the public more than 50 years ago; Wikimedia Commons tags PD-anon-50 and PD-anon-70-EU)",
        "authors": "Unknown (anonymous, early 20th century); hosted on Wikimedia Commons by user Golhaye Behesht; Persian timed captions by user EstherLoer",
    },
    "fa-song-2": {
        "file": "joje_jooje_talaee.ogg",
        "start": 85.0,
        "end": 102.5,
        "lyrics_source": "https://commons.wikimedia.org/wiki/File:%D8%AC%D9%88%D8%AC%D9%87_%D8%B7%D9%84%D8%A7%DB%8C%DB%8C.S85105.ogg (section 'Lyrics', stanza 3)",
        "captions": "https://commons.wikimedia.org/wiki/TimedText:%D8%AC%D9%88%D8%AC%D9%87_%D8%B7%D9%84%D8%A7%DB%8C%DB%8C.S85105.ogg.fa.srt",
        "caption_window": "1:26.5-1:41.0 s (stanza 3)",
        "lines": ["دادم به خود یک تکان مثل رستم پهلــــــوان", "تخم خود را شکستم یکهویی بیرون جستـــم", "تخم خود را شکستم یکهویی بیرون جستـــم"],
        "title": "جوجه طلایی (Golden Chick), Persian children's song",
        "licence": "Public domain (anonymous work made available to the public more than 50 years ago; Wikimedia Commons tags PD-anon-50 and PD-anon-70-EU)",
        "authors": "Unknown (anonymous, early 20th century); hosted on Wikimedia Commons by user Golhaye Behesht; Persian timed captions by user EstherLoer",
    },
    "en-song-1": {
        "file": "daisy_bell_favor_denoised.ogg",
        "start": 36.0,
        "end": 66.8,
        "lyrics_source": "https://commons.wikimedia.org/wiki/TimedText:Daisy_Bell_sung_by_Edward_M._Favor_denoised.ogg.en.srt (captions 12-19); song 'Daisy Bell' by Harry Dacre (1892), public domain",
        "captions": "https://commons.wikimedia.org/wiki/TimedText:Daisy_Bell_sung_by_Edward_M._Favor_denoised.ogg.en.srt",
        "caption_window": "36.5-66.5 s (chorus)",
        "lines": [
            "Daisy, Daisy,",
            "Give me your answer, do!",
            "I'm half crazy,",
            "All for the love of you!",
            "It won't be a stylish marriage,",
            "I can't afford a carriage,",
            "But you'll look sweet upon the seat",
            "Of a bicycle built for two!",
        ],
        "title": "Daisy Bell (Harry Dacre, 1892), sung by Edward M. Favor (1894 wax cylinder, denoised transfer)",
        "licence": "Public domain (composition PD-old; performance PD-US and PD-US-record-expired, as tagged on Wikimedia Commons)",
        "authors": "Harry Dacre (words and music); Edward M. Favor (performance, 1894); Wikimedia Commons user Artoria2e5 (click and noise reduction)",
    },
    "en-song-2": {
        "file": "grand_old_flag_murray.ogg",
        "start": 54.5,
        "end": 84.5,
        "lyrics_source": "https://commons.wikimedia.org/wiki/TimedText:Billy_Murray_-_You%27re_a_Grand_Old_Flag.ogg.en.srt (captions 6-13); song 'You're a Grand Old Flag' by George M. Cohan (1906), public domain",
        "captions": "https://commons.wikimedia.org/wiki/TimedText:Billy_Murray_-_You%27re_a_Grand_Old_Flag.ogg.en.srt",
        "caption_window": "55.1-84.0 s (chorus)",
        "lines": [
            "You're a grand old flag,",
            "though you're torn to a rag,",
            "and forever in peace may you wave.",
            "You're the emblem of,",
            "the land I love.",
            "The home of the free and the brave.",
            "Ev'ry heart beats true",
            "on the Red, White and Blue,",
            "where there's never a boast or brag.",
            "But should auld acquaintance be forgot,",
            "keep your eye on the grand old flag.",
        ],
        "title": "You're a Grand Old Flag (George M. Cohan, 1906), sung by Billy Murray (1906 Edison cylinder)",
        "licence": "Public domain (composition and recording expired; Wikimedia Commons tags PD-old-auto-record-expired and PD-old-auto-expired)",
        "authors": "George M. Cohan (music and lyrics); Billy Murray (performance, 1906)",
    },
}

REVERB = {"rt60_sec": 0.7, "drr_db": 6.0, "seed": 1234}


# ----------------------------------------------------------------------------- helpers


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_audio(path):
    """Decode any audio file to 16 kHz mono float32 with ffmpeg."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def write_wav(path, x):
    sf.write(path, np.clip(x, -1.0, 1.0), SR, subtype="PCM_16")


def peak_limit(x, peak_dbfs=-1.0):
    peak = float(np.abs(x).max()) if len(x) else 0.0
    limit = 10 ** (peak_dbfs / 20)
    if peak > limit:
        return x * (limit / peak), True
    return x, False


def power(x):
    return float(np.mean(x.astype(np.float64) ** 2)) if len(x) else 0.0


def mix_noise(speech, noise, snr_db):
    """Scale the noise segment so that 10*log10(P_speech / P_noise) = snr_db (whole-clip power)."""
    n = len(speech)
    assert len(noise) >= n, "noise segment shorter than the speech clip"
    noise = noise[:n].astype(np.float32)
    ps, pn = power(speech), power(noise)
    gain = np.sqrt(ps / (pn * 10 ** (snr_db / 10.0)))
    mixed = speech + gain * noise
    mixed, limited = peak_limit(mixed)
    return mixed, {"noise_gain": round(float(gain), 6), "speech_rms_dbfs": round(10 * np.log10(ps + 1e-12) / 2, 2), "noise_rms_dbfs_before_gain": round(10 * np.log10(pn + 1e-12) / 2, 2), "peak_limited": limited}


def synthetic_ir(rt60, drr_db, seed, length_sec=1.0):
    """Direct path at t=0 plus exponentially decaying Gaussian noise (the reverberant tail),
    scaled so that the direct-to-reverberant energy ratio is drr_db."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(length_sec * SR)) / SR
    tail = rng.standard_normal(len(t)) * np.exp(-6.91 * t / rt60)
    tail[0] = 0.0
    tail *= np.sqrt(10 ** (-drr_db / 10.0) / power(tail[1:]))
    ir = tail
    ir[0] = 1.0
    return ir


def reverb(x, rt60, drr_db, seed):
    ir = synthetic_ir(rt60, drr_db, seed)
    y = fftconvolve(x.astype(np.float32), ir.astype(np.float32))[: len(x) + len(ir)]
    # keep the natural tail (shorter than the clip + 1 s) and limit the peak
    y, limited = peak_limit(y)
    return y, {"rt60_sec": rt60, "drr_db": drr_db, "seed": seed, "peak_limited": limited, "ir": "direct path + exponentially decaying Gaussian noise (6.91 = ln(10^3) decay constant)"}


def read_librispeech(root):
    """Return {uttid: {path, transcript, speaker, chapter}} for an extracted dev-clean tree."""
    import glob

    out = {}
    for tf in glob.glob(os.path.join(root, "**", "*.trans.txt"), recursive=True):
        d = os.path.dirname(tf)
        for line in open(tf, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            uttid, text = line.split(" ", 1)
            spk, chap, _ = uttid.split("-")
            out[uttid] = {"path": os.path.join(d, uttid + ".flac"), "transcript": text, "speaker": spk, "chapter": chap}
    return out


def fetch(url, dest, sha1=None, sha256=None):
    import urllib.request

    if os.path.exists(dest):
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Talky-benchmark-samples/1.0 (+https://github.com/Amirmpm/Talky)"})
    with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    if sha1:
        got = hashlib.sha1(open(dest, "rb").read()).hexdigest()
        if got != sha1:
            raise SystemExit("%s: sha1 mismatch (got %s, expected %s)" % (dest, got, sha1))


def verify_commons(sources):
    for name, meta in COMMONS.items():
        p = os.path.join(sources, "commons", name)
        if not os.path.exists(p):
            raise SystemExit("missing %s (run with --fetch or download %s)" % (p, meta["url"]))
        got = hashlib.sha1(open(p, "rb").read()).hexdigest()
        if got != meta["sha1"]:
            raise SystemExit("%s: sha1 mismatch (got %s, expected %s)" % (p, got, meta["sha1"]))


# ----------------------------------------------------------------------------- build


def base_entry(cid, lang, typ, x, reference, status, source_url, licence, licence_url, authors, dataset, processing):
    return {
        "id": cid,
        "language": lang,
        "type": typ,
        "duration_sec": round(len(x) / SR, 3),
        "reference": reference,
        "reference_status": status,
        "source_url": source_url,
        "licence": licence,
        "licence_url": licence_url,
        "authors": authors,
        "dataset": dataset,
        "processing": processing,
    }


def build(a):
    sel = json.load(open(a.selection, encoding="utf-8"))
    roles = sel["fleurs_roles"]
    noise_plan = sel.get("noise_plan", {})
    reverb_plan = sel.get("reverb_plan", {})
    os.makedirs(a.out, exist_ok=True)

    # --- FLEURS
    fleurs_dir = os.path.join(a.sources, "fleurs-clips")
    fleurs = {c["file"]: c for c in json.load(open(os.path.join(fleurs_dir, "fleurs_clips.json"), encoding="utf-8"))}
    # --- LibriSpeech
    ls = read_librispeech(os.path.join(a.sources, "librispeech"))
    # --- MUSAN
    noise_meta = {}
    noise_dir = os.path.join(a.sources, "musan-noise")
    if os.path.exists(os.path.join(noise_dir, "noise_files.json")):
        noise_meta = json.load(open(os.path.join(noise_dir, "noise_files.json"), encoding="utf-8"))
    verify_commons(a.sources)

    FLEURS_LICENCE = "CC BY 4.0"
    FLEURS_LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
    FLEURS_AUTHORS = "FLEURS: Alexis Conneau, Min Ma, Simran Khanuja, Yu Zhang, Vera Axelrod, Siddharth Dalmia, Juan Pino, Michael Auli (Meta AI); speakers are FLEURS contributors (not individually identified)"
    LS_LICENCE = "CC BY 4.0"
    LS_LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
    LS_AUTHORS = "LibriSpeech: Vassil Panayotov, Guoguo Chen, Daniel Povey, Sanjeev Khudanpur (2015); recordings: LibriVox public-domain audiobooks (speaker ids only, readers not named by LibriSpeech)"
    MUSAN_AUTHORS = "MUSAN: David Snyder, Guoguo Chen, Daniel Povey (2015); noise subset from freesound.org contributors"

    entries = []

    def fleurs_clip(cid, lang, typ, role_file, processing, note="", extra_processing=None):
        c = fleurs[role_file]
        x = load_audio(os.path.join(fleurs_dir, role_file))
        proc = {"kind": "clean"}
        if extra_processing:
            proc.update(extra_processing(x, cid))
            x = proc.pop("x")
        write_wav(os.path.join(a.out, cid + ".wav"), x)
        e = base_entry(
            cid,
            lang,
            typ,
            x,
            c["transcription"],
            "dataset",
            FLEURS_URL.format(config=c["config"]),
            FLEURS_LICENCE,
            FLEURS_LICENCE_URL,
            FLEURS_AUTHORS,
            "FLEURS (%s, %s split)" % (c["config"], c["split"]),
            processing,
        )
        e.update(
            reference_raw=c["raw_transcription"],
            source_file=role_file,
            source_sha256=c["sha256"],
            fleurs_id=c["fleurs_id"],
            speaker_id=c.get("speaker_id"),
            gender=c.get("gender"),
            processing_detail=proc,
            selection_note=note,
        )
        entries.append(e)

    def ls_clip(cid, typ, uttid, processing, note="", extra_processing=None):
        u = ls[uttid]
        x = load_audio(u["path"])
        proc = {"kind": "clean"}
        if extra_processing:
            proc.update(extra_processing(x, cid))
            x = proc.pop("x")
        write_wav(os.path.join(a.out, cid + ".wav"), x)
        e = base_entry(
            cid,
            "en",
            typ,
            x,
            u["transcript"],
            "dataset",
            LIBRISPEECH_URL,
            LS_LICENCE,
            LS_LICENCE_URL,
            LS_AUTHORS,
            "LibriSpeech dev-clean",
            processing,
        )
        e.update(
            source_file="%s/%s/%s.flac" % (u["speaker"], u["chapter"], uttid),
            speaker_id=u["speaker"],
            chapter=u["chapter"],
            utterance_id=uttid,
            processing_detail=proc,
            selection_note=note,
        )
        entries.append(e)

    def noise_processing(x, cid):
        plan = noise_plan[cid]
        nf = plan["file"]
        nz = load_audio(os.path.join(noise_dir, nf))
        off = int(plan["offset_sec"] * SR)
        seg = nz[off:]
        mixed, info = mix_noise(x, seg, plan["snr_db"])
        info.update(
            kind="noise",
            noise_file=nf,
            noise_source="MUSAN (OpenSLR 17) musan/noise/%s" % nf,
            noise_offset_sec=plan["offset_sec"],
            snr_db=plan["snr_db"],
            snr_definition="10*log10(mean square of clean speech / mean square of the noise segment), whole clip",
        )
        return {"x": mixed, **info}

    def reverb_processing(x, cid):
        plan = reverb_plan[cid]
        y, info = reverb(x, plan["rt60_sec"], plan["drr_db"], plan["seed"])
        info.update(kind="reverb")
        return {"x": y, **info}

    # ---- Persian: FLEURS fa_ir test split
    for i in range(1, 5):
        cid = "fa-natural-%d" % i
        fleurs_clip(cid, "fa", "natural", roles[cid]["file"], "clean (16 kHz mono resample)", note=roles[cid]["why"])
    cid = "fa-hard-1"
    fleurs_clip(cid, "fa", "hard", roles[cid]["file"], "mixed MUSAN noise %s at %d dB SNR" % (noise_plan[cid]["file"], noise_plan[cid]["snr_db"]), extra_processing=noise_processing, note=roles[cid]["why"])
    cid = "fa-hard-2"
    fleurs_clip(cid, "fa", "hard", roles[cid]["file"], "simulated room reverb (synthetic IR, RT60 %.1f s, DRR %.0f dB)" % (reverb_plan[cid]["rt60_sec"], reverb_plan[cid]["drr_db"]), extra_processing=reverb_processing, note=roles[cid]["why"])
    fleurs_clip("fa-hard-3", "fa", "hard", roles["fa-hard-3"]["file"], "clean (16 kHz mono resample); fast speech", note=roles["fa-hard-3"]["why"])
    fleurs_clip("fa-hard-4", "fa", "hard", roles["fa-hard-4"]["file"], "clean (16 kHz mono resample); pauses, quiet recording", note=roles["fa-hard-4"]["why"])

    # ---- Persian songs (Wikimedia Commons)
    for cid in ("fa-song-1", "fa-song-2"):
        s = SONGS[cid]
        x = load_audio(os.path.join(a.sources, "commons", s["file"]))
        x = x[int(s["start"] * SR) : int(s["end"] * SR)]
        write_wav(os.path.join(a.out, cid + ".wav"), x)
        e = base_entry(
            cid,
            "fa",
            "song",
            x,
            " ".join(s["lines"]),
            "lyrics",
            COMMONS[s["file"]]["page"],
            s["licence"],
            COMMONS[s["file"]]["page"],
            s["authors"],
            "Wikimedia Commons",
            "excerpt %.1f-%.1f s of the source recording (16 kHz mono resample); %s" % (s["start"], s["end"], s["title"]),
        )
        e.update(
            reference_source=s["lyrics_source"],
            reference_lines=s["lines"],
            reference_captions=s["captions"],
            reference_caption_window=s["caption_window"],
            source_file=s["file"],
            source_sha1=COMMONS[s["file"]]["sha1"],
            source_start_sec=s["start"],
            source_end_sec=s["end"],
            licence_url=COMMONS[s["file"]]["page"],
            reference_note="lyrics text from the file page (stanza %s); the excerpt covers exactly the stanza's timed captions; the two fa-song clips come from the same recording (two different stanzas)"
            % ("1" if cid == "fa-song-1" else "3"),
        )
        entries.append(e)

    # ---- English: LibriSpeech dev-clean
    LS_PICKS = {
        "en-natural-1": ("2803-154320-0001", "15.6 s, 11.3 chars/s, no internal pause; speaker 2803"),
        "en-natural-2": ("1462-170138-0024", "16.4 s, 12.8 chars/s, no internal pause; speaker 1462"),
        "en-natural-3": ("6313-66129-0021", "12.9 s, 15.4 chars/s, no internal pause; speaker 6313"),
        "en-natural-4": ("422-122949-0023", "14.9 s, 12.3 chars/s, no internal pause; speaker 422"),
    }
    for cid, (uttid, note) in LS_PICKS.items():
        ls_clip(cid, "natural", uttid, "clean (16 kHz mono resample from FLAC)", note=note)
    cid = "en-hard-1"
    ls_clip(cid, "hard", "3536-23268-0001", "mixed MUSAN noise %s at %d dB SNR" % (noise_plan[cid]["file"], noise_plan[cid]["snr_db"]), extra_processing=noise_processing, note="15.9 s, 13.7 chars/s; speaker 3536")
    cid = "en-hard-2"
    ls_clip(cid, "hard", "1272-135031-0024", "simulated room reverb (synthetic IR, RT60 %.1f s, DRR %.0f dB)" % (reverb_plan[cid]["rt60_sec"], reverb_plan[cid]["drr_db"]), extra_processing=reverb_processing, note="14.5 s, 12.2 chars/s; speaker 1272")
    ls_clip("en-hard-3", "hard", "6241-66616-0010", "clean (16 kHz mono resample from FLAC); fast speech", "fastest utterance of dev-clean in 8-45 s: 9.4 s, 17.3 chars/s; speaker 6241")
    # en-hard-4: FLEURS en_us, pauses + technical terms
    fleurs_clip("en-hard-4", "en", "hard", "6923678949967639873.wav", "clean (16 kHz mono resample); pauses", "FLEURS en_us test: 20.7 s, 5 internal pauses >= 0.5 s (3.4 s), Latin/linguistic terms; no speaker id in FLEURS")

    # ---- English songs
    for cid in ("en-song-1", "en-song-2"):
        s = SONGS[cid]
        x = load_audio(os.path.join(a.sources, "commons", s["file"]))
        x = x[int(s["start"] * SR) : int(s["end"] * SR)]
        write_wav(os.path.join(a.out, cid + ".wav"), x)
        e = base_entry(
            cid,
            "en",
            "song",
            x,
            " ".join(s["lines"]),
            "lyrics",
            COMMONS[s["file"]]["page"],
            s["licence"],
            COMMONS[s["file"]]["page"],
            s["authors"],
            "Wikimedia Commons",
            "excerpt %.1f-%.1f s of the source recording (16 kHz mono resample); %s" % (s["start"], s["end"], s["title"]),
        )
        e.update(
            reference_source=s["lyrics_source"],
            reference_lines=s["lines"],
            reference_captions=s["captions"],
            reference_caption_window=s["caption_window"],
            source_file=s["file"],
            source_sha1=COMMONS[s["file"]]["sha1"],
            source_start_sec=s["start"],
            source_end_sec=s["end"],
            reference_note="reference text = the source's English timed captions for exactly this time window (a transcription of the recording published with the file); the song's lyrics are public domain",
        )
        entries.append(e)

    # ---- hashes and ordering
    order = ["fa-natural-%d" % i for i in range(1, 5)] + ["fa-hard-%d" % i for i in range(1, 5)] + ["fa-song-1", "fa-song-2"]
    order += ["en-natural-%d" % i for i in range(1, 5)] + ["en-hard-%d" % i for i in range(1, 5)] + ["en-song-1", "en-song-2"]
    by_id = {e["id"]: e for e in entries}
    final = []
    for cid in order:
        e = by_id[cid]
        path = os.path.join(a.out, cid + ".wav")
        info = sf.info(path)
        e["duration_sec"] = round(info.duration, 3)
        e["sha256"] = sha256_file(path)
        e["format"] = "%d Hz, %d channel(s), %s" % (info.samplerate, info.channels, info.subtype)
        final.append(e)
    meta = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "about": "20-sample TinyASR benchmark set; see README.md. reference_status: dataset = the dataset's own transcript (FLEURS tsv / LibriSpeech trans.txt); lyrics = lyrics or captions published by the source for exactly this excerpt. No transcript was written, corrected or produced by an ASR model.",
        "reverb": REVERB,
        "musan_licence": {"licence": "CC BY 4.0", "licence_url": "https://creativecommons.org/licenses/by/4.0/", "source": "https://www.openslr.org/17/", "authors": MUSAN_AUTHORS},
        "samples": final,
    }
    with open(os.path.join(a.out, "metadata.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("wrote %d clips to %s" % (len(final), a.out))
    for e in final:
        print("  %-13s %s %-7s %6.2fs %-9s %s" % (e["id"], e["language"], e["type"], e["duration_sec"], e["reference_status"], e["processing"][:70]))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sources", required=True, help="directory with fleurs-clips/, musan-noise/, librispeech/, commons/")
    p.add_argument("--out", default=os.path.join(HERE, "..", "..", "test-results", "samples"))
    p.add_argument("--selection", default=DEFAULT_SELECTION)
    p.add_argument("--fetch", action="store_true", help="download the Commons recordings (sha1-verified) and the LibriSpeech archive if missing")
    p.add_argument("--readme", default=None, help="README.md whose table between the markers <!-- sample-table-start --> and <!-- sample-table-end --> is regenerated")
    a = p.parse_args()
    a.selection = os.path.abspath(a.selection)
    if a.fetch:
        for name, meta in COMMONS.items():
            fetch(meta["url"], os.path.join(a.sources, "commons", name), sha1=meta["sha1"])
        ls_root = os.path.join(a.sources, "librispeech", "LibriSpeech", "dev-clean")
        if not os.path.isdir(ls_root):
            tar = os.path.join(a.sources, "librispeech", "dev-clean.tar.gz")
            fetch(LIBRISPEECH_URL, tar)
            if sha256_file(tar) != LIBRISPEECH_SHA256:
                raise SystemExit("LibriSpeech archive sha256 mismatch")
            import tarfile

            with tarfile.open(tar) as tf:
                tf.extractall(os.path.join(a.sources, "librispeech"), filter="data")
    build(a)
    if a.readme:
        update_readme(a.readme, os.path.join(a.out, "metadata.json"))


def update_readme(path, metadata_path):
    meta = json.load(open(metadata_path, encoding="utf-8"))
    rows = ["| id | type | duration (s) | source clip | reference status | processing |", "|---|---|---|---|---|---|"]
    for s in meta["samples"]:
        src = s.get("source_file", "")
        if "source_start_sec" in s:
            src = "%s, %.1f-%.1f s" % (src, s["source_start_sec"], s["source_end_sec"])
        elif s.get("utterance_id"):
            src = "LibriSpeech %s (speaker %s)" % (s["source_file"], s["speaker_id"])
        elif s.get("fleurs_id") is not None:
            src = "FLEURS %s %s (text id %s)" % (s["dataset"].split()[1].strip("(),"), s["source_file"], s["fleurs_id"])
        proc = s["processing"].split(";")[-1].strip() if s["processing"] else ""
        rows.append("| `%s` | %s | %.2f | %s | %s | %s |" % (s["id"], s["type"], s["duration_sec"], src, s["reference_status"], proc))
    table = "\n".join(rows)
    text = open(path, encoding="utf-8").read()
    start = text.index("<!-- sample-table-start -->") + len("<!-- sample-table-start -->")
    end = text.index("<!-- sample-table-end -->")
    open(path, "w", encoding="utf-8").write(text[:start] + "\n" + table + "\n" + text[end:])


if __name__ == "__main__":
    main()
