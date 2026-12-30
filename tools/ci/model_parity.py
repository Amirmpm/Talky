#!/usr/bin/env python3
"""Model byte parity: HuggingFace vs GitHub Pages.

Talky downloads its model files from
``https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/<file>``
first and falls back to ``https://dkaraush.github.io/tinyasr/models/<file>``
(the official TinyASR demo's source).  This script downloads every file from
both hosts, records size and sha256 (of the .gz file and of the decompressed
model inside it) and states for each file whether the two hosts serve
byte-identical content.

It never guesses: if a host cannot be fetched after the retries, the report
says so explicitly and the ``identical`` field is ``null`` (unknown).

Optional ``--hf-api-json FILE``: Hugging Face's REST API
(``/api/models/<repo>/tree/main/models``) publishes, for every LFS file, its
size and sha256 (``lfs.oid``).  When the HF download itself cannot run (the
development sandbox gets HTTP 429 from huggingface.co) the script adds a
clearly labelled *metadata comparison* between those API values and the
hashes computed for the other host.  This is not a byte-level download.

Standard library only (hashlib, gzip, urllib).  Output:

* JSON report (``--out-json``)
* Markdown table (``--out-md``): file, source, size, sha256, identical?

Exit status: 0 = all files identical, 1 = at least one file differs,
2 = at least one file could not be verified (download failed).

Run locally against GitHub Pages only (the sandbox cannot reach HF)::

    python3 tools/ci/model_parity.py --sources github_pages \
        --hf-api-json test-results/model-parity.hf-api.json
"""

import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.request

HF_BASE = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/"
GH_BASE = "https://dkaraush.github.io/tinyasr/models/"
HF_API_TREE = "https://huggingface.co/api/models/TelegramMessenger/TinyASR/tree/main/models"

SOURCES = {
    "huggingface": HF_BASE,
    "github_pages": GH_BASE,
}

# The five files Talky / the official demo use, plus the extra pack that exists
# upstream but is not in the demo's list (still hashed).
FILES = [
    "fa.tzf.gz",
    "en-ru-uk.tzf.gz",
    "tinylid.bin.gz",
    "silero_vad.onnx.gz",
    "tinypar.tpar.gz",
    "en-fa.tzf.gz",
]

USER_AGENT = "Talky-model-parity/1.0 (+https://github.com/Amirmpm/Talky)"
CHUNK = 1 << 20
# HTTP status codes worth retrying (transient).  Everything else is permanent.
RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


def sha256_file(path):
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return size, h.hexdigest()


def gzip_details(path):
    """Parse the gzip header and hash the decompressed payload."""
    with open(path, "rb") as f:
        head = f.read(1 << 16)
    if len(head) < 10 or head[:2] != b"\x1f\x8b":
        return {"is_gzip": False}
    flg = head[3]
    mtime = struct.unpack("<I", head[4:8])[0]
    xfl, os_byte = head[8], head[9]
    pos = 10
    fname = comment = None
    try:
        if flg & 4:
            xlen = struct.unpack("<H", head[pos : pos + 2])[0]
            pos += 2 + xlen
        if flg & 8:
            end = head.index(b"\x00", pos)
            fname = head[pos:end].decode("latin-1")
            pos = end + 1
        if flg & 16:
            end = head.index(b"\x00", pos)
            comment = head[pos:end].decode("latin-1")
            pos = end + 1
    except ValueError:
        pass
    h = hashlib.sha256()
    size = 0
    with gzip.open(path, "rb") as g:
        while True:
            chunk = g.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return {
        "is_gzip": True,
        "gzip_flags": flg,
        "gzip_mtime": dt.datetime.fromtimestamp(mtime, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if mtime else None,
        "gzip_xfl": xfl,
        "gzip_os_byte": os_byte,
        "gzip_fname": fname,
        "gzip_fname_bytes": (len(fname) + 1) if fname is not None else 0,
        "gzip_comment": comment,
        "gzip_header_len": pos,
        "decompressed_size": size,
        "decompressed_sha256": h.hexdigest(),
    }


def fetch(url, dest, attempts, backoff, timeout):
    """Stream ``url`` to ``dest``, retrying transient failures.

    Returns a dict with ``status`` = "ok" or "error".  Permanent failures
    (e.g. HTTP 404) are not retried.
    """
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.status
                ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                etag = resp.headers.get("ETag")
                linked_etag = resp.headers.get("X-Linked-Etag") or resp.headers.get("X-Linked-ETag")
                final_url = resp.geturl()
                size = 0
                with open(dest, "wb") as out:
                    while True:
                        chunk = resp.read(CHUNK)
                        if not chunk:
                            break
                        out.write(chunk)
                        size += len(chunk)
            if status != 200:
                raise urllib.error.HTTPError(url, status, "unexpected status", None, None)
            if ctype == "text/html":
                # A page (SPA fallback / login / error page) instead of a model file.
                return {
                    "status": "error",
                    "error": "host returned text/html, not a model file (SPA fallback or error page)",
                    "attempts": attempt,
                }
            return {
                "status": "ok",
                "size": size,
                "content_type": ctype,
                "etag": etag,
                "linked_etag": linked_etag,
                "final_url": final_url,
                "attempts": attempt,
            }
        except urllib.error.HTTPError as e:
            last_error = "HTTP %s %s" % (e.code, e.reason)
            if e.code not in RETRYABLE_STATUS:
                return {"status": "error", "error": last_error, "attempts": attempt}
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            last_error = "%s: %s" % (type(e).__name__, e)
        if attempt < attempts:
            wait = backoff * attempt
            sys.stderr.write("    attempt %d/%d failed (%s); retrying in %ds\n" % (attempt, attempts, last_error, wait))
            time.sleep(wait)
    return {"status": "error", "error": last_error or "unknown error", "attempts": attempts}


def load_hf_api(path):
    """Accept either the raw HF tree API response or the wrapped evidence file used in this repo."""
    if not path:
        return None
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    out = {}
    if isinstance(d, list):  # raw API response
        for e in d:
            if e.get("type") == "file" and e.get("lfs"):
                out[os.path.basename(e["path"])] = {"size": e["size"], "sha256": e["lfs"].get("oid"), "git_oid": e.get("oid")}
        meta = {"_about": ["raw HF tree API response"], "api_url": HF_API_TREE}
    else:
        files = d.get("files", {})
        for k, v in files.items():
            out[k] = {"size": v.get("size"), "sha256": v.get("lfs_oid_sha256"), "git_oid": v.get("git_oid")}
        meta = {k: v for k, v in d.items() if k != "files"}
    return {"meta": meta, "files": out}


def build_report(sources, attempts, backoff, timeout, tmpdir):
    results = []
    for name in FILES:
        entry = {"file": name}
        for src in sources:
            url = SOURCES[src] + name
            dest = os.path.join(tmpdir, "%s__%s" % (src, name))
            sys.stderr.write("[%s] %s <- %s\n" % (name, src, url))
            res = fetch(url, dest, attempts, backoff, timeout)
            rec = {"url": url}
            if res["status"] == "ok":
                size, digest = sha256_file(dest)
                rec.update(
                    status="ok",
                    size=size,
                    sha256=digest,
                    content_type=res["content_type"],
                    etag=res["etag"],
                    linked_etag=res["linked_etag"],
                    final_url=res["final_url"],
                    attempts=res["attempts"],
                )
                if name.endswith(".gz"):
                    rec.update(gzip_details(dest))
                sys.stderr.write("    ok  size=%s sha256=%s\n" % (format(size, ","), digest))
            else:
                rec.update(status="error", error=res["error"], attempts=res["attempts"])
                sys.stderr.write("    FAILED after %d attempt(s): %s\n" % (res["attempts"], res["error"]))
            entry[src] = rec
        # A byte-level verdict is possible only when both hosts were requested and both succeeded.
        if all(entry.get(s, {}).get("status") == "ok" for s in SOURCES):
            a, b = entry["huggingface"], entry["github_pages"]
            entry["identical"] = a["size"] == b["size"] and a["sha256"] == b["sha256"]
            entry["decompressed_identical"] = (
                a.get("decompressed_sha256") == b.get("decompressed_sha256") and a.get("decompressed_size") == b.get("decompressed_size")
                if a.get("is_gzip") and b.get("is_gzip")
                else None
            )
        else:
            entry["identical"] = None
            entry["decompressed_identical"] = None
        results.append(entry)
    return results


def add_hf_api_comparison(results, hf_api):
    """Attach the HF LFS metadata (API) and a labelled metadata comparison to each entry."""
    if not hf_api:
        return
    for e in results:
        api = hf_api["files"].get(e["file"])
        e["huggingface_lfs_metadata"] = api
        gh = e.get("github_pages")
        if api and gh and gh.get("status") == "ok":
            e["hf_api_metadata_matches_github_pages"] = api["size"] == gh["size"] and api["sha256"] == gh["sha256"]
            e["hf_api_minus_github_pages_size"] = api["size"] - gh["size"] if api.get("size") is not None else None
        else:
            e["hf_api_metadata_matches_github_pages"] = None


def verdict(entry):
    if entry["identical"] is True:
        return "yes"
    if entry["identical"] is False:
        extra = ""
        if entry.get("decompressed_identical") is True:
            extra = " (decompressed model identical)"
        elif entry.get("decompressed_identical") is False:
            extra = " (decompressed model DIFFERS too)"
        return "NO - the .gz files differ" + extra
    reasons = []
    for src in SOURCES:
        rec = entry.get(src)
        if rec is None:
            reasons.append("%s not requested" % src)
        elif rec["status"] != "ok":
            reasons.append("%s download failed: %s" % (src, rec["error"]))
    v = "UNKNOWN for the bytes (%s)" % "; ".join(reasons)
    m = entry.get("hf_api_metadata_matches_github_pages")
    if m is False:
        v += "; HF LFS metadata (size, sha256) DIFFERS from GitHub Pages"
    elif m is True:
        v += "; HF LFS metadata (size, sha256) matches GitHub Pages"
    return v


def write_json(path, report):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")


def write_md(path, report):
    s = report["summary"]
    runner_bits = [os.environ.get(k) for k in ("RUNNER_OS", "RUNNER_ARCH", "ImageVersion")]
    runner = " ".join(b for b in runner_bits if b) or "local machine (development sandbox)"
    L = []
    L.append("# Talky - model byte parity: HuggingFace vs GitHub Pages")
    L.append("")
    L.append("Generated by `tools/ci/model_parity.py` (workflow `.github/workflows/model-parity.yml`) on %s." % report["generated_at"])
    L.append("")
    L.append("Talky downloads model files from HuggingFace first and falls back to the")
    L.append("GitHub Pages mirror of the official TinyASR demo. This report shows, per file,")
    L.append("whether both hosts serve byte-identical content (sha256 of the downloaded bytes).")
    L.append("")
    L.append("- HuggingFace: `%s`" % report["sources"]["huggingface"])
    L.append("- GitHub Pages: `%s`" % report["sources"]["github_pages"])
    gh = report.get("github")
    if gh:
        L.append("- Workflow run: %s (run id %s, attempt %s, commit `%s`)" % (gh.get("run_url") or "n/a", gh.get("run_id"), gh.get("run_attempt"), (gh.get("sha") or "")[:12]))
    L.append("- Runner: %s" % runner)
    L.append("- Sources downloaded in this run: %s" % ", ".join(report["sources_checked"]))
    if report.get("hf_api_metadata"):
        meta = report["hf_api_metadata"]
        L.append("- HuggingFace LFS metadata (REST API `%s`, not a download) was supplied with `--hf-api-json` and is compared separately below." % meta.get("api_url", HF_API_TREE))
    L.append("")
    L.append("## Summary")
    L.append("")
    L.append("| Files checked | Identical bytes | Different bytes | Unknown (a download failed) |")
    L.append("|---|---|---|---|")
    L.append("| %d | %d | %d | %d |" % (s["files"], s["identical"], s["different"], s["unknown"]))
    L.append("")
    if s["different"] == 0 and s["unknown"] == 0:
        L.append("**Result: all %d files are byte-identical on both hosts.**" % s["files"])
    elif s["unknown"] == 0:
        L.append("**Result: %d of %d files DIFFER between the hosts - see the table below.**" % (s["different"], s["files"]))
    else:
        L.append(
            "**Result: byte-level parity could not be verified in this run.** %d file(s) identical, %d different, "
            "%d could not be verified because a download failed (%s). No value is guessed for a failed download."
            % (s["identical"], s["different"], s["unknown"], report.get("unknown_reason") or "see the table")
        )
        m = report.get("hf_api_metadata")
        if m:
            L.append("")
            L.append("Interim metadata comparison with the Hugging Face LFS metadata (API): **%d match**, **%d differ** (see the last table)." % (m["match"], m["differ"]))
    L.append("")
    L.append("## Per-file results")
    L.append("")
    L.append("| File | Source | Size (bytes) | sha256 | Identical? |")
    L.append("|---|---|---|---|---|")
    for e in report["results"]:
        v = verdict(e)
        for src in ("huggingface", "github_pages"):
            label = "HuggingFace" if src == "huggingface" else "GitHub Pages"
            rec = e.get(src)
            if rec is None or rec["status"] != "ok":
                what = "not requested" if rec is None else "download failed: %s" % rec["error"].replace("|", "/")
                L.append("| `%s` | %s | %s | - | %s |" % (e["file"], label, what, v))
            else:
                L.append("| `%s` | %s | %s | `%s` | %s |" % (e["file"], label, format(rec["size"], ","), rec["sha256"], v))
    L.append("")
    L.append("## gzip container details (downloaded files)")
    L.append("")
    L.append("Two .gz files can differ only in their gzip header (for example the stored original file name) while the model inside is the same. "
             "`decompressed sha256` is the sha256 of the model file after gunzip.")
    L.append("")
    L.append("| File | Source | gzip header: stored name / mtime | Decompressed size | Decompressed sha256 |")
    L.append("|---|---|---|---|---|")
    for e in report["results"]:
        for src in ("huggingface", "github_pages"):
            rec = e.get(src)
            label = "HuggingFace" if src == "huggingface" else "GitHub Pages"
            if rec and rec["status"] == "ok" and rec.get("is_gzip"):
                L.append(
                    "| `%s` | %s | `%s` / %s | %s | `%s` |"
                    % (e["file"], label, rec.get("gzip_fname") or "(none)", rec.get("gzip_mtime") or "-", format(rec["decompressed_size"], ","), rec["decompressed_sha256"])
                )
    L.append("")
    if report.get("hf_api_metadata"):
        L.append("## Interim comparison: Hugging Face LFS metadata (REST API) vs GitHub Pages")
        L.append("")
        L.append("The Hugging Face API reports for every LFS file its size and sha256 (`lfs.oid`). These values are **metadata published by Hugging Face**, obtained "
                 "through an HTTP relay because huggingface.co answers HTTP 429 to the development sandbox; they are not a byte-level download. "
                 "`size difference` is `HF size - GitHub Pages size`.")
        L.append("")
        L.append("| File | HF LFS size | HF LFS sha256 (oid) | GitHub Pages size | GitHub Pages sha256 | Metadata match? | Size difference |")
        L.append("|---|---|---|---|---|---|---|")
        for e in report["results"]:
            api = e.get("huggingface_lfs_metadata")
            gh = e.get("github_pages", {})
            if api and gh.get("status") == "ok":
                L.append(
                    "| `%s` | %s | `%s` | %s | `%s` | %s | %+d |"
                    % (
                        e["file"],
                        format(api["size"], ","),
                        api["sha256"],
                        format(gh["size"], ","),
                        gh["sha256"],
                        {True: "yes", False: "**NO**", None: "-"}[e.get("hf_api_metadata_matches_github_pages")],
                        e.get("hf_api_minus_github_pages_size") or 0,
                    )
                )
            elif api:
                L.append("| `%s` | %s | `%s` | not downloaded | - | - | - |" % (e["file"], format(api["size"], ","), api["sha256"]))
        L.append("")
    L.append("## Notes")
    L.append("")
    L.append("- `en-fa.tzf.gz` exists upstream but is not in the official demo's model list; it is hashed anyway.")
    L.append("- Each download uses up to %d attempts with linear backoff (%d s x attempt)." % (report["retry"]["attempts"], report["retry"]["backoff_sec"]))
    L.append("- For Hugging Face LFS files the `ETag`/linked etag (recorded in the JSON as `etag`/`linked_etag`) is the sha256 of the file and can be cross-checked against the computed digest.")
    L.append("- Machine-readable version: `test-results/model-parity.json`.")
    L.append("")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sources", nargs="+", choices=sorted(SOURCES), default=["huggingface", "github_pages"])
    p.add_argument("--out-json", default="test-results/model-parity.json")
    p.add_argument("--out-md", default="docs/engineering/MODEL_PARITY.md")
    p.add_argument("--attempts", type=int, default=6, help="download attempts per file and host")
    p.add_argument("--backoff", type=int, default=15, help="backoff in seconds, multiplied by the attempt number")
    p.add_argument("--timeout", type=int, default=600, help="socket timeout per read, seconds")
    p.add_argument("--hf-api-json", default=None, help="HF tree API response (or test-results/model-parity.hf-api.json) for a labelled metadata comparison")
    p.add_argument("--unknown-reason", default=None, help="free-text explanation recorded when a download could not run (e.g. why CI was not used)")
    a = p.parse_args(argv)

    tmpdir = tempfile.mkdtemp(prefix="model-parity-")
    try:
        results = build_report(a.sources, a.attempts, a.backoff, a.timeout, tmpdir)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    hf_api = load_hf_api(a.hf_api_json)
    add_hf_api_comparison(results, hf_api)

    summary = {
        "files": len(results),
        "identical": sum(1 for r in results if r["identical"] is True),
        "different": sum(1 for r in results if r["identical"] is False),
        "unknown": sum(1 for r in results if r["identical"] is None),
    }
    report = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": SOURCES,
        "sources_checked": a.sources,
        "retry": {"attempts": a.attempts, "backoff_sec": a.backoff, "timeout_sec": a.timeout},
        "unknown_reason": a.unknown_reason,
        "summary": summary,
    }
    if hf_api:
        ms = [r.get("hf_api_metadata_matches_github_pages") for r in results]
        report["hf_api_metadata"] = {
            "api_url": hf_api["meta"].get("api_url", HF_API_TREE),
            "note": "Hugging Face LFS metadata (REST API), not a byte-level download",
            "match": sum(1 for m in ms if m is True),
            "differ": sum(1 for m in ms if m is False),
            "unavailable": sum(1 for m in ms if m is None),
            "about": hf_api["meta"].get("_about"),
        }
    if os.environ.get("GITHUB_RUN_ID"):
        report["github"] = {
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
            "run_url": "%s/%s/actions/runs/%s" % (os.environ["GITHUB_SERVER_URL"], os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]),
            "ref": os.environ.get("GITHUB_REF"),
            "sha": os.environ.get("GITHUB_SHA"),
            "workflow": os.environ.get("GITHUB_WORKFLOW"),
        }
    report["results"] = results
    write_json(a.out_json, report)
    write_md(a.out_md, report)
    print("summary: %d files, %d identical, %d different, %d unknown" % (summary["files"], summary["identical"], summary["different"], summary["unknown"]))
    for r in results:
        print("  %-20s %s" % (r["file"], verdict(r)))
    if summary["different"]:
        return 1
    if summary["unknown"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
