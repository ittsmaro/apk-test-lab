#!/usr/bin/env python3
"""Print the places in decompiled code where premium access is decided.

The question is narrow: does this build let a paid feature open without a subscription, and where
in the code does that happen. Everything printed is quoted from the decompiler output.
"""
import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/jd"
HIT = re.compile(r"PremiumForFree|PremiumForFree\b|\bisPremium\b|hasEntitlement|isSubscribed|isSubscriptionActive|SubscriptionState\.", re.I)
GATE = re.compile(r"(isPremium|hasEntitlement|isSubscribed|SubscriptionState|entitlement)", re.I)
TRUE = re.compile(r"^\s*return true;\s*$")


def files():
    for d, _, fs in os.walk(ROOT):
        for f in fs:
            if f.endswith(".java"):
                yield os.path.join(d, f)


def method_around(lines, idx, back=80, fwd=90):
    start = idx
    for i in range(idx, max(-1, idx - back), -1):
        if re.match(r"^ {4}\S.*\(.*\)\s*\{?\s*$", lines[i]) or re.match(r"^ {4}(public|private|protected|static|final|synchronized)", lines[i]):
            start = i
            break
    depth = 0
    end = min(len(lines), start + fwd)
    for i in range(start, min(len(lines), start + fwd)):
        depth += lines[i].count("{") - lines[i].count("}")
        if i > start and depth <= 0:
            end = i + 1
            break
    return start, end


def short(path):
    return path.replace(ROOT.rstrip("/") + "/", "")


def main():
    if not os.path.isdir(ROOT):
        print("no decompiled tree at", ROOT)
        return 1
    hits = []
    unconditional = []
    for p in files():
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if HIT.search(line):
                hits.append((p, i, line.strip()))
            if TRUE.match(line) and GATE.search(os.path.basename(p)):
                unconditional.append((p, i, line.strip()))
    print("== files scanned:", sum(1 for _ in files()))
    print("== lines mentioning a subscription state:", len(hits))
    seen = set()
    shown = 0
    for p, i, line in hits:
        key = (p, i // 20)
        if key in seen:
            continue
        seen.add(key)
        lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
        s, e = method_around(lines, i)
        print("")
        print("---- %s:%d" % (short(p), i + 1))
        for n in range(s, min(e, s + 30)):
            print("    %s" % lines[n])
        shown += 1
        if shown >= 8:
            break
    print("")
    print("== unconditional 'return true;' inside a subscription or entitlement class:", len(unconditional))
    for p, i, line in unconditional[:10]:
        print("---- %s:%d  %s" % (short(p), i + 1, line))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
