"""Walk a freshly launched app through its onboarding by tapping, and record every screen.

Only text-bearing buttons are tapped, and anything that looks like signing in, subscribing or
paying is left alone: the point is to see what the app shows on its own, not to commit to
anything. Every screen's text is printed, so prices and paywall wording come from the app.
"""
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ADB = "adb"
MAX_STEPS = int(sys.argv[1]) if len(sys.argv) > 1 else 15
SHOT_DIR = "out"

TAP_PRIORITY = [
    "get started", "let's go", "lets go", "get going", "start", "continue", "next",
    "i'm ready", "im ready", "ready", "begin", "ok", "got it", "done", "skip",
    "maybe later", "not now", "close", "allow", "while using the app",
    "choose", "select", "male", "female", "other", "yes",
]

AVOID = [
    "already have an account", "log in", "login", "sign in", "sign up", "signup",
    "subscribe", "restore", "purchase", "buy", "upgrade", "terms", "privacy",
    "forgot", "continue with google", "continue with apple", "continue with email",
    "google", "apple", "facebook", "email", "free trial", "start free trial",
]

MONEY = re.compile(r"(\$|usd|egp|eur|gbp)\s?\d|/\s?(mo|month|yr|year|week)|per (month|year|week)|"
                   r"free trial|\d+\s?day trial|restore purchase|subscribe|premium|unlock|"
                   r"save \d+%|billed", re.I)


def run(args, timeout=180):
    return subprocess.run([ADB] + args, capture_output=True, timeout=timeout)


def screen_xml():
    run(["shell", "uiautomator", "dump", "/sdcard/ui.xml"], timeout=120)
    out = run(["exec-out", "cat", "/sdcard/ui.xml"], timeout=120)
    return out.stdout.decode("utf-8", "replace")


def nodes(xml):
    text = xml.strip()
    start = text.find("<hierarchy")
    if start < 0:
        return []
    text = text[start:]
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        root = None
        end = text.rfind("</node>")
        if end > 0:
            try:
                root = ET.fromstring(text[: end + len("</node>")] + "</hierarchy>")
            except ET.ParseError:
                return []
        else:
            return []
    out = []
    for n in root.iter("node"):
        b = n.get("bounds") or ""
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", b)
        if not m:
            continue
        x1, y1, x2, y2 = (int(v) for v in m.groups())
        out.append({
            "text": (n.get("text") or "").strip(),
            "desc": (n.get("content-desc") or "").strip(),
            "clickable": n.get("clickable") == "true",
            "cls": n.get("class") or "",
            "cx": (x1 + x2) // 2,
            "cy": (y1 + y2) // 2,
        })
    return out


def labels(ns):
    seen = []
    for n in ns:
        for key in ("text", "desc"):
            v = n[key]
            if v and v not in seen:
                seen.append(v)
    return seen


def pick(ns):
    """Return (node, label) for the most likely forward button, skipping anything account-like."""
    pool = [n for n in ns if (n["text"] or n["desc"]) and (n["clickable"] or n["cls"].endswith(("Button", "View", "TextView")))]
    for want in TAP_PRIORITY:
        for n in pool:
            label = (n["text"] or n["desc"]).lower()
            if want not in label:
                continue
            if any(bad in label for bad in AVOID):
                continue
            if MONEY.search(label):
                continue
            return n, (n["text"] or n["desc"])
    return None, None


def shot(name):
    data = run(["exec-out", "screencap", "-p"], timeout=180).stdout
    if len(data) > 1000:
        with open("%s/%s.png" % (SHOT_DIR, name), "wb") as f:
            f.write(data)


def main():
    shot("walk-00")
    last = None
    for step in range(1, MAX_STEPS + 1):
        xml = screen_xml()
        ns = nodes(xml)
        texts = labels(ns)
        print("--- screen %d" % step)
        for t in texts:
            print("    text: %s" % t)
        hits = [t for t in texts if MONEY.search(t)]
        if hits:
            print("    MONEY-MARKERS: %s" % " | ".join(hits))
        if not ns:
            print("    (no ui nodes; stopping)")
            break
        if texts == last:
            print("    (screen unchanged)")
        last = texts
        node, label = pick(ns)
        if node is None:
            print("    STOP: no forward button on this screen")
            break
        print("    tap: %s at %d,%d" % (label, node["cx"], node["cy"]))
        run(["shell", "input", "tap", str(node["cx"]), str(node["cy"])])
        time.sleep(3)
        shot("walk-%02d" % step)
    print("--- final screen")
    for t in labels(nodes(screen_xml())):
        print("    text: %s" % t)
    print("--- walk done")


main()
