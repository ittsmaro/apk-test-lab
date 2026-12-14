#!/usr/bin/env python3
"""What a third-party APK carries for payments and paywalls, read from the file without running it.

The question this answers is narrow: does the package contain a subscription or billing system at
all, and does it ship the wording of a paywall? Nothing here executes the app or contacts its
servers.
"""
import os
import re
import zipfile

APK = os.environ.get("APK_PATH", "/tmp/loora.apk")

# payment plumbing first, then the wording a paywall is made of
KEYS = [
    "com.android.billingclient", "billingclient", "billingresult", "com.android.vending.billing",
    "inappbilling", "revenuecat", "purchases", "customerinfo", "offeringpackage",
    "adapty", "qonversion", "superwall", "glassfy", "amazon.devicebilling",
    "stripe", "paddle",
    "subscribe", "subscription", "restore purchase", "free trial", "trial period",
    "per month", "per year", "per week", "paywall", "premium", "upgrade to",
    "unlock", "in-app purchase", "billed", "cancel anytime", "manage subscription",
]

ASCII = re.compile(rb"[\x20-\x7e]{4,}")
U16 = re.compile(rb"(?:[\x20-\x7e]\x00){4,}")


def runs(data):
    """A dex keeps its strings as ascii-ish bytes; a resource table may keep them as utf-16."""
    for m in ASCII.finditer(data):
        yield m.group().decode("ascii", "replace")
    for m in U16.finditer(data):
        yield m.group().decode("utf-16-le", "replace")


def main():
    if not os.path.exists(APK):
        print("no apk at", APK)
        return 1
    with zipfile.ZipFile(APK) as z:
        names = z.namelist()
        targets = [n for n in names
                   if n.endswith(".dex") or n in ("resources.arsc", "AndroidManifest.xml")]
        print("apk: %s (%d bytes, %d entries)" % (APK, os.path.getsize(APK), len(names)))
        for n in targets:
            print("entry: %-22s %d bytes" % (n, z.getinfo(n).file_size))
        counts = dict((k, 0) for k in KEYS)
        samples = dict((k, []) for k in KEYS)
        for n in targets:
            data = z.read(n)
            for s in runs(data):
                low = s.lower()
                for k in KEYS:
                    if k in low:
                        counts[k] += 1
                        if len(samples[k]) < 3 and len(s) < 150:
                            samples[k].append(s)
        print("")
        print("== hits, one per distinct string in the dex pools or the resource table")
        for k in KEYS:
            if counts[k]:
                print("%-26s %6d  %s" % (k, counts[k], " || ".join(samples[k])))
        zero = [k for k in KEYS if not counts[k]]
        print("")
        print("== no hits at all")
        print(", ".join(zero) if zero else "(none)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
