#!/usr/bin/env python3
"""Print the places in decompiled code where premium access is decided.

The question is narrow: does this build let a paid feature open without a subscription, and where
in the code does that happen. Everything printed is quoted from the decompiler output.
"""
import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/jd"
SKIP = ("presentation/SubscriptionState.java",)
PATTERNS = [
    ("forced premium state", re.compile(r"PremiumForFree")),
    ("premium check", re.compile(r"\b(isPremium|hasEntitlement|isSubscribed|isSubscriptionActive)\b\s*\(")),
    ("entitlement id", re.compile(r"entitlement", re.I)),
]


def files():
    for d, _, fs in os.walk(ROOT):
        for f in fs:
            if f.endswith(".java"):
                yield os.path.join(d, f)


def method_around(lines, idx, back=60, fwd=70):
    start = idx
    for i in range(idx, max(-1, idx - back), -1):
        if re.match(r"^ {4}\S.*\(.*\)\s*\{?\s*$", lines[i]):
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


def short(p):
    return p.replace(ROOT.rstrip("/") + "/", "")


def main():
    if not os.path.isdir(ROOT):
        print("no decompiled tree at", ROOT)
        return 1
    for title, pat in PATTERNS:
        found = []
        for p in files():
            if any(s in p for s in SKIP):
                continue
            try:
                lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
            except OSError:
                continue
            for i, line in enumerate(lines):
                if pat.search(line) and "JADX ERROR" not in line:
                    found.append((p, i))
        print("")
        print("=== %s: %d places" % (title, len(found)))
        shown = set()
        n = 0
        for p, i in found:
            key = (p, i // 25)
            if key in shown:
                continue
            shown.add(key)
            lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
            s, e = method_around(lines, i)
            print("")
            print("---- %s:%d" % (short(p), i + 1))
            for k in range(s, min(e, s + 26)):
                print("    %s" % lines[k])
            n += 1
            if n >= 5:
                break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
