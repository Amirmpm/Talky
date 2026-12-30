#!/usr/bin/env python3
"""Validate the 20-sample benchmark set (test-results/samples).

Checks metadata.json and the WAV files:

  * exactly 20 entries with the expected ids, no duplicates
  * per language: 4 natural, 4 hard, 2 song
  * required fields present; `reference` may be empty only when
    reference_status is "unverified"
  * reference_status / language / type use the allowed values
  * licence text does not mention NC, ND or ShareAlike
  * every WAV exists, is 16 kHz mono 16-bit PCM, is 8-45 s long (and matches
    the metadata duration) and has the sha256 recorded in the metadata

Exit status 0 = valid, 1 = problems found (listed on stderr).
"""

import argparse
import hashlib
import json
import os
import re
import sys

import soundfile as sf

EXPECTED_IDS = (
    ["fa-natural-%d" % i for i in range(1, 5)]
    + ["fa-hard-%d" % i for i in range(1, 5)]
    + ["fa-song-1", "fa-song-2"]
    + ["en-natural-%d" % i for i in range(1, 5)]
    + ["en-hard-%d" % i for i in range(1, 5)]
    + ["en-song-1", "en-song-2"]
)
SPLIT = {"natural": 4, "hard": 4, "song": 2}
REQUIRED = ["id", "language", "type", "duration_sec", "reference", "reference_status", "source_url", "licence", "licence_url", "authors", "dataset", "processing", "sha256"]
STATUSES = {"dataset", "lyrics", "unverified"}
FORBIDDEN_LICENCE = re.compile(r"(\bnc\b|-nc\b|non-?commercial|\bnd\b|-nd\b|no-?deriv|share-?alike|-sa\b)", re.I)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dir", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "test-results", "samples"))
    p.add_argument("--min-sec", type=float, default=8.0)
    p.add_argument("--max-sec", type=float, default=45.0)
    a = p.parse_args()
    problems = []

    meta_path = os.path.join(a.dir, "metadata.json")
    if not os.path.exists(meta_path):
        sys.stderr.write("missing %s\n" % meta_path)
        return 1
    meta = json.load(open(meta_path, encoding="utf-8"))
    samples = meta.get("samples", [])
    ids = [s.get("id") for s in samples]
    if len(samples) != 20:
        problems.append("expected 20 samples, found %d" % len(samples))
    if sorted(i for i in ids if i) != sorted(EXPECTED_IDS):
        problems.append("ids differ from the expected set: %s" % sorted(set(ids) ^ set(EXPECTED_IDS)))
    if len(set(ids)) != len(ids):
        problems.append("duplicate ids")

    for lang in ("fa", "en"):
        counts = {}
        for s in samples:
            if s.get("language") == lang:
                counts[s.get("type")] = counts.get(s.get("type"), 0) + 1
        if counts != SPLIT:
            problems.append("%s: split is %s, expected %s" % (lang, counts, SPLIT))

    for s in samples:
        cid = s.get("id")
        for k in REQUIRED:
            if k not in s:
                problems.append("%s: missing field %s" % (cid, k))
            elif k != "reference" and (s[k] is None or s[k] == ""):
                problems.append("%s: empty field %s" % (cid, k))
        if s.get("reference_status") not in STATUSES:
            problems.append("%s: bad reference_status %r" % (cid, s.get("reference_status")))
        if not s.get("reference") and s.get("reference_status") != "unverified":
            problems.append("%s: empty reference but reference_status=%s" % (cid, s.get("reference_status")))
        if s.get("language") not in ("fa", "en"):
            problems.append("%s: bad language %r" % (cid, s.get("language")))
        if s.get("type") not in SPLIT:
            problems.append("%s: bad type %r" % (cid, s.get("type")))
        if FORBIDDEN_LICENCE.search(s.get("licence") or ""):
            problems.append("%s: licence looks like NC/ND/ShareAlike: %s" % (cid, s.get("licence")))
        if not str(s.get("source_url", "")).startswith("http"):
            problems.append("%s: source_url is not an URL" % cid)
        path = os.path.join(a.dir, "%s.wav" % cid)
        if not os.path.exists(path):
            problems.append("%s: missing %s" % (cid, path))
            continue
        info = sf.info(path)
        if info.samplerate != 16000 or info.channels != 1 or info.subtype != "PCM_16":
            problems.append("%s: format is %d Hz / %d ch / %s, expected 16000 / 1 / PCM_16" % (cid, info.samplerate, info.channels, info.subtype))
        if not (a.min_sec <= info.duration <= a.max_sec):
            problems.append("%s: duration %.3f s outside %g-%g s" % (cid, info.duration, a.min_sec, a.max_sec))
        if abs(info.duration - float(s.get("duration_sec", -1))) > 0.05:
            problems.append("%s: metadata duration %s != file duration %.3f" % (cid, s.get("duration_sec"), info.duration))
        digest = sha256_file(path)
        if digest != s.get("sha256"):
            problems.append("%s: sha256 mismatch (metadata %s, file %s)" % (cid, s.get("sha256"), digest))

    if problems:
        for pr in problems:
            sys.stderr.write("PROBLEM: %s\n" % pr)
        print("%d problem(s)" % len(problems))
        return 1
    print("OK: %d samples, ids and split valid, every WAV present (16 kHz mono PCM_16, %g-%g s) with matching sha256" % (len(samples), a.min_sec, a.max_sec))
    by_status = {}
    for s in samples:
        by_status[s["reference_status"]] = by_status.get(s["reference_status"], 0) + 1
    print("reference_status counts: %s" % by_status)
    total = sum(os.path.getsize(os.path.join(a.dir, "%s.wav" % s["id"])) for s in samples)
    print("total WAV size: %.2f MB (%d bytes)" % (total / 1e6, total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
