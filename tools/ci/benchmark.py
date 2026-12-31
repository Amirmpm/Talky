#!/usr/bin/env python3
"""Benchmark driver: runs the real engine (the `bench` example of the desktop crate) on every sample of a
verified set and reports WER / CER / RTF per clip and per group, as Markdown and JSON.

    python3 tools/ci/benchmark.py --models DIR --samples test-results/samples --bench PATH/to/bench \
        --out test-results/asr-benchmark-20.json --md docs/engineering/BENCHMARK_RESULTS.md

Metrics: WER = edit distance / reference words, CER = edit distance / reference characters, after a
normalisation that removes punctuation and case and unifies Persian/Arabic letter variants; the same
normalisation is applied to the reference and the hypothesis. RTF = decode seconds / audio seconds
(lower is faster). No transcripts are ever invented: the reference is the one stored with the sample.
"""
import argparse, json, os, re, subprocess, sys, unicodedata, time

DROPS = dict.fromkeys(map(ord, "ًٌٍَُِّْـْ"), None)
PUNCT = re.compile(r"[\s{}]+".format(re.escape("!.?,;:()[]{}«»\"'“”‘’…—–-،؛؟‹›/\\|*_~=+<>#@$%^&`")))


def normalise(text, lang):
    text = unicodedata.normalize("NFC", text)
    text = text.translate(DROPS)
    text = text.replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه").replace("ة", "ه")
    text = text.replace("أ", "ا").replace("إ", "ا").replace("ؤ", "و").replace("ٱ", "ا").replace("\u0654", "")  # hamza spellings
    text = text.replace("\u200c", " ")  # ZWNJ
    text = text.lower()
    text = PUNCT.sub(" ", text)
    if lang.startswith("en"):
        text = re.sub(r"\b(\d+)\b", " ", text)
    return " ".join(text.split())


def edit_distance(a, b):
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def align(rw, hw):
    """Word alignment of the normalised texts: yields (ref word, hyp word) for substitutions and deletions
    (hyp word None) — the basis of the error analysis."""
    n, m = len(rw), len(hw)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (rw[i - 1] != hw[j - 1]))
    pairs, i, j = [], n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (rw[i - 1] != hw[j - 1]):
            if rw[i - 1] != hw[j - 1]:
                pairs.append((rw[i - 1], hw[j - 1]))
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            pairs.append((rw[i - 1], None)); i -= 1
        else:
            j -= 1
    return pairs


def metrics(ref, hyp, lang):
    r, h = normalise(ref, lang), normalise(hyp, lang)
    rw, hw = r.split(), h.split()
    return {
        "wer": (edit_distance(rw, hw) / len(rw)) if rw else (0.0 if not hw else 1.0),
        "cer": (edit_distance(r, h) / len(r)) if r else (0.0 if not h else 1.0),
        "ref_words": len(rw), "hyp_words": len(hw),
    }


def load_samples(d):
    meta = json.load(open(os.path.join(d, "metadata.json"), encoding="utf-8"))
    items = meta if isinstance(meta, list) else meta.get("samples") or meta.get("clips") or meta.get("items")
    out = []
    for it in items:
        f = it.get("file") or it.get("audio") or it.get("wav") or it.get("path") or (it.get("id", "") + ".wav")
        ref = it.get("reference") or it.get("transcript") or it.get("text") or it.get("ref")
        lang = it.get("lang") or it.get("language") or "fa"
        out.append({"id": it.get("id") or os.path.basename(f), "file": os.path.join(d, f) if not os.path.isabs(f) else f,
                    "reference": ref, "lang": lang.split("-")[0].lower(),
                    "group": it.get("group") or it.get("category") or it.get("kind") or it.get("type") or "", "meta": it})
    return out


def run(bench, models, sample, lang, beam):
    t0 = time.time()
    p = subprocess.run([bench, models, sample["file"], lang, str(beam)], capture_output=True, text=True)
    if p.returncode != 0:
        return {"error": p.stderr.strip()[-300:], "wall_sec": time.time() - t0}
    d = json.loads(p.stdout.strip().splitlines()[-1])
    d["wall_sec"] = time.time() - t0
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True); ap.add_argument("--samples", required=True); ap.add_argument("--bench", required=True)
    ap.add_argument("--out"); ap.add_argument("--md"); ap.add_argument("--beams", default="1"); ap.add_argument("--no-auto", action="store_true")
    a = ap.parse_args()
    samples = load_samples(a.samples)
    beams = [int(b) for b in a.beams.split(",")]
    results = []
    for s in samples:
        row = {"id": s["id"], "lang": s["lang"], "group": s["group"], "reference": s["reference"], "source": s["meta"].get("source") or s["meta"].get("licence") or ""}
        if not a.no_auto:
            auto = run(a.bench, a.models, s, "auto", beams[0])
            row["auto_lang"] = auto.get("lang"); row["lid_sure"] = (auto.get("lid") or {}).get("sure"); row["lid_likeliest"] = (auto.get("lid") or {}).get("likeliest")
            row["auto_correct_lang"] = (auto.get("lang") == s["lang"]) if "error" not in auto else None
            row["auto_text"] = auto.get("text")
        for beam in beams:
            r = run(a.bench, a.models, s, s["lang"], beam)
            if "error" in r:
                row[f"beam{beam}"] = {"error": r["error"]}; continue
            m = metrics(s["reference"], r["text"], s["lang"])
            row[f"beam{beam}"] = {"text": r["text"], **m, "audio_sec": round(r["audio_sec"], 2), "decode_sec": round(r["decode_sec"], 3),
                                  "rtf": round(r["rtf"], 4), "speed": round(r["speed"], 1), "load_sec": round(r["load_sec"], 3),
                                  "hyp_words": r["words"], "session_words": r.get("session_words")}
            if beam == beams[0] and r.get("session_text") is not None:  # what a live recording shows before a final pass
                row["stream"] = {"text": r["session_text"], **metrics(s["reference"], r["session_text"], s["lang"]), "session_sec": round(r.get("session_sec", 0), 3)}
        results.append(row)
        b1 = row.get(f"beam{beams[0]}", {})
        print(f"{s['id']:<28} {s['lang']} WER {b1.get('wer', float('nan')):.3f} CER {b1.get('cer', float('nan')):.3f} speed {b1.get('speed', 0):>6.1f}x  auto={row.get('auto_lang')} {'ok' if row.get('auto_correct_lang') else 'WRONG'}", file=sys.stderr)
    # aggregates
    def agg(rows, beam):
        rw = sum(r[beam]["ref_words"] for r in rows if "wer" in r.get(beam, {}))
        rc = sum(len(normalise(r["reference"], r["lang"])) for r in rows if "wer" in r.get(beam, {}))
        ew = sum(r[beam]["wer"] * r[beam]["ref_words"] for r in rows if "wer" in r.get(beam, {}))
        ec = sum(r[beam]["cer"] * len(normalise(r["reference"], r["lang"])) for r in rows if "wer" in r.get(beam, {}))
        aud = sum(r[beam]["audio_sec"] for r in rows if "audio_sec" in r.get(beam, {})); dec = sum(r[beam]["decode_sec"] for r in rows if "decode_sec" in r.get(beam, {}))
        n = len([r for r in rows if "wer" in r.get(beam, {})])
        return {"n": n, "wer": ew / rw if rw else None, "cer": ec / rc if rc else None, "rtf": dec / aud if aud and dec else None, "speed": aud / dec if dec else None} if n else {}
    keys = [f"beam{b}" for b in beams] + ["stream"]
    summary = {"all": {k: agg(results, k) for k in keys}}
    for key in sorted({r["lang"] for r in results}):
        summary[f"lang:{key}"] = {k: agg([r for r in results if r["lang"] == key], k) for k in keys}
    for key in sorted({r["group"] for r in results if r["group"]}):
        summary[f"group:{key}"] = {k: agg([r for r in results if r["group"] == key], k) for k in keys}
    # the most frequent word errors (reference word → recognised word, or → nothing when dropped) per language
    for key in sorted({r["lang"] for r in results}):
        counts = {}
        for r in results:
            if r["lang"] == key and "text" in r.get(f"beam{beams[0]}", {}):
                rn, hn = normalise(r["reference"], key).split(), normalise(r[f"beam{beams[0]}"]["text"], key).split()
                for ref_w, hyp_w in align(rn, hn):
                    counts[(ref_w, hyp_w)] = counts.get((ref_w, hyp_w), 0) + 1
        top = sorted(counts.items(), key=lambda kv: -kv[1])
        summary[f"errors:{key}"] = {"substituted_or_dropped_words": sum(counts.values()), "distinct": len(counts),
                                    "top": [{"reference": a, "recognised": b, "count": c} for (a, b), c in top[:25] if c > 1]}
    if not a.no_auto:
        ok = [r for r in results if r.get("auto_correct_lang") is not None]
        summary["lid_accuracy"] = {"n": len(ok), "correct": sum(1 for r in ok if r["auto_correct_lang"])}
    doc = {"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "engine": "tinyasr c2e03f2 via talky-core (bench example)", "samples": len(results), "summary": summary, "results": results}
    if a.out:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True); json.dump(doc, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1); print("wrote", a.out)
    if a.md:
        L = []
        L.append("| # | id | lang | group | ref words | WER | CER | speed (×) | auto-detect |"); L.append("|---|---|---|---|---|---|---|---|---|")
        for i, r in enumerate(results, 1):
            b = r.get(f"beam{beams[0]}", {})
            auto = "—" if r.get("auto_correct_lang") is None else ("✓ " + str(r.get("auto_lang")) if r["auto_correct_lang"] else "✗ " + str(r.get("auto_lang")))
            L.append(f"| {i} | {r['id']} | {r['lang']} | {r['group']} | {b.get('ref_words', '')} | {b.get('wer', float('nan')):.3f} | {b.get('cer', float('nan')):.3f} | {b.get('speed', 0):.1f} | {auto} |")
        L.append("")
        for k, v in summary.items():
            if k == "lid_accuracy":
                L.append(f"- **Language auto-detection**: {v['correct']} / {v['n']} clips assigned the right language"); continue
            if k.startswith("beam"): continue
            if k.startswith("errors:"):
                L.append(f"- **Recurring word errors ({k[7:]})**: {v['substituted_or_dropped_words']} substituted or dropped words, {v['distinct']} distinct; "
                         + ", ".join(f"{e['reference']} → {e['recognised'] or '∅'} ({e['count']}×)" for e in v["top"][:10]))
                continue
            for bk, s in v.items():
                if not s:
                    continue
                timing = f", RTF {s['rtf']:.4f} ({s['speed']:.1f}× real time)" if s.get("rtf") is not None else ""
                L.append(f"- **{k} {bk}**: WER {s['wer']:.3f}, CER {s['cer']:.3f}{timing}, n = {s['n']}  (stream = the live transcript before a final pass)")
        open(a.md, "w", encoding="utf-8").write("\n".join(L) + "\n"); print("wrote", a.md)


if __name__ == "__main__":
    main()
