#!/usr/bin/env python3
"""Print the structure of a download page: links, forms and script endpoints.

Used when a site does not hand over a file to a plain request, so the real download URL can be
found. It only reads the page and prints what is in it; nothing from the page is executed.
"""
import os
import re
import sys

import requests

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/122.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch(url, referer=None):
    headers = dict(HEADERS)
    if referer:
        headers["Referer"] = referer
    s = requests.Session()
    s.headers.update(headers)
    r = s.get(url, timeout=60, allow_redirects=True)
    print("== %s -> %s %s %d bytes final=%s" % (
        url[:110], r.status_code, r.headers.get("content-type"), len(r.content), r.url))
    return r


def show(r):
    text = r.text if "html" in (r.headers.get("content-type") or "") else ""
    if not text:
        print("   (not html)")
        return
    print("   title:", (re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I).group(1).strip()[:100]
                        if re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I) else "?"))
    hrefs = re.findall(r'href="([^"]+)"', text)
    interesting = [h for h in dict.fromkeys(hrefs)
                   if any(k in h.lower() for k in ("download", "/dl/", ".apk", "/get"))]
    print("   %d links, %d download-ish:" % (len(hrefs), len(interesting)))
    for h in interesting[:25]:
        print("     ", h[:140])
    for m in re.findall(r'(?:data-[a-z-]+|onclick)="([^"]{0,120})"', text)[:10]:
        print("     attr:", m[:120])
    for m in list(dict.fromkeys(re.findall(r'["\'](/[a-z0-9/_-]*?(?:dl|download|file|get)[a-z0-9/_-]*)["\']', text, re.I)))[:15]:
        print("     path:", m[:120])
    for m in list(dict.fromkeys(re.findall(r'https?://[a-z0-9.-]+/[^\s"\'<>]{0,80}', text)))[:10]:
        print("     host:", m[:120])
    for m in list(dict.fromkeys(re.findall(r'(?:ajax|fetch|\$\.get|\$\.post)\(\s*["\']([^"\']+)', text)))[:10]:
        print("     xhr:", m[:120])


def show_scripts(r):
    text = r.text or ""
    blocks = re.findall(r"<script[^>]*>(.*?)</script>", text, re.S | re.I)
    inline = [b.strip() for b in blocks if b.strip() and "src=" not in b[:80]]
    print("   %d inline script blocks" % len(inline))
    for b in inline[:12]:
        snippet = re.sub(r"\s+", " ", b)
        if any(k in snippet.lower() for k in ("downloadindex", "filename", "apk")):
            print("     js-full:", snippet[:4000])
        elif any(k in snippet.lower() for k in ("download", "location", "settimeout")):
            print("     js:", snippet[:400])


def main():
    url = os.environ["APK_URL"]
    referer = os.environ.get("APK_REFERER") or ""
    if referer:
        show(fetch(referer))
    r = fetch(url, referer or None)
    show(r)
    show_scripts(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
