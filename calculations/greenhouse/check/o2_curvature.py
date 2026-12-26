import subprocess,os,math
r0=None
for l in open("cli/O2/analytic.out"): pass
def E(r):
    open("cli/O2/pt.qmin","w").write(f"title pt\ncharge 0\nmultiplicity 3\nmethod b3lyp\nbasis 6-31G*\nruntype energy\ngeometry\n O 0 0 0\n O 0 0 {r:.6f}\nend\n")
    o=subprocess.run(["nice","-n","19","./qm-973","cli/O2/pt.qmin"],env=dict(os.environ,OMP_NUM_THREADS="2",ECCE_BASIS_DIR="/opt/ecce/data/admin/basissets"),capture_output=True,text=True).stdout
    return float([l.split()[1] for l in o.splitlines() if l.startswith("energy_total")][-1])
import numpy as np
r=np.array([1.195,1.205,1.215,1.225,1.235]); e=np.array([E(x) for x in r])
p=np.polyfit(r-1.215,e,4); d=np.polyder(p)
x=min(np.roots(d).real,key=abs); k=np.polyval(np.polyder(d),x)
mu=15.9949146/2*1822.888486; k*=0.529177210903**2
print("re",1.215+x,"w",math.sqrt(k/mu)*219474.6313)
