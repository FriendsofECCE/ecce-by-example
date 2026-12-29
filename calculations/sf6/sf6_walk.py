"""Chapter "Molecular orbital diagrams from a calculation" (SF6): the reader's
route in a real ECCE session, driven only by ECCE's own hooks
(ECCE_TEST_ORGANIZER, ECCE_BUILDER_SCRIPT, ECCE_CALCED_SCRIPT, ECCE_TEST_CALCED).
New ECCE-QM calculation -> Builder: Add from SMILES FS(F)(F)(F)(F)F, Clean,
Save -> Calculation Editor: RDFT B3LYP def2-SVP Geometry -> Launch on this
computer -> Viewer: MO Diagram at S1, MOs panel surfaces (90 % preset).
Runs under run-offload.sh ... run (cwd = the sha's checkout, ECCE_TEST_HOME and
ECCE_TEST_WRAPPERS set).   usage: sf6_walk.py STATE OUT
"""
import os, sys, time, shutil, subprocess, threading, re, glob

STATE, OUT = [os.path.abspath(a) for a in sys.argv[1:3]]
SRC = os.getcwd()
T = os.path.join(SRC, "tests", "apps"); sys.path.insert(0, T)
INSTALL = os.environ["ECCE_TEST_HOME"]; WRAPPERS = os.environ["ECCE_TEST_WRAPPERS"]
os.environ["ECCE_TEST_ANY_BUILD"] = "1"; os.environ["ECCE_TEST_XDISPLAYS"] = "150-199"
BASIS = os.environ.get("SF6_BASIS", "def2-SVP")   # 6-31G: no d functions on S
import isolate, xdisplay  # noqa: E402

STOPALL = False

shutil.rmtree(STATE, ignore_errors=True); os.makedirs(STATE); os.makedirs(OUT, exist_ok=True)
settings = isolate.apply(INSTALL, STATE)
os.environ["ECCE_NO_REAP"] = "1"; os.environ["GTK_THEME"] = "Adwaita"
data = os.path.join(STATE, "data"); L = os.path.join(data, "users", "local")
os.makedirs(L); os.environ["ECCE_LOCAL_DATA"] = data
META = os.path.join(SRC, "tools", "screenshots", "data", "project.ecce-meta")


def folder(*parts):
    d = L
    for p in parts:
        d = os.path.join(d, p); os.makedirs(d, exist_ok=True)
        if not os.path.exists(os.path.join(d, ".ecce-meta")):
            shutil.copy(META, os.path.join(d, ".ecce-meta"))
    return d


PROJ = folder("SF6")
URL = lambda p: "file://" + p
CMD = os.path.join(STATE, "org.cmd"); SCR = os.path.join(STATE, "viewer.scr")
CSCR = os.path.join(STATE, "calced.scr"); CED = os.path.join(STATE, "calced.cmd")
for f in (CMD, SCR, CSCR, CED):
    open(f, "w").close()
os.environ["ECCE_TEST_ORGANIZER"] = CMD
os.environ["ECCE_BUILDER_SCRIPT"] = SCR
os.environ["ECCE_BUILDER_SCRIPT_EACH"] = "1"
os.environ["ECCE_CALCED_SCRIPT"] = CSCR
os.environ["ECCE_TEST_CALCED"] = CED
LOG = os.path.join(STATE, "ecce.log")
REPORT = open(os.path.join(OUT, "report.txt"), "w")
DISP = None
RELEASED = set()


def say(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); REPORT.write(s + "\n"); REPORT.flush()


def logtext():
    try:
        return open(LOG, errors="replace").read()
    except OSError:
        return ""


def xshot(name, wait=1.5):
    time.sleep(wait)
    subprocess.run(["xwd", "-root", "-silent", "-display", DISP, "-out", os.path.join(OUT, name + ".xwd")])
    say("  [shot]", name)


def shooter(stop):
    while not stop.is_set():
        for f in sorted(os.listdir(STATE)):
            if not f.endswith(".ready"):
                continue
            n = f[:-6]
            if n.startswith("hold-"):
                if n[5:].rsplit("-", 1)[0] not in RELEASED:
                    continue
            else:
                xshot(n)
            os.remove(os.path.join(STATE, f)); open(os.path.join(STATE, n + ".go"), "w").close()
        time.sleep(0.3)


def hook(path, prefix, c, timeout):
    start = len(logtext())
    with open(path, "a") as f:
        f.write(c + "\n")
    pre = prefix + c + ": "
    end = time.time() + timeout
    while time.time() < end:
        for line in logtext()[start:].splitlines():
            if line.startswith(pre):
                out = line[len(pre):]
                say("  %s %s => %s" % (prefix.split("_")[-1], c.replace(L, "~L"), out.replace(L, "~L")[:3000]))
                return out
        time.sleep(0.3)
    say("  hook", c, "=> TIMEOUT"); return None


org = lambda c, timeout=120: hook(CMD, "ECCE_TEST_ORGANIZER: ", c, timeout)
ced = lambda c, timeout=60: hook(CED, "ECCE_TEST_CALCED: ", c, timeout)


def waitlog(pat, start, timeout=240):
    end = time.time() + timeout
    while time.time() < end:
        if pat in logtext()[start:]:
            return True
        time.sleep(0.5)
    say("  TIMEOUT waiting for", pat); return False


def toollines(start):
    keys = ("BUILDER:", "ECCE_BUILDER_SCRIPT:", "CALCED", "ECCE_CALCED_SCRIPT:", "MOPANEL", "MODIAGRAM")
    return [l.replace(L, "~L") for l in logtext()[start:].splitlines() if l.startswith(keys)]


def state(calc):
    try:
        t = open(os.path.join(calc, ".ecce-meta"), errors="replace").read()
    except OSError:
        return "?"
    s = [l.split("\t")[-1].strip() for l in t.splitlines() if "ecce:state" in l]
    return s[-1] if s else "?"


def mocomp(calc, *args):
    env = dict(os.environ, **{k: str(v) for k, v in settings.items()})
    exe = os.path.join(settings["ECCE_HOME"], "bin", "ecce-mocomp")
    if not os.path.exists(exe):
        exe = os.path.join(WRAPPERS, "ecce-mocomp")
    r = subprocess.run([exe, calc] + list(args), env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, timeout=300)
    return r.stdout


def steps():
    say("== host", os.uname().nodename, "cores", os.cpu_count())
    say("== N1 File > New > ECCE-QM calculation in project SF6")
    org("select " + URL(PROJ)); time.sleep(2)
    org("newmenu " + URL(PROJ), 20)
    before = set(os.listdir(PROJ))
    # The editor opens on a new calculation: its script builds first (Builder
    # button), then sets the method, saves and opens the Launch panel.
    open(SCR, "w").write("\n".join([
        "wait 5000", "menustate Add from SMILES...", "smiles FS(F)(F)(F)(F)F", "wait 3000",
        "coords", "symmetry", "shot B1-after-smiles", "clean", "wait 4000", "coords", "symmetry",
        "shot B2-after-clean", "saveimage %s/structure-builder.png 2 white" % OUT,
        "savemenu", "wait 3000", "savestate", "shot B3-saved", "quit"]) + "\n")
    holds = lambda p, n: ["shot hold-%s-%d" % (p, k) for k in range(1, n + 1)]
    open(CSCR, "w").write("\n".join(
        ["wait 4000", "shot CE0-editor-new", "info", "code-state", "tool Builder"] + holds("builder", 8) + [
         "wait 3000", "info", "wait 1500", "basis " + BASIS, "wait 1500",
         "runtype Geometry", "wait 1500", "details theory", "wait 4000", "shot CE1-theory-details",
         "guivalue ES.Theory.DFT.XCFunctionals", "close-details", "wait 1500", "info",
         "button save", "wait 4000", "shot CE2-saved", "info",
         "button launch", "wait 6000", "shot CE3-launch-panel"] + holds("launch", 30)) + "\n")
    st = len(logtext())
    org("new %s ecceqm_es" % URL(PROJ)); time.sleep(3)
    new = sorted(set(os.listdir(PROJ)) - before); say("  new calculation:", new)
    if not new:
        say("  NO calculation made"); return
    calc = os.path.join(PROJ, new[0])
    org("tablabels")
    if not waitlog("ECCE_CALCED_SCRIPT: tool Builder", st, 120):
        org("select " + URL(calc)); time.sleep(1); org("toolsmenu " + URL(calc))
        org("toolsclick Electronic Structure Editor...")
    built = waitlog("ECCE_BUILDER_SCRIPT: quit", st, 500)
    say("  builder done:", built)
    RELEASED.add("builder")
    if not waitlog("ECCE_CALCED_SCRIPT: shot CE3-launch-panel", st, 400):
        for l in toollines(st): say("   ", l[:400])
        return
    time.sleep(6)
    for w in ("info", "machine", "machines", "procs", "procsmax", "threads", "memory", "state"):
        ced("setup launch get " + w)
    xshot("CE4-launch-panel-before-launch")
    for l in toollines(st):
        say("   ", l[:500])
    st2 = len(logtext())
    t0 = time.time()
    ced("setup launch go", 120)
    RELEASED.add("launch")
    last = None
    while time.time() - t0 < 4 * 3600:
        s = state(calc)
        if s != last:
            say("  %6.0f s state %s" % (time.time() - t0, s)); last = s
        if s.lower() in ("complete", "completed") and time.time() - t0 > 20:
            break
        # Any other end state (Unsuccessful, Failed, Killed, ...) stops the walk at once.
        if s.lower() not in ("ready", "created", "submitted", "pending", "queued", "running", "") and time.time() - t0 > 20:
            say("  ended %s: not Complete" % s); globals()["STOPALL"] = True
            break
        time.sleep(5)
    say("  WALL launch->%s %.0f s" % (last, time.time() - t0))
    xshot("CE5-editor-after-run")
    ced("setup results")
    for l in logtext()[st2:].splitlines():
        if "FAIL" in l or "rror" in l:
            say("   !", l[:300])
    org("closetools", 30); time.sleep(4)
    d = org("dialoginfo", 20)
    if d and d.startswith("modal"):
        org("answer no", 20); time.sleep(3)
    shutil.copytree(calc, os.path.join(OUT, "calc"), symlinks=True, dirs_exist_ok=True)
    if last is None or last.lower() != "complete":
        return

    say("== C composition (ecce-mocomp)")
    lst = mocomp(calc, "--list")
    open(os.path.join(OUT, "mocomp-list.txt"), "w").write(lst)
    say(lst[:6000])
    allmo = mocomp(calc, *sum([["--mo", str(n)] for n in range(1, 60)], []), "--by", "type,atom", "--tsv", "--min", "0.01")
    open(os.path.join(OUT, "mocomp-type.tsv"), "w").write(allmo)

    satoms = re.findall(r"BUILDER: atom (\d+) S ", logtext())
    sname = "S" + (satoms[-1] if satoms else "1")
    say("== V1 Viewer, MO Diagram, centre", sname)
    lines = ["wait 8000", "panel MO Diagram", "wait 25000", "modiagram md0 status 0", "shot V1-modiagram-automatic",
             "modipick mdS %s" % sname, "wait 25000", "modiagram mdS2 status 0", "shot V2-modiagram-S",
             "modiagram mdE export %s/modiagram-S-export.png 2" % OUT,
             "modiagram mdE2 export %s/modiagram-S-export.svg" % OUT,
             "modiagram ov overlaps 0", "modiagram hits hits 0"]
    lines += ["modiagram tip%d tip %d" % (n, n) for n in range(0, 40)]
    lines += ["wait 2000", "quit"]
    open(SCR, "w").write("\n".join(lines) + "\n")
    st = len(logtext())
    org("select " + URL(calc)); time.sleep(2)
    org("toolsmenu " + URL(calc))
    org("toolsclick Viewer...")
    waitlog("ECCE_BUILDER_SCRIPT: quit", st, 600)
    for l in toollines(st):
        if not l.startswith("BUILDER: atom "):
            say("   ", l[:600])
    for f in sorted(glob.glob(os.path.join(STATE, "*.txt"))):
        say("  --", os.path.basename(f), open(f, errors="replace").read()[:3000].replace("\n", " | "))
    org("closetools", 30); time.sleep(4)
    return calc


def orbitals(calc, picks):
    say("== V2 MOs panel surfaces", picks)
    lines = ["wait 8000", "panel MOs", "wait 6000", "mopreset 90", "background 1 1 1"]
    for tag, n in picks:
        lines += ["moselect %d" % n, "motable sel-%s" % tag, "mopanel compute", "wait 3000",
                  "gridfaces gf-%s" % tag, "rotate 25", "rotatex 20", "viewall",
                  "saveimage %s/mo-%s.png 2 white" % (OUT, tag), "rotatex -20", "rotate -25",
                  "shot V3-mos-%s" % tag]
    lines += ["wait 1000", "quit"]
    open(SCR, "w").write("\n".join(lines) + "\n")
    st = len(logtext())
    org("select " + URL(calc)); time.sleep(2)
    org("toolsclick Viewer...")
    waitlog("ECCE_BUILDER_SCRIPT: quit", st, 900)
    for l in toollines(st):
        if not l.startswith("BUILDER: atom "):
            say("   ", l[:600])
    for tag, n in picks:
        for p in ("sel-", "gf-"):
            f = os.path.join(STATE, p + tag + ".txt")
            say("  --", p + tag, open(f).read()[:1500].replace("\n", " | ") if os.path.exists(f) else "missing")
    org("closetools", 30); time.sleep(4)


def pick_orbitals():
    """a1g: occupied valence non-degenerate MO with the largest S s share;
    t1u: occupied three-fold set with the largest S p share; eg: highest
    occupied two-fold set; lumo. From ecce-mocomp --list and --by type."""
    mos = []
    for line in open(os.path.join(OUT, "mocomp-list.txt")):
        w = line.rstrip("\n").split("\t")
        if len(w) >= 3 and w[0].isdigit():
            mos.append((int(w[0]), float(w[1]), float(w[2]), w[3] if len(w) > 3 else ""))
    comp = {}
    for line in open(os.path.join(OUT, "mocomp-type.tsv")):
        w = line.rstrip("\n").split("\t")
        if len(w) >= 8 and w[1] == "type":
            el = re.match(r"([A-Z][a-z]?)", w[2]); el = el.group(1) if el else "?"
            key = (el, "spdf"[int(w[4])] if w[4].isdigit() and int(w[4]) < 4 else w[4])
            comp.setdefault(int(w[0]), {}).setdefault(key, 0.0)
            comp[int(w[0])][key] += float(w[7])
    groups = []
    for m in mos:
        if groups and abs(groups[-1][-1][1] - m[1]) < 2e-4 and (groups[-1][-1][2] > 0) == (m[2] > 0):
            groups[-1].append(m)
        else:
            groups.append([m])
    sh = lambda n, k: comp.get(n, {}).get(k, 0.0)
    say("  MO table: n E/Eh occ sym deg | S s, S p, S d, F")
    for g in groups:
        if -3.0 < g[0][1] < 1.0:
            n = g[0][0]
            say("  MO %s E=%.5f occ=%.2f sym=%s deg=%d | S s %.2f  S p %.2f  S d %.2f  F %.2f" % (
                "-".join(str(m[0]) for m in g), g[0][1], g[0][2], g[0][3], len(g),
                sh(n, ("S", "s")), sh(n, ("S", "p")), sh(n, ("S", "d")),
                sum(v for k, v in comp.get(n, {}).items() if k[0] == "F")))
    occ = [g for g in groups if g[0][2] > 0 and g[0][1] > -3.0]
    picks = []
    a = [g for g in occ if len(g) == 1]
    if a: picks.append(("a1g", max(a, key=lambda g: sh(g[0][0], ("S", "s")))[0][0]))
    t = [g for g in occ if len(g) == 3]
    if t: picks.append(("t1u", max(t, key=lambda g: sh(g[0][0], ("S", "p")))[0][0]))
    e = [g for g in occ if len(g) == 2]
    if e: picks.append(("eg", e[-1][0][0]))
    v = [g for g in groups if g[0][2] == 0]
    if v: picks.append(("lumo", v[0][0][0]))
    say("  picks", picks)
    return picks


def run():
    global DISP
    with xdisplay.Display(screen="1600x1000x24") as d:
        env = d.env(); DISP = env["DISPLAY"]; say("display", DISP)
        assert DISP not in (":0", ":3")
        wm = subprocess.Popen([sys.executable, os.path.join(T, "small_wm.py")], env=env)
        p = subprocess.Popen([os.path.join(WRAPPERS, "ecce")], env=env, stdout=open(LOG, "w"),
                             stderr=subprocess.STDOUT)
        stop = threading.Event(); th = threading.Thread(target=shooter, args=(stop,), daemon=True); th.start()
        try:
            for i in range(150):
                if "ECCE_TEST_ORGANIZER: tabs: " in logtext(): break
                if i % 10 == 0:
                    with open(CMD, "a") as f: f.write("tabs\n")
                time.sleep(2)
            time.sleep(5)
            calc = steps()
            if calc:
                picks = pick_orbitals()
                if picks:
                    orbitals(calc, picks)
        except Exception:
            import traceback; say("EXCEPTION", traceback.format_exc())
        finally:
            stop.set()
            subprocess.run([os.path.join(settings["ECCE_HOME"], "bin", "ecce-gateway-stop")], env=env, timeout=180)
            time.sleep(3)
            if p.poll() is None: p.terminate()
            wm.terminate()
            shutil.copy(LOG, os.path.join(OUT, "ecce.log"))


run()
if STOPALL:
    print("WALK FAILED: the calculation did not complete")
    sys.exit(3)
