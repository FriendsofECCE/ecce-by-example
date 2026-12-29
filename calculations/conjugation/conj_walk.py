"""Chapter "Colour from conjugation": the reader's route in a real ECCE
session, driven only by ECCE's own hooks (ECCE_TEST_ORGANIZER,
ECCE_BUILDER_SCRIPT, ECCE_CALCED_SCRIPT, ECCE_TEST_CALCED).  ECCE-QM,
B3LYP/def2-SVP, all-trans polyenes:
  ethene C=C, butadiene C=CC=C, hexatriene C=C/C=C/C=C, octatetraene C=C/C=C/C=C/C=C
For each: G-<tag>  File > New ECCE-QM, Builder SMILES + Clean, Run type Geometry;
          X-<tag>  Organizer Duplicate with Final Geometry, Run type Energy,
                   Theory Details "Calculate excited states", 6 singlets, Full (TD-DFT).
Pictures: Viewer UV/Vis Spectrum panel of each X run; HOMO and LUMO of
octatetraene (MOs panel, 90 % preset, white background).
Report: HOMO/LUMO (eV), gap, excitations (eV, nm, f), brightest state below
6 eV, planarity / all-trans after Clean and after optimisation, wall times.
The Calculation Editor's script runs once per process, so every calculation
gets an ECCE session of its own.
Runs under run-offload.sh ... run.   usage: conj_walk.py STATE OUT
"""
import os
import signal, sys, time, shutil, subprocess, threading, re, glob, math

STATE, OUT = [os.path.abspath(a) for a in sys.argv[1:3]]
SRC = os.getcwd()
T = os.path.join(SRC, "tests", "apps"); sys.path.insert(0, T)
INSTALL = os.environ["ECCE_TEST_HOME"]; WRAPPERS = os.environ["ECCE_TEST_WRAPPERS"]
os.environ["ECCE_TEST_ANY_BUILD"] = "1"; os.environ["ECCE_TEST_XDISPLAYS"] = "150-199"
BASIS = os.environ.get("CONJ_BASIS", "def2-SVP")
import isolate, xdisplay  # noqa: E402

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


URL = lambda p: "file://" + p
CMD = os.path.join(STATE, "org.cmd"); SCR = os.path.join(STATE, "viewer.scr")
CSCR = os.path.join(STATE, "calced.scr"); CED = os.path.join(STATE, "calced.cmd")
os.environ["ECCE_TEST_ORGANIZER"] = CMD
os.environ["ECCE_BUILDER_SCRIPT"] = SCR
os.environ["ECCE_BUILDER_SCRIPT_EACH"] = "1"
os.environ["ECCE_CALCED_SCRIPT"] = CSCR
os.environ["ECCE_TEST_CALCED"] = CED
LOG = os.path.join(STATE, "ecce.log")
REPORT = open(os.path.join(OUT, "report.txt"), "w")
DISP = None; ENV = None; PROC = None; NSESS = 0
RELEASED = set()
RESULTS = {}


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
            try:
                os.remove(os.path.join(STATE, f))
            except OSError:
                pass
            open(os.path.join(STATE, n + ".go"), "w").close()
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
                say("  %s %s => %s" % (prefix.split("_")[-1], c.replace(L, "~L"), out.replace(L, "~L")[:1500]))
                return out
        time.sleep(0.3)
    say("  hook", c, "=> TIMEOUT"); return None


org = lambda c, timeout=120: hook(CMD, "ECCE_TEST_ORGANIZER: ", c, timeout)
ced = lambda c, timeout=60: hook(CED, "ECCE_TEST_CALCED: ", c, timeout)


def waitlog(pat, start, timeout=240):
    end = time.time() + timeout
    while time.time() < end:
        t = logtext()
        i = t.find(pat, start)
        if i >= 0:
            return i + len(pat)
        time.sleep(0.5)
    say("  TIMEOUT waiting for", pat); return None


def toollines(start, end=None):
    keys = ("BUILDER:", "ECCE_BUILDER_SCRIPT:", "CALCED", "ECCE_CALCED_SCRIPT:", "PLOTSHOT", "MOPANEL")
    return [l.replace(L, "~L") for l in logtext()[start:end].splitlines() if l.startswith(keys)]


def state(calc):
    try:
        t = open(os.path.join(calc, ".ecce-meta"), errors="replace").read()
    except OSError:
        return "?"
    s = [l.split("\t")[-1].strip() for l in t.splitlines() if "ecce:state" in l]
    return s[-1] if s else "?"


# ---------------------------------------------------------------- sessions
STOPALL = False


def start_ecce():
    global PROC, LOG, NSESS
    NSESS += 1
    LOG = os.path.join(STATE, "ecce-%02d.log" % NSESS)
    for f in (CMD, SCR, CSCR, CED):
        open(f, "w").close()
    ENV["ECCE_SESSION_ID"] = "walk-%d-%02d" % (os.getpid(), NSESS)
    ENV["ECCE_WALK_TAG"] = ENV["ECCE_SESSION_ID"]
    PROC = subprocess.Popen([os.path.join(WRAPPERS, "ecce")], env=ENV, start_new_session=True, stdout=open(LOG, "w"),
                            stderr=subprocess.STDOUT)
    for i in range(150):
        if "ECCE_TEST_ORGANIZER: tabs: " in logtext():
            break
        if i % 10 == 0:
            with open(CMD, "a") as f:
                f.write("tabs\n")
        time.sleep(2)
    time.sleep(5)


def _session_pids():
    """PIDs of my processes carrying this session's ECCE_WALK_TAG (ECCE sets its own ECCE_SESSION_ID)."""
    want = ("ECCE_WALK_TAG=" + ENV.get("ECCE_WALK_TAG", "?")).encode()
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit() or int(d) == os.getpid():
            continue
        try:
            if os.stat("/proc/" + d).st_uid != os.getuid():
                continue
            if want in open("/proc/%s/environ" % d, "rb").read().split(b"\0"):
                out.append(int(d))
        except OSError:
            pass
    return out


def stop_ecce():
    # The next session finds a gateway that outlived closetools and refuses
    # to start ("ECCE is already running"): end every process of this one.
    subprocess.run([os.path.join(settings["ECCE_HOME"], "bin", "ecce-gateway-stop")], env=ENV, timeout=180)
    for _ in range(30):
        if PROC.poll() is not None and not _session_pids():
            break
        time.sleep(1)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for p in _session_pids():
            try:
                os.kill(p, sig)
            except OSError:
                pass
        for _ in range(15):
            if not _session_pids():
                break
            time.sleep(1)
    left = _session_pids()
    if left:
        say("  ECCE processes left after the session:", left)
        globals()["STOPALL"] = True
    shutil.copy(LOG, os.path.join(OUT, os.path.basename(LOG)))


def session(fn, *a, **k):
    if STOPALL:
        say("  skipped after an earlier failure:", getattr(fn, "__name__", fn), a)
        return None
    start_ecce()
    try:
        return fn(*a, **k)
    except Exception:
        import traceback; say("EXCEPTION", traceback.format_exc())
    finally:
        stop_ecce()
        time.sleep(5)


HARTREE_EV = 27.211386
MOLS = [("C2", "ethene", "C=C", 16), ("C4", "butadiene", "C=CC=C", 30),
        ("C6", "hexatriene", "C=C/C=C/C=C", 44), ("C8", "octatetraene", "C=C/C=C/C=C/C=C", 58)]
CALCS = {}   # tag -> geometry calculation dir
CALC_WAIT = int(os.environ.get("CONJ_CALC_WAIT", "3000"))


# ---------------------------------------------------------------- geometry checks
def atoms_from_builder(text):
    """Last coords dump: [(el, x, y, z)] from 'BUILDER: atom n El x y z' lines (one dump = until the index restarts)."""
    at = re.findall(r"BUILDER: atom (\d+) (\S+) (\S+) (\S+) (\S+)", text)
    dumps, cur, prev = [], [], None
    for a in at:
        if cur and prev is not None and int(a[0]) <= prev:
            dumps.append(cur); cur = []
        prev = int(a[0])
        try:
            cur.append((re.sub(r"\d+$", "", a[1]), float(a[2]), float(a[3]), float(a[4])))
        except ValueError:
            pass
    if cur:
        dumps.append(cur)
    return dumps[-1] if dumps else []


def atoms_from_block(block):
    out = []
    for l in block.splitlines():
        m = re.match(r"^\s*(?:\d+\s+)?([A-Z][a-z]?)\d*\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)", l)
        if m:
            out.append((m.group(1), float(m.group(2)), float(m.group(3)), float(m.group(4))))
    return out


def sub(a, b):
    return [a[i] - b[i] for i in range(3)]


def cross(a, b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def dot(a, b):
    return sum(a[i]*b[i] for i in range(3))


def dihedral(p0, p1, p2, p3):
    b0, b1, b2 = sub(p0, p1), sub(p2, p1), sub(p3, p2)
    n = math.sqrt(dot(b1, b1)); b1n = [x / n for x in b1]
    v = sub(b0, [dot(b0, b1n) * x for x in b1n]); w = sub(b2, [dot(b2, b1n) * x for x in b1n])
    return math.degrees(math.atan2(dot(cross(b1n, v), w), dot(v, w)))


def plane_rms(pts):
    """RMS distance from the best plane (smallest eigenvector of the scatter matrix, by power iteration on the inverse-free route)."""
    c = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
    q = [sub(p, c) for p in pts]
    M = [[sum(v[i]*v[j] for v in q) for j in range(3)] for i in range(3)]
    tr = M[0][0] + M[1][1] + M[2][2] + 1e-9
    S = [[(tr if i == j else 0) - M[i][j] for j in range(3)] for i in range(3)]   # largest eigvec of S = smallest of M
    v = [0.3, 0.5, 0.8]
    for _ in range(200):
        v = [sum(S[i][j]*v[j] for j in range(3)) for i in range(3)]
        n = math.sqrt(dot(v, v)); v = [x / n for x in v]
    return math.sqrt(sum(dot(x, v) ** 2 for x in q) / len(q))


def check_geometry(label, atoms):
    if not atoms:
        say("  -- %s: no coordinates" % label); return None
    pts = [a[1:] for a in atoms]
    C = [i for i, a in enumerate(atoms) if a[0] == "C"]
    d = lambda i, j: math.dist(pts[i], pts[j])
    cc = sorted(d(i, j) for i in C for j in C if i < j)
    lim = cc[0] * 1.25 if cc else 0
    nb = {i: [j for j in C if j != i and d(i, j) < lim] for i in C}
    chain = []
    ends = [i for i in C if len(nb[i]) == 1]
    if ends:
        chain = [ends[0]]
        while True:
            nxt = [j for j in nb[chain[-1]] if j not in chain]
            if not nxt:
                break
            chain.append(nxt[0])
    bonds = [d(chain[k], chain[k + 1]) for k in range(len(chain) - 1)]
    dih = [dihedral(*[pts[chain[k + m]] for m in range(4)]) for k in range(len(chain) - 3)]
    rms = plane_rms(pts)
    trans = all(abs(abs(x) - 180) < 20 for x in dih)
    planar = rms < 0.05 * (cc[0] / 1.34 if cc else 1)
    say("  -- %s: %d atoms, chain %s, C-C bonds %s, C-C-C-C dihedrals %s, plane RMS %.4f (same unit as coords) => %s, %s" % (
        label, len(atoms), "-".join("C%d" % (i + 1) for i in chain), " ".join("%.3f" % b for b in bonds),
        " ".join("%.1f" % x for x in dih) or "-", rms, "planar" if planar else "NOT PLANAR",
        "all-trans" if trans else "NOT all-trans"))
    return dict(bonds=bonds, dih=dih, rms=rms, planar=planar, trans=trans)


# ---------------------------------------------------------------- calculations
def wait_run(tag, calc):
    st2 = len(logtext())
    t0 = time.time()
    golog = len(logtext())
    ced("setup launch go", 120)
    if "label=Launch anyway" in logtext()[golog:]:
        say("  the Launch button asks again (run-time warning): Launch anyway")
        ced("setup launch go", 120)
    RELEASED.add("launch" + tag)
    last = None
    ready_since = time.time()
    while time.time() - t0 < CALC_WAIT:
        s = state(calc)
        if s != last:
            say("  %6.0f s state %s" % (time.time() - t0, s)); last = s
        if s.lower() in ("complete", "completed") and time.time() - t0 > 20:
            break
        # Any other end state (Unsuccessful, Failed, Killed, ...) stops the walk at once.
        if s.lower() not in ("ready", "created", "submitted", "pending", "queued", "running", "") and time.time() - t0 > 20:
            say("  ended %s: not Complete" % s); globals()["STOPALL"] = True
            break
        if s.lower() != "ready":
            ready_since = None
        elif ready_since is not None and time.time() - ready_since > 180:
            say("  still Ready 180 s after Launch: not launched"); globals()["STOPALL"] = True
            break
        time.sleep(3)
    wall = time.time() - t0
    say("  WALL %s launch->%s %.0f s" % (tag, last, wall))
    RESULTS.setdefault(tag, {}).update(wall=wall, state=last)
    xshot("CE5-%s-editor-after-run" % tag)
    ced("setup results")
    for l in logtext()[st2:].splitlines():
        if "FAIL" in l or "rror" in l:
            say("   !", l[:300])
    org("closetools", 30); time.sleep(4)
    d = org("dialoginfo", 20)
    if d and d.startswith("modal"):
        org("answer no", 20); time.sleep(3)
    shutil.copytree(calc, os.path.join(OUT, "calc-" + tag), symlinks=True, dirs_exist_ok=True)
    harvest(tag, calc)
    return wall, last


def launch_panel(tag, st):
    if not waitlog("ECCE_CALCED_SCRIPT: shot CE3-%s-launch-panel" % tag, st, 400):
        for l in toollines(st):
            say("   ", l[:400])
        return False
    time.sleep(6)
    for w in ("info", "machine", "procs", "threads", "memory", "state"):
        ced("setup launch get " + w)
    for l in toollines(st):
        if l.startswith(("CALCED: guivalue", "CALCED: ES.Theory", "CALCED: ES.Runtype")) or "FAIL" in l:
            say("   ", l[:300])
    xshot("CE4-%s-launch-panel-before-launch" % tag)
    return True


def make_geo(mtag, name, smiles):
    tag = "G-" + mtag
    say("== %s: %s %s, ECCE-QM B3LYP/%s Geometry" % (tag, name, smiles, BASIS))
    proj = folder("Conjugation-" + name)
    org("select " + URL(proj)); time.sleep(2)
    before = set(os.listdir(proj))
    open(SCR, "w").write("\n".join([
        "wait 5000", "menustate Add from SMILES...", "smiles " + smiles, "wait 3000", "coords",
        "shot B1-%s-after-smiles" % mtag, "clean", "wait 4000", "symmetry", "wait 2000", "coords",
        "shot B2-%s-after-clean" % mtag, "saveimage %s/structure-%s.png 2 white" % (OUT, mtag),
        "savemenu", "wait 3000", "savestate", "quit"]) + "\n")
    holds = lambda p, n: ["shot hold-%s-%d" % (p, k) for k in range(1, n + 1)]
    lines = ["wait 4000", "shot CE0-%s-editor-new" % tag, "info", "code-state", "tool Builder"] + holds("b1" + tag, 10)
    lines += ["wait 3000", "basis " + BASIS, "wait 1500", "runtype Geometry", "wait 1500",
              "details theory", "wait 4000", "shot CE1-%s-theory-details" % tag,
              "guivalue ES.Theory.DFT.XCFunctionals", "guivalue ES.Theory.TDDFT.Use",
              "close-details", "wait 1500", "info",
              "button save", "wait 4000", "shot CE2-%s-saved" % tag, "info",
              "button launch", "wait 6000", "shot CE3-%s-launch-panel" % tag] + holds("launch" + tag, 30)
    open(CSCR, "w").write("\n".join(lines) + "\n")
    st = len(logtext())
    org("new %s ecceqm_es" % URL(proj)); time.sleep(3)
    new = sorted(set(os.listdir(proj)) - before - {".ecce-meta"}); say("  new calculation:", new)
    if not new:
        say("  NO calculation made"); globals()["STOPALL"] = True; return None
    calc = os.path.join(proj, new[0])
    if not waitlog("ECCE_CALCED_SCRIPT: tool Builder", st, 15):
        org("select " + URL(calc)); time.sleep(1); org("toolsmenu " + URL(calc))
        org("toolsclick Electronic Structure Editor...")
    q1 = waitlog("ECCE_BUILDER_SCRIPT: quit", st, 300)
    say("  builder done:", bool(q1))
    if q1:
        RESULTS.setdefault(tag, {})["clean"] = check_geometry("%s after SMILES + Clean" % name,
                                                              atoms_from_builder(logtext()[st:q1]))
    RELEASED.add("b1" + tag)
    if not launch_panel(tag, st):
        return None
    wall, last = wait_run(tag, calc)
    if last and last.lower() == "complete":
        CALCS[mtag] = calc
        RESULTS[tag]["final"] = check_geometry("%s after optimisation" % name,
                                               atoms_from_block(RESULTS[tag].get("geom", "")))
    return calc


def make_td(mtag, name, nelec):
    tag = "X-" + mtag
    geo = CALCS.get(mtag)
    if not geo:
        say("== %s skipped: no complete geometry" % tag); return
    say("== %s: %s, Duplicate with Final Geometry -> Energy + excited states (6, Full TD-DFT)" % (tag, name))
    proj = os.path.dirname(geo)
    org("select " + URL(proj)); time.sleep(2)
    before = set(os.listdir(proj))
    org("duplicate %s last" % URL(geo), 60); time.sleep(3)
    new = sorted(set(os.listdir(proj)) - before - {".ecce-meta"}); say("  duplicate:", new)
    if not new:
        say("  NO duplicate made"); return
    calc = os.path.join(proj, new[0])
    say("  duplicate state:", state(calc))
    holds = lambda p, n: ["shot hold-%s-%d" % (p, k) for k in range(1, n + 1)]
    lines = ["wait 4000", "shot CE0-%s-editor-duplicate" % tag, "info", "code-state",
             "runtype Energy", "wait 1500", "details theory", "wait 4000",
             "gui ES.Theory.TDDFT.Use 1", "gui ES.Theory.TDDFT.NStates 6",
             "gui ES.Theory.TDDFT.Spin Singlets",
             "gui ES.Theory.ECCEQM.ExcitedMethod Full (TD-DFT, TD-HF)", "wait 1000", "info", "wait 4000",
             "shot CE1-%s-theory-details" % tag,
             "guivalue ES.Theory.DFT.XCFunctionals", "guivalue ES.Theory.TDDFT.Use",
             "guivalue ES.Theory.TDDFT.NStates", "guivalue ES.Theory.TDDFT.Spin",
             "guivalue ES.Theory.ECCEQM.ExcitedMethod",
             "close-details", "wait 1500", "info",
             "button save", "wait 4000", "shot CE2-%s-saved" % tag, "info",
             "button launch", "wait 6000", "shot CE3-%s-launch-panel" % tag] + holds("launch" + tag, 30)
    open(CSCR, "w").write("\n".join(lines) + "\n")
    st = len(logtext())
    org("select " + URL(calc)); time.sleep(2)
    org("toolsmenu " + URL(calc))
    org("toolsclick Electronic Structure Editor...")
    if not launch_panel(tag, st):
        return
    inp = glob.glob(os.path.join(calc, "Inputs", "*")) + glob.glob(os.path.join(calc, "*.inp"))
    for f in inp[:3]:
        try:
            say("  -- input %s:\n%s" % (os.path.basename(f), "".join("     " + l for l in open(f, errors="replace").readlines()[:60])))
        except (OSError, IsADirectoryError):
            pass
    wall, last = wait_run(tag, calc)
    if last and last.lower() == "complete":
        uvvis_pictures(mtag, calc)


def viewer(calc, lines, timeout=600):
    open(SCR, "w").write("\n".join(lines + ["wait 1500", "quit"]) + "\n")
    st = len(logtext())
    org("select " + URL(calc)); time.sleep(2)
    org("toolsmenu " + URL(calc))
    org("toolsclick Viewer...")
    waitlog("ECCE_BUILDER_SCRIPT: quit", st, timeout)
    for l in toollines(st):
        if not l.startswith("BUILDER: atom "):
            say("   ", l[:600])
    org("closetools", 30); time.sleep(4)


def uvvis_pictures(mtag, calc):
    say("== V-%s Viewer: UV/Vis Spectrum panel" % mtag)
    viewer(calc, ["wait 8000", "background 1 1 1", "panel UV/Vis Spectrum", "wait 6000", "uvvis state",
                  "shot V1-%s-viewer-uvvis" % mtag,
                  "plotshot uvvis-%s 1000 700 UV/Vis Spectrum" % mtag, "uvvis state"])


def mo_pictures(mtag, nelec):
    calc = CALCS.get(mtag)
    if not calc:
        return
    homo = nelec // 2
    picks = [("homo", homo), ("lumo", homo + 1)]
    say("== M-%s Viewer: MOs panel, 90 %% preset, HOMO %d LUMO %d" % (mtag, homo, homo + 1))
    lines = ["wait 8000", "panel MOs", "wait 6000", "mopreset 90", "background 1 1 1"]
    for t, n in picks:
        lines += ["moselect %d" % n, "motable sel-%s-%s" % (mtag, t), "mopanel compute", "wait 3000",
                  "gridfaces gf-%s-%s" % (mtag, t), "rotate 25", "rotatex 20", "viewall",
                  "saveimage %s/mo-%s-%s.png 2 white" % (OUT, mtag, t), "rotatex -20", "rotate -25",
                  "shot V3-%s-mos-%s" % (mtag, t)]
    lines += ["plotshot mopanel-%s 500 700 MOs" % mtag]
    viewer(calc, lines, 900)
    for t, _ in picks:
        for p in ("sel-", "gf-"):
            f = os.path.join(STATE, "%s%s-%s.txt" % (p, mtag, t))
            say("  --", os.path.basename(f), open(f).read()[:1500].replace("\n", " | ") if os.path.exists(f) else "missing")


def prop(calc, name):
    p = os.path.join(calc, "Props", name)
    return open(p, errors="replace").read() if os.path.exists(p) else None


def block(text, name):
    b = re.findall(r"^begin %s\b[^\n]*\n(.*?)^end %s\b" % (name, name.split()[0]), text, re.S | re.M)
    return b[-1] if b else ""


def harvest(tag, calc):
    out = glob.glob(os.path.join(calc, "Outputs", "*.qmout")) + glob.glob(os.path.join(calc, "*.qmout"))
    text = open(out[0], errors="replace").read() if out else ""
    r = RESULTS.setdefault(tag, {})
    r["E"] = re.findall(r"^energy_total\s+(\S+)", text, re.M)
    say("  -- %s qmout %s: energy_total %s" % (tag, os.path.basename(out[0]) if out else "MISSING", r["E"][-2:]))
    orb = re.findall(r"^begin orbitals (?:restricted|alpha)[^\n]*\n(.*?)^end orbitals", text, re.S | re.M)
    rows = []
    for l in (orb[-1] if orb else "").splitlines():
        f = l.split()
        try:
            rows.append((int(f[0]), float(f[1]), float(f[2])))
        except (ValueError, IndexError):
            pass
    occ = [x for x in rows if x[2] > 0.5]; vir = [x for x in rows if x[2] <= 0.5]
    if occ and vir:
        h, lu = max(occ, key=lambda x: x[1]), min(vir, key=lambda x: x[1])
        r["homo"], r["lumo"] = h[1] * HARTREE_EV, lu[1] * HARTREE_EV
        say("  -- orbitals: %d rows; HOMO (row %d) %.4f Eh = %.3f eV; LUMO (row %d) %.4f Eh = %.3f eV; gap %.3f eV" % (
            len(rows), h[0], h[1], r["homo"], lu[0], lu[1], r["lumo"], r["lumo"] - r["homo"]))
    exc = block(text, "excited_states")
    if exc:
        say("  -- excited_states block (raw):")
        for l in exc.splitlines()[:12]:
            say("     ", l)
        st = []
        for l in exc.splitlines():
            f = l.split()
            try:
                ev, osc = float(f[3]), float(f[5])
            except (ValueError, IndexError):
                continue
            st.append((f[0], ev, 1239.84198 / ev, osc))
        r["exc"] = st
        for m in re.findall(r"^excited_states_\S+.*$", text, re.M)[:6]:
            say("     ", m)
    for k in ("TE", "EXCIENERGY", "EXCIOSC"):
        v = prop(calc, k)
        if v or k == "TE":
            say("  -- Props/%s: %s" % (k, (v or "missing").strip().replace("\n", " | ")[:400]))
    geoms = re.findall(r"^begin geometry[^\n]*\n(.*?)^end geometry", text, re.S | re.M)
    r["geom"] = geoms[-1].strip() if geoms else ""
    hdr = re.findall(r"^begin geometry[^\n]*", text, re.M)
    if r["geom"]:
        say("  -- final geometry (%s):\n%s" % (hdr[-1] if hdr else "", "\n".join("     " + l for l in r["geom"].splitlines())))


def summary():
    say("\n== SUMMARY (ECCE-QM B3LYP/%s; TD-DFT full, 6 singlets)" % BASIS)
    say("  %-13s %-8s %-8s %-7s  %-24s %-24s %s" % ("molecule", "HOMO/eV", "LUMO/eV", "gap/eV",
                                                    "wall G / X (s)", "planar/all-trans clean|opt", "brightest < 6 eV"))
    for mtag, name, smi, ne in MOLS:
        g, x = RESULTS.get("G-" + mtag, {}), RESULTS.get("X-" + mtag, {})
        src = x if "homo" in x else g
        fl = lambda c: ("%s/%s" % ("y" if c["planar"] else "N", "y" if c["trans"] else "N")) if c else "?"
        exc = x.get("exc", [])
        br = max([e for e in exc if e[1] < 6.0], key=lambda e: e[3], default=None)
        say("  %-13s %-8s %-8s %-7s  %-24s %-24s %s" % (
            name, "%.3f" % src["homo"] if "homo" in src else "?", "%.3f" % src["lumo"] if "lumo" in src else "?",
            "%.3f" % (src["lumo"] - src["homo"]) if "homo" in src else "?",
            "%s %s / %s %s" % ("%.0f" % g["wall"] if g.get("wall") else "?", g.get("state"),
                               "%.0f" % x["wall"] if x.get("wall") else "?", x.get("state")),
            "%s | %s" % (fl(g.get("clean")), fl(g.get("final"))),
            "state %s %.3f eV %.1f nm f=%.4f" % br if br else "-"))
        if "homo" in g and "homo" in x:
            say("  %-13s (geometry run: HOMO %.3f LUMO %.3f)" % ("", g["homo"], g["lumo"]))
        for e in exc:
            say("  %-13s   S%s  %.3f eV  %.1f nm  f=%.4f" % ("", e[0], e[1], e[2], e[3]))


LABELS = """
== CONTROLS USED (exact labels, from the source at this commit)
Organizer: File > New > ECCE-QM calculation (hook "new ... ecceqm_es"); Tools menu (calculation selected) >
  "Electronic Structure Editor..." and "Viewer..."; Edit menu "Duplicate with Final Geometry" (hook "duplicate URL last").
Builder: Tools > "Add from SMILES..."; Clean; File > Save.
Calculation Editor: Basis set quick pick "def2-SVP"; Run type "Geometry" (G runs), "Energy" (X runs);
  Theory DFT, functional B3LYP (default; guivalue ES.Theory.DFT.XCFunctionals); "Details..." beside Theory;
  box "Excited States": check box " Calculate excited states" [ES.Theory.TDDFT.Use], "Number of states:" 6
  [ES.Theory.TDDFT.NStates, default 10], "Spin:" "Singlets" [ES.Theory.TDDFT.Spin], "Method:"
  "Full (TD-DFT, TD-HF)" [ES.Theory.ECCEQM.ExcitedMethod; default "Tamm-Dancoff (TDA, CIS)"];
  note under it: "Open shells: unrestricted only, one list of states. No solvent, no IVO orbitals."
  Save, Launch (Launch panel, this computer, "Launch").
Viewer: property panel "UV/Vis Spectrum" (group "Electronic spectra"); "MOs" panel, Start at "90 %" preset, Compute.
"""


def run():
    global DISP, ENV
    with xdisplay.Display(screen="1600x1000x24") as d:
        ENV = d.env(); DISP = ENV["DISPLAY"]; say("display", DISP)
        assert DISP not in (":0", ":3")
        say("== host", os.uname().nodename, "cores", os.cpu_count(), "basis", BASIS)
        wm = subprocess.Popen([sys.executable, os.path.join(T, "small_wm.py")], env=ENV)
        stop = threading.Event(); th = threading.Thread(target=shooter, args=(stop,), daemon=True); th.start()
        try:
            only = os.environ.get("CONJ_ONLY", "").split()
            for mtag, name, smi, ne in MOLS:
                if only and mtag not in only:
                    continue
                session(make_geo, mtag, name, smi)
                session(lambda: (make_td(mtag, name, ne), mtag == "C8" and mo_pictures(mtag, ne)))
        except Exception:
            import traceback; say("EXCEPTION", traceback.format_exc())
        finally:
            stop.set()
            wm.terminate()
            for f in glob.glob(os.path.join(STATE, "*.png")) + glob.glob(os.path.join(STATE, "*.txt")):
                shutil.copy(f, OUT)
            summary()
            say(LABELS)


run()
if STOPALL:
    say("WALK FAILED: stopped at the first failure")
    sys.exit(3)
