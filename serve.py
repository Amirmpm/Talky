#!/usr/bin/env python3
"""Tiny static server for Talky with real COOP/COEP headers (like Cloudflare Pages' _headers),
so the multi-threaded wasm path can be tested the way it actually deploys.

Usage:
  python3 serve.py [port] [--spa]

--spa : also replicate the Cloudflare Pages SPA fallback: any missing file under /models/
        is answered with index.html and HTTP 200 (the exact production trap the model
        downloader must survive).
"""
import http.server, socketserver, os, sys, functools

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 8766
SPA = "--spa" in sys.argv


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def translate_path(self, path):
        p = super().translate_path(path)
        if SPA and "/models/" in path and not os.path.exists(p):
            return os.path.join(ROOT, "index.html")  # CF Pages SPA fallback: index.html, status 200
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
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        pass


socketserver.ThreadingTCPServer.allow_reuse_address = True
with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), functools.partial(Handler)) as httpd:
    print(f"serving {ROOT} at http://127.0.0.1:{PORT}  (COI headers{' + SPA fallback' if SPA else ''})")
    httpd.serve_forever()
