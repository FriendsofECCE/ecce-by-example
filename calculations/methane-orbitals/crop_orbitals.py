#!/usr/bin/env python3
"""Cut every methane orbital picture to one box, so all are the same size.

    python3 crop_orbitals.py <png dir> [suffix]

The pictures come from one molecule and one camera zoom, so they are already
on one scale; this only removes the white border, using the union of all the
pictures' content so no orbital is cut and none is enlarged relative to
another.
"""
import glob, os, sys
from PIL import Image, ImageChops

PNG = os.path.abspath(sys.argv[1])
SUF = sys.argv[2] if len(sys.argv) > 2 else ".ecce-9.6.0"
files = sorted(f for f in glob.glob(os.path.join(PNG, "methane-*%s.png" % SUF)))
box = None
for f in files:
    im = Image.open(f).convert("RGB")
    bg = Image.new("RGB", im.size, (255, 255, 255))
    b = ImageChops.difference(im, bg).convert("L").point(lambda v: 255 if v > 8 else 0).getbbox()
    box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]),
                                 max(box[2], b[2]), max(box[3], b[3]))
w, h = Image.open(files[0]).size
m = int(0.03 * max(box[2] - box[0], box[3] - box[1]))
box = (max(0, box[0] - m), max(0, box[1] - m), min(w, box[2] + m), min(h, box[3] + m))
for f in files:
    Image.open(f).convert("RGB").crop(box).save(f)
print("cropped %d pictures to %s" % (len(files), box))
