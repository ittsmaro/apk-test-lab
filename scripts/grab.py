#!/usr/bin/env python3
"""Fetch an APK from a link, then prove its fingerprint.

Mod sites often serve the file from a second page behind a countdown, so a plain request comes
back as HTML. The script tries, in order: a direct request, any .apk link found in the returned
page, and finally a real headless browser that walks the download page and saves whatever comes
back as an archive, either as a browser download or as a response body. Nothing from the page is
executed as code by this script.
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

CLICK_TEXTS = ("download", "start download", "direct download", "download apk",
               "تحميل", "download now", "get apk")


def is_apk_bytes(data):
    return data[:4] == b"PK\x03\x04"


def is_apk(path):
    try:
        with open(path, "rb") as f:
            return is_apk_bytes(f.read(4))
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
    if is_apk_bytes(r.content):
        return save(r.content)
    links = re.findall(r'https?://[^\s"\'<>]+\.apk[^\s"\'<>]*', r.text)
    links += re.findall(r'href="([^"]*(?:download|/dl/)[^"]*)"', r.text)
    print("[direct] %d candidate links" % len(links))
    for link in list(dict.fromkeys(links))[:12]:
        if link.startswith("/"):
            link = "https://" + r.url.split("/")[2] + link
        try:
            rr = s.get(link, timeout=120, headers=dict(HEADERS, Referer=URL))
            print("[direct] %s -> %s %s %d bytes" % (
                link[:90], rr.status_code, rr.headers.get("content-type"), len(rr.content)))
            if is_apk_bytes(rr.content):
                return save(rr.content)
        except Exception as e:
            print("[direct] %s failed: %s" % (link[:60], str(e)[:120]))
    return False


def try_ajax():
    """WordPress download pages hand the real file URL to a short countdown script.

    The page asks admin-ajax.php for a nonce, then for the download link. Doing the same two
    calls is enough, and it does not depend on a browser at all.
    """
    s = requests.Session()
    s.headers.update(HEADERS)
    page = s.get(URL, timeout=120, allow_redirects=True)
    text = page.text or ""
    post = re.search(r"postId\s*=\s*(\d+)", text)
    index = re.search(r"downloadIndex\s*=\s*(\d+)", text)
    ajax = re.search(r"ajaxUrl\s*=\s*'([^']+)'", text)
    if not (post and ajax):
        print("[ajax] page does not expose the download script")
        return False
    base = re.search(r"https?://[^/]+", page.url)
    ajax_url = ajax.group(1)
    if ajax_url.startswith("/"):
        ajax_url = (base.group(0) if base else "") + ajax_url
    post_id = post.group(1)
    file_index = max(0, int(index.group(1)) - 1) if index else 0
    print("[ajax] post=%s index=%s endpoint=%s" % (post_id, file_index, ajax_url))
    try:
        n = s.post(ajax_url, data={"action": "app_get_nonce", "type": "download"},
                   headers=dict(HEADERS, Referer=page.url), timeout=60).json()
    except Exception as e:
        print("[ajax] nonce call failed:", str(e)[:120])
        return False
    nonce = (n.get("data") or {}).get("nonce") if isinstance(n, dict) else None
    if not nonce:
        print("[ajax] no nonce in", str(n)[:160])
        return False
    try:
        d = s.post(ajax_url,
                   data={"action": "app_get_download", "post_id": post_id,
                         "file_index": file_index, "app_download_nonce": nonce},
                   headers=dict(HEADERS, Referer=page.url), timeout=60).json()
    except Exception as e:
        print("[ajax] download call failed:", str(e)[:120])
        return False
    url = ((d.get("data") or {}) if isinstance(d, dict) else {}).get("url")
    print("[ajax] file url:", (url or "none")[:120])
    if not url:
        return False
    r = s.get(url, timeout=300, headers=dict(HEADERS, Referer=page.url), allow_redirects=True, stream=True)
    print("[ajax] file response %s %s" % (r.status_code, r.headers.get("content-type")))
    chunks = []
    total = 0
    for chunk in r.iter_content(1024 * 256):
        chunks.append(chunk)
        total += len(chunk)
        if total > 400 * 1024 * 1024:
            break
    data = b"".join(chunks)
    print("[ajax] downloaded %d bytes" % len(data))
    return save(data) if is_apk_bytes(data) else False


def try_browser():
    from playwright.sync_api import sync_playwright
    start = REFERER or URL
    found = {"data": None}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(user_agent=UA, locale="en-US", accept_downloads=True)
        page = ctx.new_page()

        def on_response(resp):
            try:
                url = resp.url
                ctype = (resp.headers or {}).get("content-type", "")
                if found["data"] is not None:
                    return
                if ".apk" in url.lower() or "android.package-archive" in ctype or \
                        "application/octet-stream" in ctype and "9mod" in url:
                    body = resp.body()
                    if is_apk_bytes(body):
                        print("[browser] response with an apk:", url[:100], len(body))
                        found["data"] = body
            except Exception:
                pass

        page.on("response", on_response)
        page.goto(start, wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(5000)
        print("[browser] landed on", page.url, "| title:", page.title()[:80])

        for step in range(4):
            if found["data"] is not None:
                break
            clicked = False
            for text in CLICK_TEXTS:
                loc = page.get_by_text(re.compile(text, re.I))
                for i in range(min(loc.count(), 4)):
                    try:
                        loc.nth(i).click(timeout=4000)
                        print("[browser] clicked text %r" % text)
                        clicked = True
                        break
                    except Exception:
                        continue
                if clicked:
                    break
            if not clicked:
                for sel in ("a[href*='download']", "a[href$='.apk']", "button[type='submit']"):
                    if page.locator(sel).count():
                        try:
                            page.locator(sel).first.click(timeout=4000)
                            print("[browser] clicked", sel)
                            clicked = True
                            break
                        except Exception:
                            pass
            if not clicked:
                print("[browser] nothing to click on step %d, opening the url" % step)
                page.goto(URL, wait_until="domcontentloaded", timeout=120000)
            page.wait_for_timeout(12000)
            try:
                with page.expect_download(timeout=15000) as dl:
                    pass
                download = dl.value
                path = "/tmp/browser-download.bin"
                download.save_as(path)
                if is_apk(path):
                    print("[browser] download event:", download.suggested_filename)
                    with open(path, "rb") as f:
                        found["data"] = f.read()
            except Exception:
                pass
            print("[browser] step %d -> url now %s" % (step, page.url[:100]))

        browser.close()

    if found["data"] is not None:
        return save(found["data"])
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
    got = try_direct() or try_ajax() or try_browser()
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
