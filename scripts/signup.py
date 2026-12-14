"""Make a throwaway account in the app, using a temporary mailbox, and record every screen.

The mailbox is a free disposable service (mail.tm, then 1secmail as a fallback). Nothing here
belongs to anyone real: the address is generated in this run, and the app is the only thing that
ever sees it. Every screen's text is printed, so prices and paywall wording come from the app.
"""
import json
import os
import random
import re
import string
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

ADB = "adb"
MAX_STEPS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
OUT = "out"
STATE = {"email": None, "password": None, "mailtm_token": None, "mailtm_id": None,
         "service": None, "code_sent": 0, "code_entered": 0, "email_entered": 0,
         "pw_entered": 0, "opened_link": 0}

MONEY = re.compile(r"(\$|usd|egp|eur|gbp|aed|sar)\s?\d|\d+\s?(egp|usd|eur|gbp|aed|sar)|/\s?(mo|month|yr|year|week)|"
                   r"per (month|year|week)|free trial|trial|\d+\s?day trial|restore|subscribe|subscription|"
                   r"premium|unlock|billed|save \d+%|unlimited", re.I)

FORWARD = ["continue", "next", "sign up", "create account", "submit", "verify", "confirm",
           "let's go", "lets go", "get started", "start", "done", "finish", "allow",
           "while using the app", "ok", "got it", "skip", "maybe later", "not now"]

AVOID = ["already have an account", "log in", "login", "sign in", "privacy policy",
         "terms of service", "forgot", "restore", "subscribe", "purchase", "buy"]


def log(*a):
    print(*a)
    sys.stdout.flush()


def run(args, timeout=180):
    return subprocess.run([ADB] + args, capture_output=True, timeout=timeout)


def http(url, data=None, token=None, method=None, timeout=40):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method or ("POST" if body else "GET"))
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw.strip().startswith(("{", "[")) else raw)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:400]
    except Exception as e:
        return 0, str(e)[:200]


def hydra(payload):
    """mail.tm and mail.gw answer either a list or a hydra page; accept both."""
    if isinstance(payload, dict):
        return payload.get("hydra:member") or []
    return payload if isinstance(payload, list) else []


def temp_mail(api, label):
    code, doms = http(api + "/domains")
    items = hydra(doms)
    log("[mail] %s domains -> %s %s" % (label, code, str(doms)[:160]))
    if not items:
        return None
    domain = items[0]["domain"]
    pw = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(16))
    addr = "loora%s@%s" % ("".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(8)), domain)
    code, acc = http(api + "/accounts", {"address": addr, "password": pw})
    log("[mail] %s account %s -> %s %s" % (label, addr, code, str(acc)[:120]))
    if code not in (200, 201):
        return None
    code, tok = http(api + "/token", {"address": addr, "password": pw})
    if code not in (200, 201) or not isinstance(tok, dict) or not tok.get("token"):
        log("[mail] %s token failed: %s %s" % (label, code, str(tok)[:120]))
        return None
    STATE.update(email=addr, password=pw, mailtm_token=tok["token"], service=api)
    log("[mail] mailbox ready on %s: %s" % (label, addr))
    return addr


def guerrillamail():
    code, data = http("https://api.guerrillamail.com/ajax.php?f=get_email_address&lang=en")
    if code != 200 or not isinstance(data, dict):
        log("[mail] guerrillamail failed: %s %s" % (code, str(data)[:160]))
        return None
    STATE.update(email=data.get("email_addr"), password="Passw0rd" + "".join(random.choice(string.digits) for _ in range(6)),
                 service="guerrilla", mailtm_id=data.get("sid_token"))
    log("[mail] mailbox ready on guerrillamail: %s" % data.get("email_addr"))
    return STATE["email"]


def onesecondmail_account():
    user = "loora" + "".join(random.choice(string.ascii_lowercase) for _ in range(8))
    for dom in ["1secmail.com", "1secmail.org", "1secmail.net"]:
        addr = "%s@%s" % (user, dom)
        code, msgs = http("https://www.1secmail.com/api/v1/?action=getMessages&login=%s&domain=%s" % (user, dom))
        if code == 200:
            STATE.update(email=addr, password="Passw0rd" + "".join(random.choice(string.digits) for _ in range(6)),
                         service="1secmail", mailtm_id=dom)
            log("[mail] mailbox ready on 1secmail: %s" % addr)
            return addr
        log("[mail] 1secmail %s failed: %s %s" % (dom, code, str(msgs)[:120]))
    return None


def mailbox():
    return (temp_mail("https://api.mail.tm", "mail.tm")
            or temp_mail("https://api.mail.gw", "mail.gw")
            or guerrillamail()
            or onesecondmail_account())


def messages():
    """Return a list of (subject, body, links) from whichever mailbox is in use."""
    out = []
    if STATE["service"] in ("https://api.mail.tm", "https://api.mail.gw") and STATE["mailtm_token"]:
        api = STATE["service"]
        code, data = http(api + "/messages", token=STATE["mailtm_token"])
        if code == 200:
            for m in hydra(data)[:5]:
                code2, full = http(api + "/messages/" + m["id"], token=STATE["mailtm_token"])
                if code2 == 200 and isinstance(full, dict):
                    body = full.get("text") or full.get("html") or ""
                    out.append((full.get("subject") or "", body, re.findall(r"https?://[^\s\"'<>)]+", body)))
    elif STATE["service"] == "guerrilla":
        code, data = http("https://api.guerrillamail.com/ajax.php?f=get_email_list&offset=0&sid_token=%s" % STATE["mailtm_id"])
        if code == 200 and isinstance(data, dict):
            for m in (data.get("list") or [])[:5]:
                code2, full = http("https://api.guerrillamail.com/ajax.php?f=fetch_email&email_id=%s&sid_token=%s" % (m.get("mail_id"), STATE["mailtm_id"]))
                if code2 == 200 and isinstance(full, dict):
                    body = full.get("mail_body") or ""
                    out.append((full.get("mail_subject") or "", body, re.findall(r"https?://[^\s\"'<>)]+", body)))
    elif STATE["service"] == "1secmail":
        user, dom = STATE["email"].split("@")
        code, data = http("https://www.1secmail.com/api/v1/?action=getMessages&login=%s&domain=%s" % (user, dom))
        if code == 200 and isinstance(data, list):
            for m in data[:5]:
                code2, full = http("https://www.1secmail.com/api/v1/?action=readMessage&login=%s&domain=%s&id=%s" % (user, dom, m["id"]))
                if code2 == 200 and isinstance(full, dict):
                    body = full.get("textBody") or full.get("body") or ""
                    out.append((full.get("subject") or "", body, re.findall(r"https?://[^\s\"'<>)]+", body)))
    return out


def find_code(msgs):
    for subj, body, links in msgs:
        for pat in (r"\b(\d{6})\b", r"\b(\d{5})\b", r"\b(\d{4})\b"):
            m = re.search(pat, body) or re.search(pat, subj)
            if m:
                return m.group(1)
    return None


def screen_xml():
    run(["shell", "uiautomator", "dump", "/sdcard/ui.xml"], timeout=120)
    return run(["exec-out", "cat", "/sdcard/ui.xml"], timeout=120).stdout.decode("utf-8", "replace")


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
                    "focusable": n.get("focusable") == "true", "hint": (n.get("hint") or ""),
                    "cx": (x1 + x2) // 2, "cy": (y1 + y2) // 2})
    return out


def label(n):
    return (n["text"] or n["desc"] or "").strip()


def shot(name):
    data = run(["exec-out", "screencap", "-p"], timeout=180).stdout
    if len(data) > 1000:
        open("%s/%s.png" % (OUT, name), "wb").write(data)


def tap(n):
    run(["shell", "input", "tap", str(n["cx"]), str(n["cy"])])


def type_text(value):
    run(["shell", "input", "text", value])


def tap_by(words, ns):
    for w in words:
        for n in ns:
            lab = label(n).lower()
            if w in lab and not any(bad in lab for bad in AVOID):
                tap(n)
                return label(n)
    return None


def tap_field(words, ns):
    """Tap a text field by its placeholder. Placeholders can hold words the button filter avoids."""
    for w in words:
        for n in ns:
            lab = label(n).lower()
            if w in lab:
                tap(n)
                return label(n)
    return None


def fields(ns):
    return [n for n in ns if n["cls"].endswith("EditText") or n["focusable"] and n["cls"].endswith(("EditText", "View")) and (n["hint"] or "")]


def dump_screen(title):
    ns = nodes(screen_xml())
    texts = [label(n) for n in ns if label(n)]
    log("--- %s" % title)
    for t in texts:
        log("    text: %s" % t)
    money = [t for t in texts if MONEY.search(t)]
    if money:
        log("    MONEY-MARKERS: %s" % " | ".join(money))
    numbered = [t for t in texts
                if re.search(r"\d", t) and re.search(r"(\$|month|year|week|day|trial|free|price|plan|%|mo\b)", t, re.I)]
    if numbered:
        log("    NUMBERED: %s" % " | ".join(numbered))
    return ns, texts


PAID_WORDS = ["roleplay", "role-play", "role play", "conversation", "chat with loora",
              "speak with loora", "start chatting", "chat", "speak", "talk",
              "practice", "lesson", "start"]


def first_match(ns, words, tried):
    """Prefer a real button over a caption that happens to carry the same word."""
    for want_clickable in (True, False):
        for n in ns:
            lab = label(n)
            low = lab.lower()
            if not lab or len(lab) > 40 or low in tried:
                continue
            if want_clickable and not n["clickable"]:
                continue
            if any(bad in low for bad in AVOID):
                continue
            if any(w in low for w in words):
                return n
    return None


def paid_probe(rounds=2):
    """Open something the app would charge for, and record what it does: opens, or asks for money.

    Reading only: nothing here finishes a purchase or starts a subscription.
    """
    log("=== paid feature probe")
    ns, texts = dump_screen("app after onboarding")
    shot("paid-00-home")
    tried = set()
    for i in range(1, rounds + 1):
        target = first_match(ns, PAID_WORDS, tried)
        if not target:
            log("    no lesson-like control on this screen")
            break
        lab = label(target)
        tried.add(lab.lower())
        tap(target)
        log("    tapped: %s" % lab)
        time.sleep(8)
        ns, texts = dump_screen("after tapping %s" % lab)
        shot("paid-%02d-%s" % (i, re.sub(r"[^a-z0-9]+", "-", lab.lower()).strip("-")[:18]))
        if any(MONEY.search(t) for t in texts):
            log("    PAYWALL-MARKERS FOUND after: %s" % lab)
            break
    log("=== paid probe done")


def main():
    if not mailbox():
        log("STOP: no disposable mailbox available")
        return
    log("email: %s" % STATE["email"])
    shot("signup-00")
    seen = set()
    for step in range(1, MAX_STEPS + 1):
        ns = nodes(screen_xml())
        texts = [label(n) for n in ns if label(n)]
        log("--- screen %d" % step)
        for t in texts:
            log("    text: %s" % t)
        money = [t for t in texts if MONEY.search(t)]
        if money:
            log("    MONEY-MARKERS: %s" % " | ".join(money))
        if not texts:
            # A spinner carries no text at all; wait for the next screen instead of stopping.
            waited = 0
            while not texts and waited < 8:
                time.sleep(5)
                waited += 1
                ns = nodes(screen_xml())
                texts = [label(n) for n in ns if label(n)]
            log("    (waited %ds for the screen)" % (waited * 5))
            for t in texts:
                log("    text: %s" % t)
            if not texts:
                log("    STOP: the screen never came back")
                break

        if not ns:
            # A spinner or a transition dumps nothing; give the app time before giving up.
            waited = 0
            while not ns and waited < 6:
                time.sleep(5)
                waited += 1
                ns = nodes(screen_xml())
            if not ns:
                log("    (no ui nodes after waiting)")
                break
            texts = [label(n) for n in ns if label(n)]
            log("    (screen came back after %ds)" % (waited * 5))
            for t in texts:
                log("    text: %s" % t)
        joined = " ".join(texts).lower()

        # the daily reminder screen only moves on "Maybe later"; the wide bottom button sets a reminder
        if "practice reminder" in joined or ("set reminder" in joined and "maybe later" in joined):
            got = tap_by(["maybe later", "not now", "skip"], ns)
            log("    tap: %s" % got)
            time.sleep(5)
            after = " ".join(label(n) for n in nodes(screen_xml())).lower()
            if "maybe later" in after:
                log("    (reminder screen did not move; pressing back)")
                run(["shell", "input", "keyevent", "4"])
                time.sleep(4)
                after = " ".join(label(n) for n in nodes(screen_xml())).lower()
            if "maybe later" in after:
                log("    (still on the reminder; reopening the app)")
                run(["shell", "am", "start", "-n", "com.loora.app/.MainActivityDefault"])
                time.sleep(10)
            shot("signup-%02d" % step)
            continue

        # a testimonial video gate: Continue does not answer until the clip is played
        if "millions of learners" in joined or "got it covered" in joined:
            size = run(["shell", "wm", "size"]).stdout.decode("utf-8", "replace")
            m = re.search(r"(\d+)x(\d+)", size)
            w, h = (int(m.group(1)), int(m.group(2))) if m else (1080, 2340)
            if not STATE.get("video_played"):
                STATE["video_played"] = 1
                run(["shell", "input", "tap", str(w // 2), str(int(h * 0.42))])
                log("    tapped the video play button; waiting 25s")
                time.sleep(25)
            got = tap_by(["continue"], ns)
            log("    tap: %s" % got)
            time.sleep(6)
            after = " ".join(label(n) for n in nodes(screen_xml())).lower()
            if "millions of learners" in after:
                log("    (still there; pressing system back)")
                run(["shell", "input", "keyevent", "4"])
                time.sleep(4)
                after = " ".join(label(n) for n in nodes(screen_xml())).lower()
            if "millions of learners" in after:
                log("    (still there; swiping up, then the bottom button)")
                run(["shell", "input", "swipe", str(w // 2), str(int(h * 0.8)), str(w // 2), str(int(h * 0.35)), "300"])
                time.sleep(3)
                run(["shell", "input", "tap", str(w // 2), str(int(h * 0.93))])
                time.sleep(6)
                after = " ".join(label(n) for n in nodes(screen_xml())).lower()
            if "millions of learners" in after:
                log("    (still there; force stopping and reopening the app)")
                run(["shell", "am", "force-stop", "com.loora.app"])
                time.sleep(3)
                run(["shell", "am", "start", "-n", "com.loora.app/.MainActivityDefault"])
                time.sleep(18)
                shot("signup-%02d" % step)
                log("    reopened the app; leaving the walk for the paid probe")
                break
            shot("signup-%02d" % step)
            continue

        key = "|".join(texts)
        repeated = key in seen
        if repeated:
            log("    (same screen as before)")
        seen.add(key)
        if repeated:
            # the screen did not move: pick the first answer it offers, then press the wide
            # button at the bottom of the screen
            option = None
            header = texts[0] if texts else ""
            for n in ns:
                lab = label(n)
                if not lab or len(lab) >= 40:
                    continue
                if lab == header or lab.lower() == "continue":
                    continue
                if lab.endswith("?") or len(lab) > 28:
                    continue
                if any(bad in lab.lower() for bad in AVOID):
                    continue
                option = n
                break
            dismissed = tap_by(["maybe later", "not now", "skip"], ns)
            if dismissed:
                log("    dismissed with: %s" % dismissed)
                time.sleep(4)
                shot("signup-%02d" % step)
                continue
            if option:
                tap(option)
                log("    selected option: %s" % label(option))
                time.sleep(2)
            size = run(["shell", "wm", "size"]).stdout.decode("utf-8", "replace")
            m = re.search(r"(\d+)x(\d+)", size)
            if m:
                run(["shell", "input", "tap", str(int(m.group(1)) // 2), str(int(int(m.group(2)) * 0.92))])
                log("    tap: continue at bottom")
            time.sleep(4)
            shot("signup-%02d" % step)
            continue

        joined = " ".join(texts).lower()

        # Compose text fields carry their placeholder as a label, not as an EditText hint.
        if ("sign up" in joined or "create your account" in joined) and not STATE["email_entered"]:
            got = tap_field(["enter your email address", "email address"], ns)
            if got:
                time.sleep(1)
                type_text(STATE["email"])
                STATE["email_entered"] = 1
                log("    typed the email into: %s" % got)
                time.sleep(1)
                got2 = tap_field(["create your password", "your password"], ns)
                if got2:
                    time.sleep(1)
                    type_text(STATE["password"])
                    STATE["pw_entered"] = 1
                    log("    typed the password into: %s" % got2)
                time.sleep(1)
                shot("signup-%02d" % step)
                continue

        if ("verif" in joined or "enter the code" in joined or "confirmation code" in joined) and not STATE["code_entered"]:
            log("    waiting for the mail to arrive")
            code = None
            for _ in range(12):
                time.sleep(5)
                code = find_code(messages())
                if code:
                    break
            if code:
                got = tap_field(["code", "digit"], ns)
                if got:
                    time.sleep(1)
                    type_text(code)
                    STATE["code_entered"] = 1
                    log("    typed the code from the mailbox into: %s" % got)
                    time.sleep(1)
                    got2 = tap_by(["verify", "confirm", "continue", "submit"], ns)
                    log("    tap: %s" % got2)
                    time.sleep(4)
                    shot("signup-%02d" % step)
                    continue
            else:
                log("    no code in the mailbox yet")

        # a verification field first, then the mailbox
        edit = fields(ns)
        code = None
        if edit and ("code" in " ".join((n["hint"] + " " + n["text"]).lower() for n in edit)
                     or "verif" in " ".join(texts).lower()):
            if not STATE["code_sent"]:
                log("    waiting for the mail to arrive")
                for _ in range(12):
                    time.sleep(5)
                    code = find_code(messages())
                    if code:
                        break
                STATE["code_sent"] = 1
            if code:
                tap(edit[0]); time.sleep(1); type_text(code); time.sleep(1)
                STATE["code_entered"] = 1
                log("    typed the code from the mailbox")
                got = tap_by(["verify", "confirm", "continue", "submit"], ns)
                log("    tap: %s" % got)
                time.sleep(4); shot("signup-%02d" % step); continue
            log("    no code in the mailbox yet")

        if "continue with email" in " ".join(texts).lower() and not STATE["email_entered"]:
            got = tap_by(["continue with email"], ns)
            log("    tap: %s" % got)
            time.sleep(4); shot("signup-%02d" % step); continue

        if edit and STATE["email"] and not STATE["email_entered"]:
            for n in edit:
                hint = (n["hint"] + " " + n["text"]).lower()
                if any(k in hint for k in ("email", "mail", "e-mail")):
                    tap(n); time.sleep(1); type_text(STATE["email"]); time.sleep(1)
                    STATE["email_entered"] = 1
                    log("    typed the email")
            got = tap_by(["continue", "next", "sign up", "create account"], ns)
            log("    tap: %s" % got)
            time.sleep(4); shot("signup-%02d" % step); continue

        if edit and STATE["email_entered"] and not STATE["pw_entered"]:
            for n in edit:
                hint = (n["hint"] + " " + n["text"]).lower()
                if any(k in hint for k in ("password", "passcode")):
                    tap(n); time.sleep(1); type_text(STATE["password"]); time.sleep(1)
                    STATE["pw_entered"] = 1
                    log("    typed the password")
            got = tap_by(["continue", "next", "sign up", "create account"], ns)
            log("    tap: %s" % got)
            time.sleep(4); shot("signup-%02d" % step); continue

        if edit and not STATE["email_entered"]:
            tap(edit[0]); time.sleep(1); type_text(STATE["email"]); time.sleep(1)
            STATE["email_entered"] = 1
            log("    typed the email into the first field")
            got = tap_by(["continue", "next", "sign up", "create account"], ns)
            log("    tap: %s" % got)
            time.sleep(4); shot("signup-%02d" % step); continue

        # the topics screen wants at least three picks before continue does anything
        if "choose 3" in joined:
            picked = []
            for n in ns:
                lab = label(n)
                if not lab or len(lab) > 24 or lab.lower() == "continue":
                    continue
                if lab == texts[0] or lab.endswith("?"):
                    continue
                if any(bad in lab.lower() for bad in AVOID):
                    continue
                # the tile is the circle above its label, so tap there rather than on the text
                run(["shell", "input", "tap", str(n["cx"]), str(max(0, n["cy"] - 160))])
                picked.append(lab)
                time.sleep(1)
                if len(picked) == 3:
                    break
            log("    picked topics: %s" % ", ".join(picked))
            size = run(["shell", "wm", "size"]).stdout.decode("utf-8", "replace")
            m = re.search(r"(\d+)x(\d+)", size)
            if m:
                run(["shell", "input", "tap", str(int(m.group(1)) // 2), str(int(int(m.group(2)) * 0.92))])
                log("    tap: continue at bottom")
            time.sleep(4)
            shot("signup-%02d" % step)
            continue

        # answer the age question as an adult: the under 12 branch asks for parental consent
        if "how old are you" in joined:
            got = tap_field(["16", "25"], ns)
            if got:
                log("    selected: %s" % got)
                time.sleep(2)
                size = run(["shell", "wm", "size"]).stdout.decode("utf-8", "replace")
                m = re.search(r"(\d+)x(\d+)", size)
                if m:
                    run(["shell", "input", "tap", str(int(m.group(1)) // 2), str(int(int(m.group(2)) * 0.92))])
                    log("    tap: continue at bottom")
                time.sleep(4)
                shot("signup-%02d" % step)
                continue

        # the English variety question is a plain two option choice
        if "which english" in joined:
            got = tap_field(["american english", "british english"], ns)
            if got:
                log("    selected: %s" % got)
                time.sleep(2)
                size = run(["shell", "wm", "size"]).stdout.decode("utf-8", "replace")
                m = re.search(r"(\d+)x(\d+)", size)
                if m:
                    run(["shell", "input", "tap", str(int(m.group(1)) // 2), str(int(int(m.group(2)) * 0.92))])
                    log("    tap: continue at bottom")
                time.sleep(4)
                shot("signup-%02d" % step)
                continue

        # the avatar screen needs one of the pictures picked before continue does anything
        if "choose your avatar" in joined:
            size = run(["shell", "wm", "size"]).stdout.decode("utf-8", "replace")
            m = re.search(r"(\d+)x(\d+)", size)
            if m:
                w, h = int(m.group(1)), int(m.group(2))
                x, y = int(w * 0.19), int(h * 0.48)
                run(["shell", "input", "tap", str(x), str(y)])
                log("    avatar tap at %d,%d of %dx%d" % (x, y, w, h))
                time.sleep(3)
                # the continue button on this screen is the wide one at the bottom
                run(["shell", "input", "tap", str(w // 2), str(int(h * 0.92))])
                log("    tap: continue at bottom")
                time.sleep(4)
                shot("signup-%02d" % step)
                continue

        # the app asks for a name in English before it lets the flow continue
        if "enter your name" in joined and not STATE.get("name_entered"):
            got = tap_field(["enter your name", "name"], ns)
            if got:
                time.sleep(1)
                type_text("TestUser")
                STATE["name_entered"] = 1
                log("    typed the name into: %s" % got)
                time.sleep(1)
                got2 = tap_by(["continue"], ns)
                log("    tap: %s" % got2)
                time.sleep(4)
                shot("signup-%02d" % step)
                continue

        # picking a non English native language offers to switch the app's own language
        if "keep english" in joined:
            got = tap_field(["keep english"], ns)
            log("    tap: %s" % got)
            time.sleep(3)
            shot("signup-%02d" % step)
            continue

        # the native language question comes right after the account is created
        if "what's your" in joined or "native language" in joined or ("language" in joined and "|" in joined):
            got = tap_field(["search languages"], ns)
            if got:
                time.sleep(1)
                type_text("Arabic")
                time.sleep(3)
                pick = tap_field(["arabic"], nodes(screen_xml()))
                log("    searched Arabic, picked: %s" % pick)
                if pick:
                    time.sleep(4)
                    shot("signup-%02d" % step)
                    continue
            got = tap_field(["arabic"], ns)
            if not got:
                for n in ns:
                    if "|" in label(n):
                        tap(n)
                        got = label(n)
                        break
            if got:
                log("    tap: %s" % got)
                time.sleep(4)
                shot("signup-%02d" % step)
                continue

        got = tap_by(FORWARD, ns)
        if got is None:
            # a link in the mailbox may finish the verification
            msgs = messages()
            links = [u for _, _, ls in msgs for u in ls]
            if links and not STATE["opened_link"]:
                STATE["opened_link"] = 1
                log("    opening the link from the mail: %s" % links[0][:90])
                run(["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", links[0]])
                time.sleep(6)
                run(["shell", "am", "start", "-n", "com.loora.app/.MainActivityDefault"])
                time.sleep(5)
                shot("signup-%02d" % step)
                continue
            options = [n for n in ns
                       if label(n) and len(label(n)) < 60
                       and not any(bad in label(n).lower() for bad in AVOID)]
            if options and any(w in joined for w in ("what", "which", "choose", "select", "pick", "goal", "level", "why")):
                tap(options[0])
                log("    tapped option: %s" % label(options[0]))
                time.sleep(4)
                shot("signup-%02d" % step)
                continue
            log("    STOP: nothing to tap on this screen")
            break
        log("    tap: %s" % got)
        time.sleep(4)
        shot("signup-%02d" % step)
    log("--- final screen")
    for t in [label(n) for n in nodes(screen_xml()) if label(n)]:
        log("    text: %s" % t)
    log("--- signup done")
    if os.environ.get("PAID_PROBE", "true") == "true":
        paid_probe()


main()
