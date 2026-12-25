# Area taken by the added cholesterol, from ~/tmp/ecce/manual-cg/results.csv (15 runs) and Edholm & Nagle 2005, Table 1.
import csv, os, statistics as st
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
d = {}
for r in csv.DictReader(open(os.path.expanduser('~/tmp/ecce/manual-cg/results.csv'))):
    d.setdefault(int(r['CHOL']) // 2, []).append(float(r['area']))
a0 = st.mean(d[0])
n = sorted(d); total = [64 * st.mean(d[c]) for c in n]; err = [64 * st.stdev(d[c]) / 3**.5 for c in n]
alone = [(64 - c) * a0 for c in n]
plt.rcParams.update({'font.family': 'sans-serif', 'font.size': 9})
f, ax = plt.subplots(figsize=(4.7, 3.1))
ax.fill_between(n, alone, total, where=[t >= a for t, a in zip(total, alone)], interpolate=True, color='#d9d9d9', lw=0)
ax.plot(n, alone, '--', color='#555555', lw=1.4)
ax.errorbar(n, total, yerr=err, fmt='o-', color='#c05a00', lw=1.8, ms=5, capsize=2)
ax.text(18.7, 28.9, 'the leaflet', color='#c05a00'); ax.text(3.2, 25.3, 'its DPPC alone, if packed\nas without cholesterol', color='#444444', va='center')
ax.set(xlabel='cholesterol among the 64 molecules of a leaflet', ylabel='area of a leaflet / nm$^2$', xlim=(-.7, 27), ylim=(20, 37.5), xticks=n)
for s in ('top', 'right'): ax.spines[s].set_visible(False)
f.tight_layout(); f.savefig(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'area.pdf')); f.savefig('/tmp/claude-1000/s/598860673629/scratchpad/area.png', dpi=130)
