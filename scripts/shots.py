"""Print the run's screenshots into the log as small text, with a hash to check them by.

Nothing is uploaded anywhere: the repository is public, so the picture travels in the log only.
Long base64 lines get cut by the log, so the image is downscaled first and the text is wrapped
short, with its sha256 printed so a truncated copy is caught instead of trusted.
"""
import base64
import hashlib
import os
import sys

try:
    from PIL import Image
except ImportError:
    Image = None

def shot_names():
    """Keep the landmarks plus the newest screens: the end of the walk is what matters."""
    names = sorted(n[:-4] for n in os.listdir("out") if n.endswith(".png"))
    first = [n for n in names if n in ("01-launch", "02-second", "99-after-walk")]
    rest = [n for n in names if n not in first]
    return first + rest[-26:]
WIDTH = 420
WRAP = 96


def shrink(src, dst):
    if Image is None:
        return False
    im = Image.open(src).convert("RGB")
    if im.width > WIDTH:
        im = im.resize((WIDTH, round(im.height * WIDTH / im.width)), Image.LANCZOS)
    im.save(dst, "JPEG", quality=62, optimize=True)
    return True


def main():
    for name in shot_names():
        src = os.path.join("out", name + ".png")
        if not os.path.exists(src):
            continue
        dst = os.path.join("out", name + ".small.jpg")
        if not shrink(src, dst):
            print("skip %s: no pillow" % name)
            continue
        data = open(dst, "rb").read()
        b64 = base64.b64encode(data).decode()
        print("shot %s bytes=%d sha256=%s" % (name, len(data), hashlib.sha256(data).hexdigest()))
        for i in range(0, len(b64), WRAP):
            print(b64[i:i + WRAP])
        print("shot-end %s" % name)
        sys.stdout.flush()


main()
