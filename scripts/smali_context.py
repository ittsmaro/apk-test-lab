#!/usr/bin/env python3
"""Print the smali method that builds a premium subscription state.

The decompiler cannot read some of these methods, so the answer is read from the disassembly: the
branch that produces SubscriptionState$PremiumForFree is quoted whole.
"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/sm"
NEEDLE = sys.argv[2] if len(sys.argv) > 2 else "SubscriptionState$PremiumForFree"
MAX_METHODS = 3


def smali_files(root):
    for d, _, fs in os.walk(root):
        for f in fs:
            if f.endswith(".smali"):
                yield os.path.join(d, f)


def method_bounds(lines, idx):
    s = idx
    while s > 0 and not lines[s].startswith(".method"):
        s -= 1
    e = idx
    while e < len(lines) - 1 and not lines[e].startswith(".end method"):
        e += 1
    return s, e


def main():
    refs = []
    shown = 0
    for p in smali_files(ROOT):
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if NEEDLE not in text:
            continue
        rel = p.replace(ROOT.rstrip("/") + "/", "")
        refs.append(rel)
        if shown >= MAX_METHODS:
            continue
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if NEEDLE in line and ("new-instance" in line or "sget-object" in line):
                s, e = method_bounds(lines, i)
                print("")
                print("---- %s (method at line %d)" % (rel, s + 1))
                for k in range(s, min(e + 1, s + 150)):
                    print("  %s" % lines[k])
                shown += 1
                break
    print("")
    print("== files mentioning %s: %d" % (NEEDLE, len(refs)))
    for r in refs[:20]:
        print("   %s" % r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
