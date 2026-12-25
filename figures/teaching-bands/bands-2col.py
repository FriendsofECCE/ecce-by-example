#!/usr/bin/env python3
"""As bands.py, filled and empty in two colours, text for a picture 9 cm wide (scale 3).   bands-2col.py OUT"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ecce_session import Session, GENCHEM, snap_window
from PIL import Image
OUT = os.path.abspath(sys.argv[1])
W, H = 1248, 1056               # screen pixels, three to a point of the text; cut to the 1224 x 892 of bands.py
snap_window('Band Structure', W, H)
with Session('bandpics', OUT, 3, '3800x2400x24') as s:
    for n in ('aluminium', 'silicon', 'sodium_chloride'):
        c = s.stored(GENCHEM + 'metals-semiconductors-insulators/eccepw-%s_bands/stored/%s_bands' % (n, n), n)
        t, _ = s.builder(c, 'Band Structure', ['wait 6000', 'framesize 1260 780', 'columnwidth 380', 'bandwindow -15 10', 'wait 800', 'shot panel',
                         'bandcsv %s/%s-2col.csv' % (OUT, n), 'bandpng %s/%s-export.png' % (OUT, n), 'bandopen', 'wait 1500', 'shot window', 'quit'], n)
        im = Image.open('%s/%s-window.png' % (OUT, n)).convert('RGB')
        im.crop((12, 12, 1236, 904)).save('%s/%s-2col.png' % (OUT, n), dpi=(345.4,) * 2)      # 9 cm wide
        print(n, [l[:300] for l in t.splitlines() if re.search('unknown|band', l, re.I)][-8:])
