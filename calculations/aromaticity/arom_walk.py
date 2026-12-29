"""Chapter "Benzene and aromaticity": the reader's route in a real ECCE
session, driven only by ECCE's own hooks (ECCE_TEST_ORGANIZER,
ECCE_BUILDER_SCRIPT, ECCE_CALCED_SCRIPT, ECCE_TEST_CALCED).  ECCE-QM,
B3LYP/def2-SVP, Runtype GeoVib (geometry + frequencies, for enthalpies).
  BENZ  benzene c1ccccc1: MO Diagram with "pi system only" ticked (exported
        PNG/SVG), the six pi MOs as surfaces (90 % preset, white, one view)
  CHEX  cyclohexene C1CCC=CC1
  CHAN  cyclohexane C1CCCCC1
  H2    [H][H]
The Calculation Editor's script runs once per process (the editor lives in
the Organizer's process), so every calculation gets an ECCE session of its own.
The "pi system only" box has no script command: the benzene session starts
with ECCE_MODIAGRAM_PIONLY=1, the box's own start value (MoDiagramPanel.C).
Runs under run-offload.sh ... run.   usage: arom_walk.py STATE OUT
"""
import os
import signal, sys, time, shutil, subprocess, threading, re, glob, math

STATE, OUT = [os.path.abspath(a) for a in sys.argv[1:3]]
SRC = os.getcwd()
T = os.path.join(SRC, "tests", "apps"); sys.path.insert(0, T)
INSTALL = os.environ["ECCE_TEST_HOME"]; WRAPPERS = os.environ["ECCE_TEST_WRAPPERS"]
os.environ["ECCE_TEST_ANY_BUILD"] = "1"; os.environ["ECCE_TEST_XDISPLAYS"] = "150-199"
BASIS = os.environ.get("AROM_BASIS", "def2-SVP")
CALC_LIMIT = int(os.environ.get("AROM_CALC_LIMIT", "3000"))   # s per calculation
import isolate, xdisplay  # noqa: E402

shutil.rmtree(STATE, ignore_errors=True); os.makedirs(STATE); os.makedirs(OUT, exist_ok=True)
settings = isolate.apply(INSTALL, STATE)
os.environ["ECCE_NO_REAP"] = "1"; os.environ["GTK_THEME"] = "Adwaita"
data = os.path.join(STATE, "data"); L = os.path.join(data, "users", "local")
os.makedirs(L); os.environ["ECCE_LOCAL_DATA"] = data
META = os.path.join(SRC, "tools", "screenshots", "data", "project.ecce-meta")
HARTREE_KJ = 2625.4996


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
DISP = None; ENV = None; BASE_ENV = None; PROC = None; NSESS = 0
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
    keys = ("BUILDER:", "ECCE_BUILDER_SCRIPT:", "CALCED", "ECCE_CALCED_SCRIPT:", "PLOTSHOT",
            "MOPANEL", "MODIAGRAM")
    return [l.replace(L, "~L") for l in logtext()[start:end].splitlines() if l.startswith(keys)]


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
                       stderr=subprocess.STDOUT, text=True, timeout=600)
    return r.stdout


# ---------------------------------------------------------------- sessions
STOPALL = False


def start_ecce(extra_env=None):
    global PROC, LOG, NSESS, ENV
    NSESS += 1
    LOG = os.path.join(STATE, "ecce-%02d.log" % NSESS)
    for f in (CMD, SCR, CSCR, CED):
        open(f, "w").close()
    ENV = dict(BASE_ENV, **(extra_env or {}))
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


def builder_lines(tag, smiles):
    return ["wait 5000", "menustate Add from SMILES...", "smiles " + smiles, "wait 3000",
            "shot B1-%s-after-smiles" % tag, "clean", "wait 4000", "symmetry", "wait 2000", "coords",
            "shot B2-%s-after-clean" % tag, "saveimage %s/structure-%s.png 2 white" % (OUT, tag),
            "savemenu", "wait 3000", "savestate", "quit"]


def make_calc(tag, smiles):
    """One GeoVib calculation, in an ECCE session already running.  Returns (calc, wall, last state)."""
    say("== %s: %s, GeoVib, B3LYP/%s" % (tag, smiles, BASIS))
    proj = folder("Aromaticity-" + tag)
    org("select " + URL(proj)); time.sleep(2)
    before = set(os.listdir(proj))
    open(SCR, "w").write("\n".join(builder_lines(tag, smiles)) + "\n")
    holds = lambda p, n: ["shot hold-%s-%d" % (p, k) for k in range(1, n + 1)]
    lines = ["wait 4000", "shot CE0-%s-editor-new" % tag, "info", "code-state", "tool Builder"] + \
        holds("b1" + tag, 10)
    lines += ["wait 3000", "basis " + BASIS, "wait 1500", "runtype GeoVib", "wait 1500",
              "details theory", "wait 4000", "info", "shot CE1-%s-theory-details" % tag,
              "guivalue ES.Theory.DFT.XCFunctionals", "guivalue ES.Theory.ECCEQM.Unrestricted",
              "close-details", "wait 1500",
              "details runtype", "wait 4000", "shot CE1b-%s-runtype-details" % tag,
              "close-details", "wait 1500", "info",
              "button save", "wait 4000", "shot CE2-%s-saved" % tag, "info",
              "button launch", "wait 6000", "shot CE3-%s-launch-panel" % tag] + holds("launch" + tag, 30)
    open(CSCR, "w").write("\n".join(lines) + "\n")
    st = len(logtext())
    org("new %s ecceqm_es" % URL(proj)); time.sleep(3)
    new = sorted(set(os.listdir(proj)) - before - {".ecce-meta"}); say("  new calculation:", new)
    if not new:
        say("  NO calculation made"); globals()["STOPALL"] = True; return None, None, None
    calc = os.path.join(proj, new[0])
    if not waitlog("ECCE_CALCED_SCRIPT: tool Builder", st, 15):
        org("select " + URL(calc)); time.sleep(1); org("toolsmenu " + URL(calc))
        org("toolsclick Electronic Structure Editor...")
    q1 = waitlog("ECCE_BUILDER_SCRIPT: quit", st, 300)
    say("  builder done:", bool(q1))
    RELEASED.add("b1" + tag)
    if not waitlog("ECCE_CALCED_SCRIPT: shot CE3-%s-launch-panel" % tag, st, 400):
        for l in toollines(st):
            say("   ", l[:400])
        return calc, None, None
    time.sleep(6)
    for w in ("info", "machine", "procs", "threads", "memory", "state"):
        ced("setup launch get " + w)
    ced("details ES.Theory"); ced("details ES.Runtype"); ced("details ES.Basis")
    for l in toollines(st):
        if l.startswith(("CALCED: guivalue", "CALCED: ES.", "ECCE_CALCED_SCRIPT: runtype",
                         "ECCE_CALCED_SCRIPT: basis")) or "FAIL" in l or "no such" in l:
            say("   ", l[:300])
    xshot("CE4-%s-launch-panel-before-launch" % tag)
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
    while time.time() - t0 < CALC_LIMIT:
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
    RESULTS.setdefault(tag, {}).update(wall=wall, state=last, smiles=smiles)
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
    return calc, wall, last


def prop(calc, name):
    p = os.path.join(calc, "Props", name)
    return open(p, errors="replace").read() if os.path.exists(p) else None


def qmout(calc):
    out = glob.glob(os.path.join(calc, "Outputs", "*.qmout"))
    return open(out[0], errors="replace").read() if out else ""


def harvest(tag, calc):
    text = qmout(calc)
    r = RESULTS.setdefault(tag, {})
    one = lambda k: (re.findall(r"^%s\s+(\S+)" % k, text, re.M) or [None])[-1]
    r["E"] = one("energy_total")
    r["ZPE"] = one("zero_point_energy")
    r["H"] = one("enthalpy")
    r["G"] = one("gibbs_energy")
    vib = re.findall(r"^begin vibrations[^\n]*\n(.*?)^end vibrations", text, re.S | re.M)
    freqs = []
    if vib:
        for l in vib[-1].splitlines():
            w = l.split()
            if len(w) >= 3:
                try:
                    freqs.append(float(w[1]))
                except ValueError:
                    pass
    r["freqs"] = freqs
    r["nimag"] = sum(1 for f in freqs if f < 0)
    nz = sorted(f for f in freqs if f != 0)
    say("  -- %s qmout: energy_total %s | zero_point_energy %s | enthalpy %s | gibbs %s" % (
        tag, r["E"], r["ZPE"], r["H"], r["G"]))
    say("  -- %s %d frequencies, %d imaginary (negative); lowest non-zero %s" % (
        tag, len(freqs), r["nimag"], nz[:4]))
    for k in ("TE", "EZEROPT", "ENTHALPY", "EGIBBS", "VIBFREQ"):
        v = prop(calc, k)
        say("  -- Props/%s: %s" % (k, (v or "missing").strip().replace("\n", " | ")[:400]))
    geoms = re.findall(r"^begin geometry[^\n]*\n(.*?)^end geometry", text, re.S | re.M)
    r["geom"] = geoms[-1].strip() if geoms else ""
    if r["geom"]:
        say("  -- final geometry:\n" + "\n".join("     " + l for l in r["geom"].splitlines()))


def viewer(calc, lines, timeout=900):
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


def txt(name):
    f = os.path.join(STATE, name + ".txt")
    return open(f, errors="replace").read() if os.path.exists(f) else None


# ---------------------------------------------------------------- benzene pi system
def normal_axis(geom):
    """The coordinate axis (0,1,2) the ring plane is perpendicular to, and |cos|, from
    the carbon positions of the final geometry."""
    pts = []
    for l in geom.splitlines():
        w = l.split()
        if len(w) >= 4 and any(re.match(r"C\d*$", x) for x in w[:2]):
            try:
                pts.append([float(x) for x in w[-3:]])
            except ValueError:
                pass
    if len(pts) < 3:
        return None, 0.0
    c = [sum(p[k] for p in pts) / len(pts) for k in range(3)]
    best, bn = None, 0.0
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            a = [pts[i][k] - c[k] for k in range(3)]; b = [pts[j][k] - c[k] for k in range(3)]
            n = [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]
            m = math.sqrt(sum(x * x for x in n))
            if m > bn:
                best, bn = [x / m for x in n], m
    ax = max(range(3), key=lambda k: abs(best[k]))
    return ax, abs(best[ax])


PI_D6H = ("a2u", "e1g", "e2u", "b2g")


def classify_pi(calc, mos, geom, diagram_tips):
    """Pi MO numbers by three independent routes; reported side by side."""
    by = {}
    syms = {m[0]: m[3].lower() for m in mos}
    if any(s in PI_D6H for s in syms.values()):
        by["symmetry"] = [n for n, s in sorted(syms.items()) if s.rstrip("'\"") in PI_D6H]
    ax, cosv = normal_axis(geom)
    say("  ring normal along axis %s (|cos| %.4f)" % ("xyz"[ax] if ax is not None else "?", cosv))
    if ax is not None and cosv > 0.999:
        letter = "xyz"[ax]
        nmax = min(len(mos), max(m[0] for m in mos if m[2] > 0) + 15)
        tsv = mocomp(calc, *sum([["--mo", str(n)] for n in range(1, nmax + 1)], []), "--by", "ao", "--tsv")
        open(os.path.join(OUT, "mocomp-benzene-ao.tsv"), "w").write(tsv)
        share = {}
        for line in tsv.splitlines():
            w = line.split("\t")
            if len(w) >= 8 and w[1] == "ao" and w[0].isdigit():
                comp, l = w[6], w[4]
                if (l == "1" and comp == letter) or (l == "2" and comp.count(letter) == 1 and len(comp) == 2):
                    share[int(w[0])] = share.get(int(w[0]), 0.0) + float(w[7])
        say("  out-of-plane (p_%s + d_%sx/%sy) share per MO, %% (> 1 %% shown): %s" % (
            letter, letter, letter, " ".join("%d:%.0f" % (n, v) for n, v in sorted(share.items()) if v > 1)))
        by["ao-share"] = [n for n, v in sorted(share.items()) if v > 50]
    nums = sorted({int(x) for t in diagram_tips for x in re.findall(r"\bMO\s+(\d+)", t)})
    if nums:
        by["diagram-tips"] = nums
    for k, v in by.items():
        say("  pi MOs by %s: %s" % (k, v))
    return by


def pick_six(by, mos):
    """Three occupied + three lowest virtual pi MOs from the first route that has them."""
    occ = {m[0] for m in mos if m[2] > 0}
    for k in ("ao-share", "symmetry", "diagram-tips"):
        v = by.get(k) or []
        o = [n for n in v if n in occ]; u = [n for n in v if n not in occ]
        if len(o) >= 3 and len(u) >= 3:
            say("  six pi MOs from", k)
            return o[-3:] + u[:3], k
    return [], None


def benzene_pictures(calc):
    lst = mocomp(calc, "--list")
    open(os.path.join(OUT, "mocomp-benzene-list.txt"), "w").write(lst)
    mos = []
    for line in lst.splitlines():
        w = line.rstrip("\n").split("\t")
        if len(w) >= 3 and w[0].isdigit():
            try:
                mos.append((int(w[0]), float(w[1]), float(w[2]), w[3] if len(w) > 3 else ""))
            except ValueError:
                pass
    nocc = sum(1 for m in mos if m[2] > 0)
    say("  MO list: %d MOs, %d occupied (HOMO = MO %d)" % (len(mos), nocc, nocc))
    for m in mos:
        if nocc - 12 < m[0] <= nocc + 10:
            say("    MO %3d  E %10.5f Eh  occ %.2f  sym %s" % m)

    say("== V1 BENZ Viewer: MO Diagram, \"pi system only\" ticked (ECCE_MODIAGRAM_PIONLY=1)")
    lines = ["wait 8000", "panel MO Diagram", "wait 25000", "modioptions 1", "wait 2000",
             "modiagram md0 status 0", "shot V1-BENZ-modiagram-pi-only",
             "modiagram mdE export %s/modiagram-benzene-pi.png 2" % OUT,
             "modiagram mdE2 export %s/modiagram-benzene-pi.svg" % OUT,
             "plotshot modiagram-benzene-pi-window 1200 900 MO Diagram"]
    lines += ["modiagram tip%d tip %d" % (n, n) for n in range(0, 30)]
    lines += ["modiagram ctip%d ctip %d" % (n, n) for n in range(0, 30)]
    viewer(calc, lines)
    say("  -- md0 (status):", (txt("md0") or "missing").replace("\n", " | ")[:3000])
    tips = []
    for p in ("tip", "ctip"):
        for n in range(30):
            t = txt("%s%d" % (p, n))
            if t and t.strip():
                tips.append(t)
                say("  -- %s%d: %s" % (p, n, t.strip().replace("\n", " | ")[:400]))
    by = classify_pi(calc, mos, RESULTS.get("BENZ", {}).get("geom", ""), tips)
    six, route = pick_six(by, mos)
    E = {m[0]: m for m in mos}
    RESULTS["BENZ"]["pi"] = [(n, E[n][1], E[n][2], E[n][3]) for n in six if n in E]
    RESULTS["BENZ"]["pi_route"] = route
    if not six:
        say("  NO six pi MOs found; surfaces skipped"); return

    say("== V2 BENZ Viewer: MOs panel, the six pi MOs", six)
    lines = ["wait 8000", "background 1 1 1", "panel MOs", "wait 6000", "mopreset 90"]
    for n in six:
        lines += ["moselect %d" % n, "motable sel-%d" % n, "mopanel compute", "wait 3000",
                  "gridfaces gf-%d" % n, "rotate 25", "rotatex 20", "viewall",
                  "saveimage %s/pi-mo-%03d.png 2 white" % (OUT, n), "rotatex -20", "rotate -25",
                  "shot V3-BENZ-mo-%03d" % n]
    lines += ["plotshot mopanel-benzene 500 700 MOs"]
    viewer(calc, lines)
    for n in six:
        for p in ("sel-", "gf-"):
            say("  --", "%s%d:" % (p, n), (txt("%s%d" % (p, n)) or "missing")[:1500].replace("\n", " | "))


# ---------------------------------------------------------------- driver
def session(fn, *a, extra_env=None, **k):
    if STOPALL:
        say("  skipped after an earlier failure:", getattr(fn, "__name__", fn), a)
        return None
    start_ecce(extra_env)
    try:
        return fn(*a, **k)
    except Exception:
        import traceback; say("EXCEPTION", traceback.format_exc())
    finally:
        stop_ecce()
        time.sleep(5)


def do_benzene():
    calc, wall, last = make_calc("BENZ", "c1ccccc1")
    if last and last.lower() == "complete":
        benzene_pictures(calc)


def do_plain(tag, smiles):
    make_calc(tag, smiles)


def summary():
    say("\n== SUMMARY (ECCE-QM B3LYP/%s, GeoVib; energies in Hartree)" % BASIS)
    say("  %-5s %-10s %-9s %7s %16s %16s %12s %5s" % ("tag", "SMILES", "state", "wall/s",
                                                     "E(el)", "H (ENTHALPY)", "ZPE", "nimag"))
    for tag in ("BENZ", "CHEX", "CHAN", "H2"):
        r = RESULTS.get(tag, {})
        say("  %-5s %-10s %-9s %7s %16s %16s %12s %5s" % (
            tag, r.get("smiles", "?"), r.get("state"), "%.0f" % r["wall"] if r.get("wall") else "?",
            r.get("E"), r.get("H"), r.get("ZPE"), r.get("nimag")))
    if RESULTS.get("BENZ", {}).get("pi"):
        say("  benzene pi MOs (route %s): number, energy/Eh, eV, occupation, symmetry" % RESULTS["BENZ"]["pi_route"])
        for n, e, o, s in RESULTS["BENZ"]["pi"]:
            say("    MO %3d  %10.5f  %8.3f eV  occ %.2f  %s" % (n, e, e * 27.211386, o, s))
    H = {t: float(RESULTS[t]["H"]) for t in RESULTS if RESULTS[t].get("H")}
    Ee = {t: float(RESULTS[t]["E"]) for t in RESULTS if RESULTS[t].get("E")}
    for name, a, n in (("cyclohexene + H2 -> cyclohexane", "CHEX", 1),
                       ("benzene + 3 H2 -> cyclohexane", "BENZ", 3)):
        for lab, D in (("dH", H), ("dE(el)", Ee)):
            if all(t in D for t in (a, "H2", "CHAN")):
                d = D["CHAN"] - D[a] - n * D["H2"]
                say("  %s: %s = %.6f Eh = %.1f kJ/mol" % (name, lab, d, d * HARTREE_KJ))


LABELS = """
== CONTROLS USED (exact labels, from the source at this commit)
Organizer: File > New > ECCE-QM calculation (hook "new ... ecceqm_es"); Tools menu (calculation selected) >
  "Electronic Structure Editor..." and "Viewer...".
Calculation Editor: Builder button (Builder tool); Basis set quick pick "def2-SVP"; Run type choice "GeoVib";
  Theory "DFT" with functional B3LYP (default, checked by guivalue ES.Theory.DFT.XCFunctionals);
  "Details..." beside Theory and beside Run type (pictures CE1, CE1b); Save, Launch (Set-up tab: Launch panel,
  machine as reported by "setup launch get machine", "Launch").
Builder: Tools > "Add from SMILES..." (c1ccccc1, C1CCC=CC1, C1CCCCC1, [H][H]); Clean; File > Save.
Viewer: property panel "MO Diagram"; its Options (unfolded with modioptions 1) check box "pi system only"
  (ticked through ECCE_MODIAGRAM_PIONLY=1, the box's start value; no script click exists); diagram export
  (PNG x2, SVG); property panel "MOs": orbital table row, isovalue "Start at" preset 90 % enclosed, "Compute".
"""


def run():
    global DISP, BASE_ENV
    with xdisplay.Display(screen="1600x1000x24") as d:
        BASE_ENV = d.env(); DISP = BASE_ENV["DISPLAY"]; say("display", DISP)
        assert DISP not in (":0", ":3")
        say("== host", os.uname().nodename, "cores", os.cpu_count(), "basis", BASIS)
        wm = subprocess.Popen([sys.executable, os.path.join(T, "small_wm.py")], env=BASE_ENV)
        stop = threading.Event(); th = threading.Thread(target=shooter, args=(stop,), daemon=True); th.start()
        try:
            session(do_benzene, extra_env={"ECCE_MODIAGRAM_PIONLY": "1"})
            session(do_plain, "H2", "[H][H]")
            session(do_plain, "CHEX", "C1CCC=CC1")
            session(do_plain, "CHAN", "C1CCCCC1")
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
