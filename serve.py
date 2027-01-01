#!/usr/bin/env python3
"""Tiny static server for Talky with the headers Cloudflare Pages sends from _headers (cross-origin isolation
for the app under /app/, the Content-Security-Policy, …), so the site can be tested the way it is deployed.

Usage:
  python3 serve.py [port] [--spa]

--spa : also replicate the Cloudflare Pages SPA fallback: any missing file under /models/ (the app asks for
        /app/models/…) is answered with the root index.html and HTTP 200 (the exact production trap the model
        downloader must survive).
--no-csp : leave out the Content-Security-Policy (tests/web/t_models.py asks a model source on another http
        origin, which the policy of the deployed site does not allow).
"""
import http.server, socketserver, os, sys, functools

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 8766
SPA = "--spa" in sys.argv
NO_CSP = "--no-csp" in sys.argv


def load_headers(path):
    """The rules of a Cloudflare Pages _headers file: a path line, then indented "Name: value" lines.
    Returns [(path, [(name, value), …]), …]."""
    rules = []
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            rules.append((line.strip(), []))
        elif rules:
            name, _, value = line.strip().partition(":")
            rules[-1][1].append((name.strip(), value.strip()))
    return rules


def headers_for(rules, request_path):
    """Every header of every rule that matches the path: "/*" and "/dir/*" match a prefix, anything else
    must be equal (what Cloudflare Pages does, minus the placeholders this file does not use)."""
    out = []
    for rule_path, headers in rules:
        if rule_path.endswith("/*"):
            if request_path.startswith(rule_path[:-1]) or request_path == rule_path[:-2]:
                out.extend(headers)
        elif request_path == rule_path:
            out.extend(headers)
    return out


HEADERS_FILE = os.path.join(ROOT, "_headers")
RULES = []          # read from _headers for every request, so that an edit is seen at once
RULES_MTIME = None


def current_rules():
    global RULES, RULES_MTIME
    try:
        mtime = os.stat(HEADERS_FILE).st_mtime_ns
        if mtime != RULES_MTIME:
            RULES_MTIME = mtime
            RULES = load_headers(HEADERS_FILE)
    except OSError:
        RULES = []
    return RULES


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def translate_path(self, path):
        p = super().translate_path(path)
        if SPA and "/models/" in path and not os.path.exists(p):
            return os.path.join(ROOT, "index.html")  # CF Pages SPA fallback: the root index.html, status 200
        return p

    def send_head(self):
        # for the SPA fallback path, force a 200 like Cloudflare Pages does
        if SPA:
            import urllib.parse
            path = self.translate_path(self.path.split("?")[0])
            if path.endswith("index.html") and "/models/" in self.path:
                try:
                    f = open(path, "rb")
                except OSError:
                    self.send_error(404)
                    return None
                self.send_response(200)
                self.send_header("Content-type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
                self.end_headers()
                return f
        return super().send_head()

    def end_headers(self):
        # what the deployed site sends (from _headers); Cache-Control stays the server's own "no-store" so
        # that every test sees the files as they are on disk
        sent = headers_for(current_rules(), self.path.split("?")[0])
        if not sent:
            sent = [("Cross-Origin-Opener-Policy", "same-origin"), ("Cross-Origin-Embedder-Policy", "require-corp"),
                    ("Cross-Origin-Resource-Policy", "cross-origin")]
        for name, value in sent:
            if name.lower() != "cache-control" and not (NO_CSP and name.lower() == "content-security-policy"):
                self.send_header(name, value)
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        pass


socketserver.ThreadingTCPServer.allow_reuse_address = True
with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), functools.partial(Handler)) as httpd:
    print(f"serving {ROOT} at http://127.0.0.1:{PORT}  (headers from _headers: {len(RULES)} rules{' + SPA fallback' if SPA else ''})")
    httpd.serve_forever()
