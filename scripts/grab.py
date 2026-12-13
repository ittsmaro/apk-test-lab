#!/usr/bin/env python3
"""Fetch an APK from a link, then prove its fingerprint.

The site may sit behind Cloudflare, so a plain request can come back as an HTML page. The script
tries, in order: a direct request, any .apk link found in the returned page, and finally a real
headless browser that clicks the download control and saves what the browser downloads. Nothing
here executes anything that comes from the page.
"""
import hashlib
import os
import re
import sys

import requests

URL = os.environ["APK_URL"]
REFERER = os.environ.get("APK_REFERER", "")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/122.0.0.0 Safari/537.36")
NAME = re.sub(r"[^a-z0-9_-]+", "-", os.environ.get("APK_NAME", "app").lower())
OUT = "/tmp/%s.apk" % NAME
EXPECTED_SHA = os.environ["EXPECTED_SHA"].strip().lower()
EXPECTED_SIZE = int(os.environ.get("EXPECTED_SIZE", "0") or 0)

HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
if REFERER:
    HEADERS["Referer"] = REFERER


def is_apk(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"PK\x03\x04"
    except OSError:
        return False


def save(data):
    with open(OUT, "wb") as f:
        f.write(data)
    return is_apk(OUT)


def try_direct():
    s = requests.Session()
    s.headers.update(HEADERS)
    r = s.get(URL, timeout=120, allow_redirects=True)
    print("[direct] status=%s type=%s bytes=%d final=%s" % (
        r.status_code, r.headers.get("content-type"), len(r.content), r.url))
    if r.content[:4] == b"PK\x03\x04":
        return save(r.content)
    text = r.text
    links = re.findall(r'https?://[^\s"\'<>]+\.apk[^\s"\'<>]*', text)
    links += re.findall(r'href="([^"]*(?:download|/dl/)[^"]*)"', text)
    print("[direct] %d candidate links" % len(links))
    for link in list(dict.fromkeys(links))[:12]:
        if link.startswith("/"):
            link = "https://" + r.url.split("/")[2] + link
        try:
            rr = s.get(link, timeout=120, headers=dict(HEADERS, Referer=URL))
            print("[direct] %s -> %s %s %d bytes" % (
                link[:90], rr.status_code, rr.headers.get("content-type"), len(rr.content)))
            if rr.content[:4] == b"PK\x03\x04":
                return save(rr.content)
        except Exception as e:
            print("[direct] %s failed: %s" % (link[:60], str(e)[:120]))
    return False


def try_browser():
    from playwright.sync_api import sync_playwright
    start = REFERER or URL
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(user_agent=UA, locale="en-US", accept_downloads=True)
        page = ctx.new_page()
        page.goto(start, wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(8000)
        print("[browser] landed on", page.url, "| title:", page.title()[:80])
        for attempt in range(1, 4):
            try:
                with page.expect_download(timeout=90000) as dl:
                    clicked = False
                    for sel in ("a[href*='download']", "a:has-text('Download')",
                                "button:has-text('Download')", "a[href*='.apk']"):
                        if page.locator(sel).count():
                            page.locator(sel).first.click()
                            clicked = True
                            print("[browser] clicked", sel)
                            break
                    if not clicked:
                        print("[browser] no control found, opening the download url")
                        page.goto(URL, wait_until="domcontentloaded", timeout=120000)
                download = dl.value
                download.save_as(OUT)
                print("[browser] downloaded", download.suggested_filename)
                browser.close()
                return is_apk(OUT)
            except Exception as e:
                print("[browser] attempt %d failed: %s" % (attempt, str(e)[:200]))
                page.wait_for_timeout(5000)
        browser.close()
    return False


def finish(ok, note=""):
    sha = size = None
    if os.path.exists(OUT):
        size = os.path.getsize(OUT)
        sha = hashlib.sha256(open(OUT, "rb").read()).hexdigest()
    print("file: %s size=%s sha256=%s %s" % (OUT, size, sha, note))
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write("ok=%s\n" % ("true" if ok else "false"))
        f.write("path=%s\n" % OUT)
        f.write("sha=%s\n" % (sha or ""))
        f.write("size=%s\n" % (size or 0))
    return 0


def main():
    got = try_direct() or try_browser()
    if not got:
        print("could not obtain the apk")
        return finish(False, "download failed")
    size = os.path.getsize(OUT)
    sha = hashlib.sha256(open(OUT, "rb").read()).hexdigest()
    ok = sha == EXPECTED_SHA and (EXPECTED_SIZE == 0 or size == EXPECTED_SIZE)
    print("fingerprint match:", ok, "| expected sha", EXPECTED_SHA, "size", EXPECTED_SIZE)
    return finish(ok, "fingerprint ok" if ok else "FINGERPRINT MISMATCH")


if __name__ == "__main__":
    sys.exit(main())
