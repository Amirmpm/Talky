#!/usr/bin/env python3
"""Stamps a new build of the web app (the browser app under app/): the same build id goes into version.json and into the page's
<meta name="talky-build">. A visitor's page compares the two (version.json is never cached) and offers
the update when they differ — so run this whenever the site's files change, before committing.

    python3 tools/new_build.py [--version 1.0.1]
"""
import datetime
import json
import pathlib
import re
import sys

root = pathlib.Path(__file__).resolve().parent.parent
stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
version = None
if "--version" in sys.argv:
    version = sys.argv[sys.argv.index("--version") + 1]

page = root / "app" / "index.html"
text = page.read_text(encoding="utf-8")
page.write_text(re.sub(r'name="talky-build" content="[^"]*"', f'name="talky-build" content="{stamp}"', text, count=1), encoding="utf-8")
info_path = root / "app" / "version.json"
info = json.loads(info_path.read_text(encoding="utf-8"))
info["build"] = stamp
if version:
    info["version"] = version
    page.write_text(re.sub(r'name="talky-version" content="[^"]*"', f'name="talky-version" content="{version}"', page.read_text(encoding="utf-8"), count=1), encoding="utf-8")
info_path.write_text(json.dumps(info) + "\n", encoding="utf-8")
print(f"build {stamp} (version {info['version']}) written to app/index.html and app/version.json")
