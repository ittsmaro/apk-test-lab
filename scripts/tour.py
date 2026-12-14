"""Open an app on the emulator and record what its screens look like.

Nothing is changed in the app: this taps, waits, dumps the visible text and takes a screenshot.
The first run is exploratory: it opens the app, records the home screen, then opens the first few
things it can see (one at a time, going back after each) so the next run can aim at real labels.
"""
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ADB = "adb"
PKG = os.environ.get("PKG", "maro.eng.odyssey")
OUT = "out"
MODE = os.environ.get("TOUR_MODE", "explore")
STEPS = os.environ.get("TOUR_STEPS", "")
SHOTS = []


def log(*a):
    print(*a)
    sys.stdout.flush()


def run(args, timeout=120):
    return subprocess.run([ADB] + args, capture_output=True, timeout=timeout)


def screen_xml():
    run(["shell", "uiautomator", "dump", "/sdcard/ui.xml"], timeout=180)
    return run(["exec-out", "cat", "/sdcard/ui.xml"], timeout=180).stdout.decode("utf-8", "replace")


def nodes(xml):
    text = xml.strip()
    start = text.find("<hierarchy")
    if start < 0:
        return []
    text = text[start:]
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        end = text.rfind("</node>")
        if end <= 0:
            return []
        try:
            root = ET.fromstring(text[: end + len("</node>")] + "</hierarchy>")
        except ET.ParseError:
            return []
    out = []
    for n in root.iter("node"):
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds") or "")
        if not m:
            continue
        x1, y1, x2, y2 = (int(v) for v in m.groups())
        out.append({"text": (n.get("text") or "").strip(), "desc": (n.get("content-desc") or "").strip(),
                    "cls": n.get("class") or "", "clickable": n.get("clickable") == "true",
                    "cx": (x1 + x2) // 2, "cy": (y1 + y2) // 2, "x1": x1, "y1": y1, "x2": x2, "y2": y2})
    return out


def label(n):
    return (n["text"] or n["desc"] or "").strip()


def shot(name):
    data = run(["exec-out", "screencap", "-p"], timeout=180).stdout
    if len(data) > 1000:
        open("%s/%s.png" % (OUT, name), "wb").write(data)
        SHOTS.append(name)


def tap(n):
    run(["shell", "input", "tap", str(n["cx"]), str(n["cy"])])


def back():
    run(["shell", "input", "keyevent", "4"])


def dump(title):
    ns = nodes(screen_xml())
    texts = [label(n) for n in ns if label(n)]
    log("--- %s" % title)
    for t in texts:
        log("    text: %s" % t)
    return ns, texts


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:24] or "screen"


def explore():
    ns, texts = dump("home")
    shot("t-01-home")
    seen = set()
    picks = []
    for n in ns:
        lab = label(n)
        if not lab or len(lab) > 40:
            continue
        if lab.lower() in seen:
            continue
        seen.add(lab.lower())
        picks.append(n)
        if len(picks) >= 4:
            break
    for i, n in enumerate(picks, start=2):
        tap(n)
        time.sleep(4)
        ns2, texts2 = dump("after tapping %r" % label(n))
        shot("t-%02d-%s" % (i, slug(label(n))))
        back()
        time.sleep(3)


def scripted():
    """Run the steps given in TOUR_STEPS: tap:<text> | back | wait:<s> | swipe:<up|down> | shot:<name>."""
    for step in [s.strip() for s in STEPS.split(";") if s.strip()]:
        kind, _, arg = step.partition(":")
        if kind == "tap":
            ns = nodes(screen_xml())
            hit = None
            for n in ns:
                if arg.lower() in label(n).lower():
                    hit = n
                    break
            if hit:
                tap(hit)
                log("tap %r -> %r" % (arg, label(hit)))
            else:
                log("tap %r -> not on screen" % arg)
            time.sleep(3)
        elif kind == "tapword":
            ns = nodes(screen_xml())
            hit = None
            for n in ns:
                lab = label(n)
                if re.fullmatch(r"[A-Za-z][A-Za-z'-]{2,}", lab or ""):
                    hit = n
                    break
            if hit:
                tap(hit)
                log("tapword -> %r" % label(hit))
            else:
                log("tapword -> no single word on screen")
            time.sleep(3)
        elif kind == "tapxy":
            x, _, y = arg.partition(",")
            run(["shell", "input", "tap", x.strip(), y.strip()])
            log("tapxy %s" % arg)
            time.sleep(3)
        elif kind == "back":
            back()
            log("back")
            time.sleep(3)
        elif kind == "wait":
            time.sleep(float(arg or 3))
            log("wait %s" % arg)
        elif kind == "swipe":
            if arg == "down":
                run(["shell", "input", "swipe", "540", "700", "540", "1700", "300"])
            else:
                run(["shell", "input", "swipe", "540", "1700", "540", "700", "300"])
            log("swipe %s" % arg)
            time.sleep(3)
        elif kind == "shot":
            ns, texts = dump("shot %s" % arg)
            shot("t-%s" % slug(arg))
        else:
            log("unknown step %r" % step)


def resumed():
    out = run(["shell", "dumpsys", "activity", "activities"]).stdout.decode("utf-8", "replace")
    for line in out.splitlines():
        if "mResumedActivity" in line:
            return line.strip()
    return ""


def launch():
    """Wake the screen and put the app in front, retrying: a cold start can lose the first intent."""
    run(["shell", "input", "keyevent", "82"])
    run(["shell", "wm", "dismiss-keyguard"])
    for _ in range(4):
        run(["shell", "am", "start", "-W", "-n", "%s/.MainActivity" % PKG], timeout=180)
        time.sleep(8)
        r = resumed()
        log("resumed: %s" % r)
        if PKG in r:
            return True
    return False


def main():
    os.makedirs(OUT, exist_ok=True)
    log("== launch")
    if not launch():
        log("STOP: the app never came to the front")
    time.sleep(3)
    if MODE == "scripted":
        scripted()
    else:
        explore()
    log("== final")
    dump("final screen")
    shot("t-99-final")
    log("== shots taken: %s" % ", ".join(SHOTS))


main()
