#!/usr/bin/env python3
"""Bands and density of states of Al, Si and NaCl (stored ECCE-PW examples), one energy range.   bands.py OUT"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ecce_session import Session, GENCHEM, snap_window
from PIL import Image
OUT = os.path.abspath(sys.argv[1])
W, H = 1240, 1000               # screen pixels, two to a point of the text
snap_window('Band Structure', W, H)
with Session('bandpics', OUT, 2, '2800x1900x24') as s:
    for n in ('aluminium', 'silicon', 'sodium_chloride'):
        c = s.stored(GENCHEM + 'metals-semiconductors-insulators/eccepw-%s_bands/stored/%s_bands' % (n, n), n)
        t, _ = s.builder(c, 'Band Structure', ['wait 6000', 'bandwindow -15 10', 'wait 800',
                         'bandcsv %s/%s.csv' % (OUT, n), 'bandopen', 'wait 1500', 'shot window', 'quit'], n)
        im = Image.open('%s/%s-window.png' % (OUT, n)).convert('RGB')
        im.crop((0, 0, W, H - 100)).save('%s/%s.png' % (OUT, n))      # without the row of buttons
        os.unlink('%s/%s-window.png' % (OUT, n))
        print(n, [l[:300] for l in t.splitlines() if re.search('unknown|band', l, re.I)][-8:])
