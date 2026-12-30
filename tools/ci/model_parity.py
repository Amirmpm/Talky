#!/usr/bin/env python3
"""Model byte parity: HuggingFace vs GitHub Pages.

Talky downloads its model files from
``https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/<file>``
first and falls back to ``https://dkaraush.github.io/tinyasr/models/<file>``
(the official TinyASR demo's source).  This script downloads every file from
both hosts, records size and sha256, and states for each file whether the two
hosts serve byte-identical content.

It never guesses: if a host cannot be fetched after the retries, the report
says so explicitly and the ``identical`` field is ``null`` (unknown).

Standard library only (hashlib, urllib).  Output:

* JSON report (``--out-json``)
* Markdown table (``--out-md``): file, source, size, sha256, identical?

Exit status: 0 = all files identical, 1 = at least one file differs,
2 = at least one file could not be verified (download failed).

Run locally against GitHub Pages only (the sandbox cannot reach HF)::

    python3 tools/ci/model_parity.py --sources github_pages
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request

HF_BASE = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/"
GH_BASE = "https://dkaraush.github.io/tinyasr/models/"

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
                sys.stderr.write("    ok  size=%s sha256=%s\n" % (format(size, ","), digest))
            else:
                rec.update(status="error", error=res["error"], attempts=res["attempts"])
                sys.stderr.write("    FAILED after %d attempt(s): %s\n" % (res["attempts"], res["error"]))
            entry[src] = rec
        # A verdict is possible only when both hosts were requested and both succeeded.
        if all(entry.get(s, {}).get("status") == "ok" for s in SOURCES):
            a, b = entry["huggingface"], entry["github_pages"]
            entry["identical"] = a["size"] == b["size"] and a["sha256"] == b["sha256"]
        else:
            entry["identical"] = None
        results.append(entry)
    return results


def verdict(entry):
    if entry["identical"] is True:
        return "yes"
    if entry["identical"] is False:
        return "NO - hosts differ"
    reasons = []
    for src in SOURCES:
        rec = entry.get(src)
        if rec is None:
            reasons.append("%s not requested" % src)
        elif rec["status"] != "ok":
            reasons.append("%s failed: %s" % (src, rec["error"]))
    return "UNKNOWN (%s)" % "; ".join(reasons)


def write_json(path, report):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")


def write_md(path, report):
    s = report["summary"]
    runner_bits = [os.environ.get(k) for k in ("RUNNER_OS", "RUNNER_ARCH", "ImageVersion")]
    runner = " ".join(b for b in runner_bits if b) or "local machine"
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
    L.append("")
    L.append("## Summary")
    L.append("")
    L.append("| Files checked | Identical | Different | Unknown (download failed) |")
    L.append("|---|---|---|---|")
    L.append("| %d | %d | %d | %d |" % (s["files"], s["identical"], s["different"], s["unknown"]))
    L.append("")
    if s["different"] == 0 and s["unknown"] == 0:
        L.append("**Result: all %d files are byte-identical on both hosts.**" % s["files"])
    elif s["unknown"] == 0:
        L.append("**Result: %d of %d files DIFFER between the hosts - see the table below.**" % (s["different"], s["files"]))
    else:
        L.append(
            "**Result: parity could not be fully verified.** %d file(s) identical, %d different, "
            "%d could not be verified because a download failed permanently (see the table). "
            "No value is guessed for a failed download." % (s["identical"], s["different"], s["unknown"])
        )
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
            if rec is None:
                L.append("| `%s` | %s | not requested | - | %s |" % (e["file"], label, v))
            elif rec["status"] == "ok":
                L.append("| `%s` | %s | %s | `%s` | %s |" % (e["file"], label, format(rec["size"], ","), rec["sha256"], v))
            else:
                L.append("| `%s` | %s | download failed: %s | - | %s |" % (e["file"], label, rec["error"].replace("|", "/"), v))
    L.append("")
    L.append("## Notes")
    L.append("")
    L.append("- `en-fa.tzf.gz` exists upstream but is not in the official demo's model list; it is hashed anyway.")
    L.append("- Each download uses up to %d attempts with linear backoff (%d s x attempt)." % (report["retry"]["attempts"], report["retry"]["backoff_sec"]))
    L.append("- For HuggingFace LFS files the `ETag`/linked etag (recorded in the JSON as `etag`/`linked_etag`) is the sha256 of the file and can be cross-checked against the computed digest.")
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
    a = p.parse_args(argv)

    tmpdir = tempfile.mkdtemp(prefix="model-parity-")
    try:
        results = build_report(a.sources, a.attempts, a.backoff, a.timeout, tmpdir)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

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
        "summary": summary,
        "results": results,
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
