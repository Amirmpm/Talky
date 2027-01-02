#!/usr/bin/env python3
"""The download page at the site root (headless Chromium against a local server started with serve.py).

    python3 tests/web/t_landing.py [http://127.0.0.1:8766/]

Checked: no console or page errors in fa, en and ru; light and dark theme; the primary download control
for each detected operating system (Windows, macOS, Linux, Android, iOS, iPad, unknown); the installer
links taken from the release's downloads.json (mocked with route interception), a platform missing from
it shown as "coming soon", the same facts from the GitHub API when the file cannot be read, and the
fallback to the release page when neither can be read; the page without its script; the service worker
cleanup (/sw.js removes the old worker, its caches and reloads the page once); the Content-Security-Policy
of _headers allows the page's inline script (its SHA-256); no request to another server; the browser app
under /web/ is not advertised (noindex, absent from sitemap.xml and llms.txt).
"""
import base64
import hashlib
import json
import os
import pathlib
import re
import sys
import urllib.request

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8766/"
ORIGIN = re.match(r"https?://[^/]+", BASE).group(0)
ROOT = pathlib.Path(__file__).resolve().parent.parent.parent  # the repository
RELEASES_PAGE = "https://github.com/Amirmpm/Talky/releases/latest"
API = "https://api.github.com/repos/Amirmpm/Talky/releases/latest"
# the only requests that leave the server of the page: the release file and, when it cannot be read, the GitHub API
EXTERNAL_OK = ("https://github.com/Amirmpm/Talky/releases/latest/download/downloads.json", API, ORIGIN + "/downloads.json")  # the site's own copy, absent until a release is published
GH = "https://github.com/Amirmpm/Talky/releases/download/v1.2.0/"
FILE = {  # what the release workflow publishes as downloads.json (Linux and Windows released, macOS not yet)
    "version": "1.2.0", "pub_date": "2027-01-02T00:00:00Z",
    "platforms": {
        "windows-x86_64": {"url": GH + "Talky_1.2.0_x64-setup.exe", "name": "Talky_1.2.0_x64-setup.exe", "size": 6000000},
        "linux-x86_64": {
            "deb": {"url": GH + "Talky_1.2.0_amd64.deb", "name": "Talky_1.2.0_amd64.deb", "size": 7964410},
            "appimage": {"url": GH + "Talky_1.2.0_amd64.AppImage", "name": "Talky_1.2.0_amd64.AppImage", "size": 86264312},
        },
    },
}
FILE_MAC = json.loads(json.dumps(FILE))
FILE_MAC["platforms"]["macos-universal"] = {"dmg": {"url": GH + "Talky_1.2.0_universal.dmg", "name": "Talky_1.2.0_universal.dmg", "size": 0}}
API_RELEASE = {  # what the GitHub API answers for the newest release (the files of v1.1.1)
    "tag_name": "v1.1.1", "published_at": "2027-01-01T15:21:36Z",
    "assets": [
        {"name": "latest.json", "size": 695, "browser_download_url": GH + "latest.json"},
        {"name": "Talky_1.1.1_x64-setup.exe", "size": 5994996, "browser_download_url": GH + "Talky_1.1.1_x64-setup.exe"},
        {"name": "Talky_1.1.1_x64-setup.exe.sig", "size": 432, "browser_download_url": GH + "Talky_1.1.1_x64-setup.exe.sig"},
        {"name": "Talky_1.1.1_amd64.deb", "size": 7964410, "browser_download_url": GH + "Talky_1.1.1_amd64.deb"},
        {"name": "Talky_1.1.1_amd64.AppImage", "size": 86264312, "browser_download_url": GH + "Talky_1.1.1_amd64.AppImage"},
    ],
}
SYSTEMS = {  # what a browser on each system reports: userAgentData.platform, navigator.platform, the user-agent string
    "windows": ("Windows", "Win32", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
    "macos": ("macOS", "MacIntel", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"),
    "linux": ("Linux", "Linux x86_64", "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
    "android": ("Android", "Linux armv8l", "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"),
    "ios": (None, "iPhone", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"),
}
results = []
external = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""), flush=True)


def mock_system(ctx, uad, platform, ua, max_touch_points=None):
    """A browser on another system: the three places the page looks at (None = the property is not there)."""
    ctx.add_init_script(f"""
      (() => {{
        const define = (name, value) => Object.defineProperty(Navigator.prototype, name, {{ get: () => value, configurable: true }});
        define('userAgentData', {json.dumps({'platform': uad} if uad else None)});
        define('platform', {json.dumps(platform)});
        define('userAgent', {json.dumps(ua)});
        {f"define('maxTouchPoints', {max_touch_points});" if max_touch_points else ""}
      }})();""")


def mock_file(ctx, body=FILE):
    """The release file answers; nothing else leaves the server (the GitHub API is cut)."""
    ctx.route("**/downloads.json", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(body)))
    ctx.route("https://api.github.com/**", lambda route: route.abort())


def mock_api(ctx):
    """The release file cannot be read; the GitHub API answers."""
    ctx.route("**/downloads.json", lambda route: route.abort())
    ctx.route("https://api.github.com/**", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(API_RELEASE)))


def no_network(ctx):
    ctx.route("**/downloads.json", lambda route: route.abort())
    ctx.route("https://api.github.com/**", lambda route: route.abort())
    ctx.route("https://github.com/**", lambda route: route.abort())  # a link opened in a new tab goes nowhere


def wait_state(page, state, timeout=15000):
    page.wait_for_function("s => document.documentElement.dataset.downloads === s", arg=state, timeout=timeout)


def ctl(page):
    """The primary download control: its text, where it leads (None = no link) and its state."""
    return page.evaluate("""() => { const a = document.getElementById('primaryDlBtn');
      return { text: document.getElementById('primaryDlText').textContent.trim(), href: a.getAttribute('href'), state: a.dataset.dlState,
               disabled: a.getAttribute('aria-disabled'), hint: document.getElementById('detectedHintText').textContent } }""")


def cards(page):
    return page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('.dl-card')].map(c => {
      const b = c.querySelector('.dl-btn'); return [c.dataset.os, { text: b.textContent.trim(), href: b.getAttribute('href'), state: b.dataset.dlState,
        badge: c.querySelector('.dl-badge').textContent, detected: c.classList.contains('detected') }]; }))""")


class Watched:
    """The console and page errors of a page, and the requests that failed."""

    def __init__(self, page):
        self.errors, self.failed = [], []
        page.on("console", lambda m: self.errors.append(f"[{m.type}] {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: self.errors.append(f"[pageerror] {e}"))
        page.on("request", lambda r: external.append(r.url))
        page.on("requestfailed", lambda r: self.failed.append(r.url))


def unexpected(w):
    """The errors that are failures: a "Failed to load resource" line is expected when the only requests
    that failed are the release file and the GitHub API, which the test cuts on purpose."""
    cut = all(u in EXTERNAL_OK for u in w.failed)
    return [e for e in w.errors if not (cut and e.startswith("[error] Failed to load resource"))]

def get(path):
    """(status, headers, text) of a file of the test server. A browser's User-Agent: the hosted site answers
    the library's default one ("Python-urllib") with 403."""
    req = urllib.request.Request(ORIGIN + path, headers={"User-Agent": "Mozilla/5.0 talky-landing-test"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, dict((k.lower(), v) for k, v in r.headers.items()), r.read().decode("utf-8")


os.makedirs("/tmp/render", exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch()
    # ---- the three languages: no errors, right-to-left for Persian, the theme ----
    for lang, name, soon, dl_for in [("fa", "ویندوز", "به‌زودی", "دانلود برای "), ("en", "Windows", "Coming soon", "Download for "), ("ru", "Windows", "Скоро", "Скачать для ")]:
        ctx = browser.new_context(viewport={"width": 1280, "height": 860}, color_scheme="light")
        mock_system(ctx, *SYSTEMS["windows"]); mock_file(ctx)
        ctx.add_init_script(f"try {{ localStorage.setItem('talky-landing-lang', {json.dumps(lang)}); }} catch (e) {{}}")
        page = ctx.new_page(); errors = Watched(page)
        page.goto(BASE)
        wait_state(page, "file")
        page.wait_for_timeout(2500)  # the demo plays one sentence
        c = ctl(page)
        check(f"{lang}: the page loads with no console or page error", not unexpected(errors), str(unexpected(errors))[:300])
        check(f"{lang}: the interface language is kept from the last visit", page.evaluate("() => document.documentElement.lang") == lang)
        check(f"{lang}: text direction follows the language", page.evaluate("() => document.documentElement.dir") == ("rtl" if lang == "fa" else "ltr"))
        check(f"{lang}: the hero offers the installer of the detected system", c["text"] == dl_for + name and c["href"] == FILE["platforms"]["windows-x86_64"]["url"] and c["state"] == "ready", str(c))
        check(f"{lang}: the shortcut shown is Ctrl + Alt + Space", page.evaluate("() => [...document.querySelectorAll('#heroDemoKbd kbd')].map(k => k.textContent).join('+')") == "Ctrl+Alt+Space")
        check(f"{lang}: the version comes from the release file", ("1.2.0" if lang != "fa" else "۱.۲.۰") in page.inner_text("#dlVersionLine"), page.inner_text("#dlVersionLine"))
        cs = cards(page)
        check(f"{lang}: macOS, Android and iOS are coming soon, Windows and Linux can be downloaded",
              cs["macos"]["state"] == "soon" and cs["macos"]["text"] == soon and cs["macos"]["href"] is None and cs["android"]["state"] == "soon" and cs["ios"]["state"] == "soon"
              and cs["windows"]["href"] == FILE["platforms"]["windows-x86_64"]["url"] and cs["linux"]["href"] == FILE["platforms"]["linux-x86_64"]["deb"]["url"], str(cs)[:400])
        bg_light = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
        page.screenshot(path=f"/tmp/render/landing-{lang}-light.png")
        page.click("#themeToggle")
        page.wait_for_timeout(300)
        bg_dark = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
        check(f"{lang}: the theme switch changes the page to the dark theme", page.evaluate("() => document.documentElement.dataset.theme") == "dark" and bg_light != bg_dark, f"{bg_light} -> {bg_dark}")
        page.screenshot(path=f"/tmp/render/landing-{lang}-dark.png")
        ctx.close()
    ctx = browser.new_context(); mock_system(ctx, *SYSTEMS["windows"]); mock_file(ctx)
    page = ctx.new_page(); page.goto(BASE); wait_state(page, "file")
    check("Persian is the language of a first visit", page.evaluate("() => document.documentElement.lang") == "fa")
    page.click(".lang-btn[data-lang='en']"); page.reload(); wait_state(page, "file")
    check("the language chosen in the header is kept after a reload", page.evaluate("() => document.documentElement.lang") == "en" and page.evaluate("() => document.querySelector('.dl-card[data-os=android] .dl-btn').textContent.trim()") == "Coming soon")
    page.click(".lang-btn[data-lang='ru']")
    check("the download labels follow a language switch", page.evaluate("() => document.querySelector('.dl-card[data-os=windows] .dl-btn').textContent.trim()") == "Скачать" and ctl(page)["text"] == "Скачать для Windows")
    ctx.close()
    # the system theme when nothing was chosen yet
    ctx = browser.new_context(color_scheme="dark"); mock_system(ctx, *SYSTEMS["windows"]); mock_file(ctx)
    page = ctx.new_page(); page.goto(BASE); wait_state(page, "file")
    check("without a saved choice the theme follows the system", page.evaluate("() => document.documentElement.dataset.theme") == "dark")
    ctx.close()
    # reduced motion: the handwriting animation is switched off
    ctx = browser.new_context(reduced_motion="reduce"); mock_system(ctx, *SYSTEMS["windows"]); mock_file(ctx)
    page = ctx.new_page(); page.goto(BASE); wait_state(page, "file"); page.wait_for_timeout(300)
    check("with reduced motion the title animation does not play", page.evaluate("() => getComputedStyle(document.querySelector('.hw-pen')).animationName") == "none")
    ctx.close()

    # ---- every system: the primary control follows the detected one ----
    expected = {
        "windows": ("دانلود برای ویندوز", FILE["platforms"]["windows-x86_64"]["url"], "ready"),
        "linux": ("دانلود برای لینوکس", FILE["platforms"]["linux-x86_64"]["deb"]["url"], "ready"),
        "macos": ("به‌زودی برای macOS", None, "soon"),
        "android": ("به‌زودی برای اندروید", None, "soon"),
        "ios": ("به‌زودی برای iOS", None, "soon"),
    }
    for system, (text, href, state) in expected.items():
        uad, platform, ua = SYSTEMS[system]
        # one source at a time; the others are set to values that name no system (a browser never has them empty)
        sources = [("all", uad, platform, ua), ("platform", None, platform, "Mozilla/5.0 (undisclosed)"), ("userAgent", None, "Undisclosed", ua)]
        if uad:
            sources.append(("userAgentData", uad, "Undisclosed", "Mozilla/5.0 (undisclosed)"))
        if system == "android":
            sources = [s_ for s_ in sources if s_[0] != "platform"]  # "Linux armv8l" alone names no phone
        for which, uad_, platform_, ua_ in sources:
            ctx = browser.new_context(); mock_system(ctx, uad_, platform_, ua_); mock_file(ctx)
            page = ctx.new_page(); page.goto(BASE); wait_state(page, "file")
            c = ctl(page)
            check(f"{system} (from {which}): the primary control is {text!r}", c["text"] == text and c["href"] == href and c["state"] == state, str(c))
            cs = cards(page)
            check(f"{system} (from {which}): the card of the detected system is marked as the visitor's", all(cs[k]["detected"] == (k == system) for k in cs), str({k: v["detected"] for k, v in cs.items()}))
            ctx.close()
    # an iPad that reports itself as a Mac (touch points give it away)
    ctx = browser.new_context(); mock_system(ctx, None, "MacIntel", SYSTEMS["macos"][2], max_touch_points=5); mock_file(ctx)
    page = ctx.new_page(); page.goto(BASE); wait_state(page, "file")
    check("iPad (Macintosh with touch points) is taken for iOS", ctl(page)["text"] == "به‌زودی برای iOS", str(ctl(page)))
    ctx.close()
    # a system that is none of them: a plain link to the release page, and choosing a system by hand works
    ctx = browser.new_context(); mock_system(ctx, None, "FreeBSD x86_64", "Mozilla/5.0 (X11; FreeBSD x86_64)"); mock_file(ctx)
    page = ctx.new_page(); page.goto(BASE); wait_state(page, "file")
    c = ctl(page)
    check("an unknown system: a neutral download control leading to the release page", c["text"] == "دانلود تاکی" and c["href"] == RELEASES_PAGE and "شناسایی نشد" in c["hint"], str(c))
    page.click(".os-pill[data-os='linux']")
    c = ctl(page)
    check("choosing a system by hand offers its installer", c["text"] == "دانلود برای لینوکس" and c["href"] == FILE["platforms"]["linux-x86_64"]["deb"]["url"] and c["state"] == "ready", str(c))
    ctx.close()

    # ---- the release file ----
    ctx = browser.new_context(viewport={"width": 1280, "height": 860}); mock_system(ctx, *SYSTEMS["linux"]); mock_file(ctx)
    page = ctx.new_page(); errors = Watched(page); page.goto(BASE); wait_state(page, "file")
    page.click("#primaryDlBtn")
    check("a click on the primary control opens the download details", page.evaluate("() => document.getElementById('dlModal').classList.contains('open')"))
    links = page.evaluate("() => [...document.querySelectorAll('.modal-actions a')].map(a => [a.textContent.trim(), a.getAttribute('href')])")
    check("Linux: the details offer the .deb and the .AppImage packages of the release", links == [["دانلود بستهٔ deb", GH + "Talky_1.2.0_amd64.deb"], ["دانلود بستهٔ AppImage", GH + "Talky_1.2.0_amd64.AppImage"]], str(links))
    body = page.inner_text("#dlModalBody")
    check("the details name the file, its size, the version and the requirement", "Talky_1.2.0_amd64.deb" in body and "۸.۰ MB" in body and "۱.۲.۰" in body and "glibc 2.39" in body, body.replace("\n", " | ")[:200])
    page.keyboard.press("Escape")
    check("Escape closes the details", not page.evaluate("() => document.getElementById('dlModal').classList.contains('open')"))
    page.click("#primaryDlBtn", modifiers=["Control"])
    check("a click with a modifier key is left to the browser (no details)", not page.evaluate("() => document.getElementById('dlModal').classList.contains('open')"))
    page.evaluate("() => document.querySelector('.dl-card[data-os=macos] .dl-btn').click()")  # a disabled control: dispatched, not clicked with the mouse
    check("a coming-soon control opens nothing", not page.evaluate("() => document.getElementById('dlModal').classList.contains('open')"))
    check("no console or page error while using the download controls", not unexpected(errors), str(unexpected(errors))[:300])
    ctx.close()
    # a platform that the file lists is offered (macOS once it is released)
    ctx = browser.new_context(); mock_system(ctx, *SYSTEMS["macos"]); mock_file(ctx, FILE_MAC)
    page = ctx.new_page(); page.goto(BASE); wait_state(page, "file")
    c = ctl(page); cs = cards(page)
    check("a platform listed in the release file is offered: macOS with its .dmg", c["text"] == "دانلود برای macOS" and c["href"] == GH + "Talky_1.2.0_universal.dmg" and cs["macos"]["state"] == "ready", str(c))
    ctx.close()
    # a damaged file is treated as missing
    ctx = browser.new_context(); mock_system(ctx, *SYSTEMS["windows"])
    ctx.route("**/downloads.json", lambda route: route.fulfill(status=200, content_type="text/html", body="<html>not a release file</html>"))
    ctx.route("https://api.github.com/**", lambda route: route.abort())
    page = ctx.new_page(); errors = Watched(page); page.goto(BASE); wait_state(page, "fallback")
    check("an answer that is not the release file leads to the fallback", ctl(page)["href"] == RELEASES_PAGE and not unexpected(errors), str(unexpected(errors))[:200])
    ctx.close()

    # ---- the GitHub API when the file cannot be read ----
    ctx = browser.new_context(); mock_system(ctx, *SYSTEMS["windows"]); mock_api(ctx)
    page = ctx.new_page(); errors = Watched(page); page.goto(BASE); wait_state(page, "api")
    c = ctl(page)
    check("without the release file the facts come from the GitHub API (newest release)", c["href"] == GH + "Talky_1.1.1_x64-setup.exe" and "۱.۱.۱" in page.inner_text("#dlVersionLine"), str(c) + " " + page.inner_text("#dlVersionLine"))
    cs = cards(page)
    check("from the API: Windows and Linux are offered, macOS is coming soon", cs["linux"]["href"] == GH + "Talky_1.1.1_amd64.deb" and cs["macos"]["state"] == "soon", str(cs)[:300])
    check("no console or page error with the API (the cut request of the file is expected)", not unexpected(errors), str(unexpected(errors))[:300])
    ctx.close()

    # ---- neither can be read: the fallback ----
    ctx = browser.new_context(); mock_system(ctx, *SYSTEMS["linux"]); no_network(ctx)
    page = ctx.new_page(); errors = Watched(page); page.goto(BASE); wait_state(page, "fallback")
    c = ctl(page); cs = cards(page)
    check("fallback: Windows and Linux lead to the release page on GitHub", c["text"] == "دانلود از گیت‌هاب · لینوکس" and c["href"] == RELEASES_PAGE
          and cs["windows"]["href"] == RELEASES_PAGE and cs["linux"]["href"] == RELEASES_PAGE and cs["windows"]["text"] == "دانلود از گیت‌هاب", str(c) + " " + str(cs)[:300])
    check("fallback: macOS, Android and iOS stay coming soon", all(cs[k]["state"] == "soon" and cs[k]["href"] is None for k in ("macos", "android", "ios")))
    check("fallback: no version is shown", page.inner_text("#dlVersionLine") == "", page.inner_text("#dlVersionLine"))
    bad = page.evaluate("""() => [...document.querySelectorAll('a')].filter(a => a.getAttribute('href') === '#' ||
      (!a.getAttribute('href') && a.dataset.dlState !== 'soon')).map(a => a.className)""")
    check("fallback: every link but the coming-soon controls has an address, and none is '#'", not bad, str(bad))
    page.click("#primaryDlBtn")
    check("fallback: the details explain that the release page will be opened", page.evaluate("() => document.getElementById('dlModal').classList.contains('open')")
          and page.get_attribute("#dlModalConfirm", "href") == RELEASES_PAGE and "گیت‌هاب" in page.inner_text("#dlModalBody"), page.inner_text("#dlModalBody")[:120])
    check("fallback: no console or page error beyond the two cut requests", not unexpected(errors), str(unexpected(errors))[:300])
    ctx.close()

    # ---- without the script: the links are still real ----
    ctx = browser.new_context(java_script_enabled=False)
    page = ctx.new_page(); page.goto(BASE); page.wait_for_timeout(500)
    soon = {os_: (page.get_attribute(f".dl-card[data-os='{os_}'] .dl-btn", "href"), page.inner_text(f".dl-card[data-os='{os_}'] .dl-btn")) for os_ in ("macos", "android", "ios")}
    check("without JavaScript the primary control still leads to the release page", page.get_attribute("#primaryDlBtn", "href") == RELEASES_PAGE)
    check("without JavaScript the Windows and Linux cards link to the release page", page.get_attribute(".dl-card[data-os='windows'] .dl-btn", "href") == RELEASES_PAGE and page.get_attribute(".dl-card[data-os='linux'] .dl-btn", "href") == RELEASES_PAGE)
    check("without JavaScript the unreleased systems say coming soon and are no links", all(h is None and t == "به‌زودی" for h, t in soon.values()), str(soon))
    ctx.close()

    # ---- the service worker cleanup of the old app ----
    status, _, sw = get("/sw.js")
    check("/sw.js is served", status == 200, f"HTTP {status}")
    check("/sw.js unregisters itself, deletes the talky-* caches, reloads its pages and caches nothing",
          status == 200 and "self.registration.unregister()" in sw and 'CACHE_PREFIX = "talky-"' in sw and "caches.delete(" in sw and "c.navigate(" in sw and "caches.open(" not in sw and 'addEventListener("fetch"' not in sw)
    ctx = browser.new_context(); no_network(ctx)
    ctx.add_init_script("try { localStorage.setItem('talky.test.loads', String((+localStorage.getItem('talky.test.loads') || 0) + 1)); } catch (e) {}")
    page = ctx.new_page(); errors = Watched(page)
    page.goto(BASE); page.wait_for_timeout(800)
    seeded = page.evaluate("""async () => {
      const old = await caches.open('talky-v8'); await old.put('/js/app.js', new Response('the old app shell'));
      const models = await caches.open('talky-models-v3'); await models.put('/models/fa.tzf', new Response('a model'));
      return (await caches.keys()).filter(k => k.startsWith('talky-'));
    }""")
    page.evaluate("() => { navigator.serviceWorker.register('/sw.js'); }")  # not awaited: the worker reloads this page
    page.wait_for_function("() => navigator.serviceWorker.getRegistrations().then(r => r.length === 0)", timeout=20000)
    page.wait_for_timeout(4500)  # the reload and the second sweep
    keys = page.evaluate("() => caches.keys()")
    loads = page.evaluate("() => localStorage.getItem('talky.test.loads')")
    check("the cleanup worker deletes the caches of the old app (shell and models)", len(seeded) == 2 and not [k for k in keys if k.startswith("talky-")], f"seeded {seeded}, left {keys}")
    check("the cleanup worker unregisters itself", page.evaluate("() => navigator.serviceWorker.getRegistrations().then(r => r.length)") == 0)
    controller = page.evaluate("() => navigator.serviceWorker.controller && navigator.serviceWorker.controller.scriptURL")
    check("the page is reloaded once (not in a loop) and no worker controls it afterwards", loads == "2" and controller is None, f"loads {loads}, controller {controller}")
    check("the download page works after the cleanup", page.evaluate("() => document.documentElement.dataset.downloads") in ("file", "api", "fallback") and ctl(page)["text"] != "", str(ctl(page)))
    check("no console or page error during the cleanup", not unexpected(errors), str(unexpected(errors))[:300])
    ctx.close()
    browser.close()

# ---- the Content-Security-Policy allows the page's own script ----
page_src = (ROOT / "index.html").read_text(encoding="utf-8")
inline = [body for attrs, body in re.findall(r"<script(?:\s([^>]*))?>(.*?)</script>", page_src, re.S) if not attrs]
digest = "'sha256-" + base64.b64encode(hashlib.sha256(inline[0].encode("utf-8")).digest()).decode() + "'" if len(inline) == 1 else None
headers = (ROOT / "_headers").read_text(encoding="utf-8")
csp = next((l.split(":", 1)[1].strip() for l in headers.splitlines() if l.strip().startswith("Content-Security-Policy:")), "")
served = get("/")[1].get("content-security-policy", "")
check("_headers allows the inline script of index.html by its SHA-256 (update the hash when the script changes)",
      digest is not None and digest in csp and digest in served,
      f"script {digest}; in _headers: {digest in csp}; sent by the server: {digest in served}" if digest else "index.html must have exactly one executable inline script")
check("the policy lets the page fetch the release file from GitHub", "connect-src 'self' https:" in csp and "connect-src 'self' https:" in served)
check("the policy has no 'unsafe-inline' for scripts", "script-src 'self' 'wasm-unsafe-eval'" in csp)

# ---- no request to another server ----
others = sorted(set(u for u in external if not u.startswith(ORIGIN) and u not in EXTERNAL_OK))
check("the page requests nothing from another server except the release file (and the GitHub API)", not others, str(others)[:300])
# a <link> only loads something when its rel names a resource (canonical and the other page relations do not)
ext_refs = re.findall(r'<script\b[^>]*\bsrc="https?://[^"]+"|<(?:img|iframe|video|audio|source)\b[^>]*\bsrc="https?://[^"]+"'
                      r'|<link\b[^>]*\brel="(?:stylesheet|icon|apple-touch-icon|manifest|preload|modulepreload|prefetch|shortcut icon)"[^>]*\bhref="https?://[^"]+"', page_src)
check("the page loads no script, style, image or frame from another server", not ext_refs, str(ext_refs)[:200])

# ---- the browser app under /web/ is not advertised ----
status, _, app = get("/web/index.html")
check("/web/index.html is served and marked noindex", status == 200 and 'name="robots" content="noindex"' in app, f"HTTP {status}")
_, _, sitemap = get("/sitemap.xml")
check("sitemap.xml lists the root only", "<loc>https://talky.kanar.ir/</loc>" in sitemap and "/web/" not in sitemap)
_, _, llms = get("/llms.txt")
check("llms.txt describes the download page and names the web version", "talky.kanar.ir/web/" in llms and "releases" in llms)
# the release workflow stores the release file in the repository root once a release is published: the
# download page then reads it from the site itself instead of asking GitHub
site_copy = ROOT / "downloads.json"
if site_copy.exists():
    try:
        own = json.loads(site_copy.read_text(encoding="utf-8"))
        # a platform is either its one installer or the installers by their package type (deb, appimage, dmg)
        installers = [p for group in own["platforms"].values() for p in ([group] if "url" in group else list(group.values()))]
        complete = (re.fullmatch(r"\d+\.\d+\.\d+", own["version"]) and own["tag"] == "v" + own["version"]
                    and all(i["url"].startswith(f"https://github.com/Amirmpm/Talky/releases/download/{own['tag']}/")
                            and i["url"].endswith("/" + i["name"]) and i["size"] > 0 for i in installers))
    except (ValueError, KeyError, TypeError, AttributeError):
        complete = False
    check("the repository's downloads.json (the site's copy) is a complete release file", complete)
check("no downloads.json under /web/", not (ROOT / "web" / "downloads.json").exists())

print(f"\n{sum(1 for r in results if r)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
