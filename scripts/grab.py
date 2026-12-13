#!/usr/bin/env python3
"""Fetch the mod APK, then prove its fingerprint.

The site sits behind Cloudflare, so a plain request can come back as an HTML page. The script
tries, in order: a direct request, any .apk link found in the returned page, and finally a real
headless browser that clicks the download control and saves what the browser downloads.
Nothing here executes anything from the page.
"""
import hashlib
import os
import re
import sys

import requests

URL = os.environ["APK_URL"]
REFERER = os.environ["APK_REFERER"]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/122.0.0.0 Safari/537.36")
OUT = "/tmp/loora.apk"
EXPECTED_SHA = os.environ["EXPECTED_SHA"]
EXPECTED_SIZE = int(os.environ["EXPECTED_SIZE"])

HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": REFERER,
}


def is_apk(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"PK\x03\x04"
    except OSError:
        return False


def report(path, label):
    if not os.path.exists(path):
        print("[%s] nothing saved" % label)
        return False
    size = os.path.getsize(path)
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    head = open(path, "rb").read(16)
    print("[%s] size=%d sha256=%s head=%r apk=%s" % (label, size, sha, head, is_apk(path)))
    return is_apk(path)


def try_direct():
    s = requests.Session()
    s.headers.update(HEADERS)
    r = s.get(URL, timeout=90, allow_redirects=True)
    print("[direct] status=%s type=%s bytes=%d final=%s" % (
        r.status_code, r.headers.get("content-type"), len(r.content), r.url))
    open("/tmp/direct.bin", "wb").write(r.content)
    if r.content[:4] == b"PK\x03\x04":
        open(OUT, "wb").write(r.content)
        return True
    text = r.text
    candidates = re.findall(r'https?://[^\s"\'<>]+\.apk[^\s"\'<>]*', text)
    candidates += re.findall(r'href="([^"]*(?:download|dl)[^"]*)"', text)
    print("[direct] %d candidate links" % len(candidates))
    for link in dict.fromkeys(candidates)[:12] if isinstance(candidates, list) else []:
        if link.startswith("/"):
            link = "https://9mod.com" + link
        if ".apk" not in link.lower() and "/download" not in link.lower():
            continue
        try:
            rr = s.get(link, timeout=90, headers=dict(HEADERS, Referer=URL))
            print("[direct] try %s -> %s %s %d bytes" % (
                link[:90], rr.status_code, rr.headers.get("content-type"), len(rr.content)))
            if rr.content[:4] == b"PK\x03\x04":
                open(OUT, "wb").write(rr.content)
                return True
        except Exception as e:
            print("[direct] %s failed: %s" % (link[:60], e))
    return False


def try_browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(user_agent=UA, locale="en-US", accept_downloads=True)
        page = ctx.new_page()
        page.goto(REFERER, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(6000)
        print("[browser] landed on", page.url, "| title:", page.title()[:80])
        for attempt in range(3):
            try:
                with page.expect_download(timeout=60000) as dl:
                    clicked = False
                    for sel in ("a[href*='download']", "a:has-text('Download')",
                                "button:has-text('Download')", "a[href*='.apk']"):
                        if page.locator(sel).count():
                            page.locator(sel).first.click()
                            clicked = True
                            print("[browser] clicked", sel)
                            break
                    if not clicked:
                        page.goto(URL, wait_until="domcontentloaded", timeout=90000)
                download = dl.value
                download.save_as(OUT)
                print("[browser] downloaded", download.suggested_filename)
                return True
            except Exception as e:
                print("[browser] attempt %d failed: %s" % (attempt, str(e)[:200]))
                page.wait_for_timeout(4000)
        browser.close()
    return False


def main():
    if try_direct():
        report(OUT, "direct")
    elif try_browser():
        report(OUT, "browser")
    else:
        print("could not obtain the file")
        open(os.environ["GITHUB_OUTPUT"], "a").write("ok=false\n")
        return 0

    size = os.path.getsize(OUT)
    sha = hashlib.sha256(open(OUT, "rb").read()).hexdigest()
    ok = size == EXPECTED_SIZE and sha == EXPECTED_SHA
    print("fingerprint match:", ok)
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write("ok=%s\n" % ("true" if ok else "false"))
        f.write("sha=%s\n" % sha)
        f.write("size=%d\n" % size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
