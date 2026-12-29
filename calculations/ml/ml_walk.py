"""Chapter "ECCE-ML": silicon with a machine-learned potential (MACE) and with
Quantum ESPRESSO, then lithium in silicon.  Driven only by ECCE's own hooks
(ECCE_TEST_ORGANIZER, ECCE_BUILDER_SCRIPT, ECCE_CALCED_SCRIPT, ECCE_TEST_CALCED).
  SIMLP  Si, diamond, 8-atom cell a = 5.431 A (Periodic Builder), MLP (MACE),
         ECCE-ML (included), medium-mpa-0, Geometry with "Optimize the cell"
  SIQE   the same cell, Quantum ESPRESSO, PBE, Geometry with "Optimize cell"
  HOST   2x2x2 supercell (64 atoms) of the MLP-relaxed cell, MLP Geometry, not run
  SCREEN Organizer: Follow-up Calculations > Screen Adsorption Sites (MACE)... with Li
         (one atom per void), the series launched one by one, Site Screening Results
  QE-n   the best (and second) site again in Quantum ESPRESSO, single point
ML_STAGE=trial stops before the QE runs and the site runs.  Every calculation gets
an ECCE session of its own (the editor's script runs once per process).
Runs under run-offload.sh ... run.   usage: ml_walk.py STATE OUT
"""
import os
import signal, sys, time, shutil, subprocess, threading, re, glob, math

STATE, OUT = [os.path.abspath(a) for a in sys.argv[1:3]]
SRC = os.getcwd()
T = os.path.join(SRC, "tests", "apps"); sys.path.insert(0, T)
INSTALL = os.environ["ECCE_TEST_HOME"]; WRAPPERS = os.environ["ECCE_TEST_WRAPPERS"]
os.environ["ECCE_TEST_ANY_BUILD"] = "1"; os.environ["ECCE_TEST_XDISPLAYS"] = "150-199"
STAGE = os.environ.get("ML_STAGE", "full")   # trial: no QE, no site runs
CALC_LIMIT = int(os.environ.get("ML_CALC_LIMIT", "5400"))   # s per calculation
import isolate, xdisplay  # noqa: E402

shutil.rmtree(STATE, ignore_errors=True); os.makedirs(STATE); os.makedirs(OUT, exist_ok=True)
settings = isolate.apply(INSTALL, STATE)
os.environ["ECCE_NO_REAP"] = "1"; os.environ["GTK_THEME"] = "Adwaita"
data = os.path.join(STATE, "data"); L = os.path.join(data, "users", "local")
os.makedirs(L); os.environ["ECCE_LOCAL_DATA"] = data
META = os.path.join(SRC, "tools", "screenshots", "data", "project.ecce-meta")
HARTREE_EV = 27.211386245988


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



A0 = 5.431
SPECIAL = {}


def si_builder(a, rep=None, tag="X"):
    """Si, diamond: one atom, Fd-3m, cell a, Generate = 8 atoms; optionally Replicate (2x2x2 = 64)."""
    lines = ["wait 5000", "add Si Lone 0 0 0", "wait 1500", "panel Periodic Builder", "wait 2000",
             "pbc create", "wait 1000", "pbc type Lattice", "pbc cell %.5f %.5f %.5f 90 90 90" % (a, a, a),
             "wait 1000", "pbc spacegroup Fd-3m", "pbc generate", "wait 2500", "pbc info", "info"]
    if rep:
        # Replicate only draws the copies; Super Lattice makes them one cell of 64 atoms.
        lines += ["pbc replicate %d %d %d" % (rep, rep, rep), "wait 3500", "pbcpress super", "wait 3500", "pbc info", "info"]
    lines += ["pbc showlattice on", "wait 1500", "background 1 1 1", "shot B1-%s-cell" % tag,
              "saveimage %s/structure-%s.png 2 white" % (OUT, tag), "save", "wait 5000", "quit"]
    return lines


def urlpath(u):
    from urllib.parse import unquote
    return unquote(u[7:]) if u.startswith("file://") else u


def numbers(calc, name):
    """The numbers of a stored property file (tags and text stripped)."""
    t = prop(calc, name)
    if not t:
        return []
    t = re.sub(r"<[^>]*>", " ", t)
    return [float(x) for x in re.findall(r"[-+]?\d+\.\d+(?:[eE][-+]?\d+)?|[-+]?\d+(?:[eE][-+]?\d+)", t)]


def lattice_final(calc):
    """a, b, c of the last stored cell (LATTICEVEC, 9 numbers per step), and the raw head."""
    v = numbers(calc, "LATTICEVEC")
    if len(v) < 9:
        return None
    c = v[-9:]
    return [math.sqrt(sum(x * x for x in c[3 * i:3 * i + 3])) for i in range(3)]


def te_hartree(calc):
    v = numbers(calc, "TE")
    return v[-1] if v else None


def prop(calc, name):
    p = os.path.join(calc, "Props", name)
    return open(p, errors="replace").read() if os.path.exists(p) else None


def wait_done(calc, tag, t0, limit):
    last = None; ready_since = time.time()
    while time.time() - t0 < limit:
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
    return last, time.time() - t0


def make_calc(tag, projname, typ, build=None, ed=(), launch=True, source=None, suffix=None, label=""):
    """One calculation in an ECCE session already running: made by File > New (typ) or, with
    source, by New Calculations in Another Code; the Builder script `build` (if any) builds its
    structure; the editor script `ed` sets it up; saved; launched when `launch`."""
    say("== %s: %s %s" % (tag, typ, label))
    proj = folder(projname)
    org("select " + URL(proj)); time.sleep(2)
    before = set(os.listdir(proj))
    if build:
        open(SCR, "w").write("\n".join(build) + "\n")
    holds = lambda p, n: ["shot hold-%s-%d" % (p, k) for k in range(1, n + 1)]
    lines = ["wait 4000", "shot CE0-%s-editor-new" % tag, "info", "code-state"]
    if build:
        lines += ["tool Builder"] + holds("b1" + tag, 10) + ["wait 3000"]
    lines += list(ed) + ["wait 1500", "button save", "wait 5000", "shot CE2-%s-saved" % tag, "info"]
    if launch:
        lines += ["button launch", "wait 6000", "shot CE3-%s-launch-panel" % tag] + holds("launch" + tag, 30)
    open(CSCR, "w").write("\n".join(lines) + "\n")
    st = len(logtext())
    if source:
        r = org("anothercode %s %s %s %s" % (typ, suffix or "-", URL(proj), source), 120) or ""
        say("  another-code report:", r[:600])
        m = re.search(r"url=(\S+)", r)
        new = [os.path.basename(urlpath(m.group(1)).rstrip("/"))] if m else []
        proj = os.path.dirname(urlpath(m.group(1)).rstrip("/")) if m else proj
    else:
        org("new %s %s" % (URL(proj), typ)); time.sleep(3)
        new = sorted(set(os.listdir(proj)) - before - {".ecce-meta"})
    say("  new calculation:", new)
    if not new:
        say("  NO calculation made"); globals()["STOPALL"] = True; return None, None, None
    calc = os.path.join(proj, new[0])
    if build and not waitlog("ECCE_CALCED_SCRIPT: tool Builder", st, 15):
        org("select " + URL(calc)); time.sleep(1); org("toolsmenu " + URL(calc))
        org("toolsclick Electronic Structure Editor...")
    if build:
        q1 = waitlog("ECCE_BUILDER_SCRIPT: quit", st, 300)
        say("  builder done:", bool(q1))
        RELEASED.add("b1" + tag)
    last_shot = "CE3-%s-launch-panel" % tag if launch else "CE2-%s-saved" % tag
    if not waitlog("ECCE_CALCED_SCRIPT: shot " + last_shot, st, 400):
        for l in toollines(st):
            say("   ", l[:400])
        globals()["STOPALL"] = True
        return calc, None, None
    for l in toollines(st):
        if l.startswith(("CALCED: guivalue", "CALCED: ES.", "ECCE_CALCED_SCRIPT: runtype")) \
                or "FAIL" in l or "no such" in l or l.startswith(("BUILDER: atoms", "BUILDER: lattice", "PBC:")):
            say("   ", l[:300])
    if not launch:
        org("closetools", 30); time.sleep(4)
        d = org("dialoginfo", 20)
        if d and d.startswith("modal"):
            org("answer no", 20); time.sleep(3)
        return calc, 0, state(calc)
    time.sleep(6)
    for w in ("info", "machine", "procs", "state"):
        ced("setup launch get " + w)
    xshot("CE4-%s-launch-panel-before-launch" % tag)
    st2 = len(logtext())
    t0 = time.time()
    golog = len(logtext())
    ced("setup launch go", 120)
    if "label=Launch anyway" in logtext()[golog:]:
        say("  the Launch button asks again (run-time warning): Launch anyway")
        ced("setup launch go", 120)
    RELEASED.add("launch" + tag)
    last, wall = wait_done(calc, tag, t0, CALC_LIMIT)
    say("  WALL %s launch->%s %.0f s" % (tag, last, wall))
    RESULTS.setdefault(tag, {}).update(wall=wall, state=last)
    if not (last or "").lower().startswith("complete"):
        say("  the calculation did not complete (%s)" % last); globals()["STOPALL"] = True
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


def harvest(tag, calc):
    r = RESULTS.setdefault(tag, {})
    outs = sorted(glob.glob(os.path.join(calc, "Outputs", "*")) + glob.glob(os.path.join(calc, "*.out")))
    say("  -- %s files: Outputs %s | Props %s | Inputs %s" % (
        tag, [os.path.basename(x) for x in outs][:8],
        sorted(os.listdir(os.path.join(calc, "Props"))) if os.path.isdir(os.path.join(calc, "Props")) else "none",
        sorted(os.listdir(os.path.join(calc, "Inputs"))) if os.path.isdir(os.path.join(calc, "Inputs")) else "none"))
    te = te_hartree(calc)
    lat = lattice_final(calc)
    r["TE"] = te; r["abc"] = lat
    say("  -- %s TE %s Eh = %s eV | final cell a b c %s" % (
        tag, te, "%.6f" % (te * HARTREE_EV) if te else "?", ["%.4f" % x for x in lat] if lat else "none"))
    for k in ("TE", "LATTICEVEC", "PRESSURE", "STRESS", "NSTEP"):
        v = prop(calc, k)
        say("  -- Props/%s: %s" % (k, (v or "missing").strip().replace("\n", " | ")[:500]))
    for f in glob.glob(os.path.join(calc, "Inputs", "*")):
        if os.path.isfile(f) and os.path.getsize(f) < 20000:
            say("  -- input %s:\n%s" % (os.path.basename(f), "\n".join("     " + l for l in
                open(f, errors="replace").read().splitlines()[:40])))
    for f in outs:
        if os.path.isfile(f) and os.path.getsize(f) < 2000000:
            t = open(f, errors="replace").read()
            keep = [l for l in t.splitlines() if re.search(
                r"(?i)wall|cpu time|elapsed|lattice|final|energy|converged|stress|pressure|cutoff|k-points|number of k|"
                r"Computed on|model|Dispersion|Step ", l)]
            say("  -- output %s (key lines, last 40):\n%s" % (os.path.basename(f),
                "\n".join("     " + l[:200] for l in keep[-40:])))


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


# ---------------------------------------------------------------- the calculations
MLP_ED = ["details theory", "wait 4000", "info", "guivalue ES.Theory.MLP.Program", "guivalue ES.Theory.MLP.Model",
          "guivalue ES.Theory.MLP.Device", "shot CE1-mlp-theory-details", "close-details", "wait 1500",
          "runtype Geometry", "wait 2000", "details runtype", "wait 4000", "guiw ES.Runtype.GeomOpt.RelaxCell %d",
          "wait 1500", "guivalue ES.Runtype.GeomOpt.RelaxCell", "shot CE1b-mlp-runtype-details", "close-details"]


def mlp_ed(relax):
    return [x % int(relax) if "%d" in x else x for x in MLP_ED]


def do_si_mlp():
    calc, wall, last = make_calc("SIMLP", "ML-Silicon", "mlp_es", build=si_builder(A0, tag="SIMLP"),
                                 ed=mlp_ed(True), label="Si a=%.3f, Geometry + Optimize the cell" % A0)
    if calc and last and last.lower().startswith("complete"):
        RESULTS.setdefault("SIMLP", {})["calc"] = calc
        abc = RESULTS["SIMLP"].get("abc")
        if abc:
            RESULTS["A_MLP"] = abc[0]


QE_ED = ["details theory", "wait 4000", "info", "guivalue ES.Theory.PW.EcutWfc", "guivalue ES.Theory.PW.RecommendedCutoff",
         "guivalue ES.Theory.PW.KPointScheme", "guivalue ES.Theory.PW.PseudoDir", "guivalue ES.Theory.PW.PseudoType",
         "guivalue ES.Theory.PW.XCFunctionals", "shot CE1-qe-theory-details", "close-details", "wait 1500",
         "runtype Geometry", "wait 2000", "details runtype", "wait 4000", "guiw ES.Runtype.PW.OptimizeCell 1",
         "wait 1500", "guivalue ES.Runtype.PW.OptimizeCell", "shot CE1b-qe-runtype-details", "close-details"]


def do_si_qe():
    calc, wall, last = make_calc("SIQE", "ML-Silicon", "qe_es", build=si_builder(A0, tag="SIQE"), ed=QE_ED,
                                 label="Si a=%.3f, PBE, Geometry + Optimize cell (vc-relax)" % A0)
    if calc:
        RESULTS.setdefault("SIQE", {})["calc"] = calc


def do_host():
    a = RESULTS.get("A_MLP") or A0
    say("  host cell: a = %.5f A (%s)" % (a, "the MLP result" if RESULTS.get("A_MLP") else "FALLBACK, no MLP result"))
    calc, _, _ = make_calc("HOST", "ML-LiSi", "mlp_es", build=si_builder(a, rep=2, tag="HOST"),
                           ed=mlp_ed(False), launch=False, label="Si64, Geometry, cell fixed")
    if calc:
        RESULTS.setdefault("HOST", {})["calc"] = calc


def dirs_of(folderpath):
    return sorted(d for d in os.listdir(folderpath)
                  if os.path.isdir(os.path.join(folderpath, d)) and os.path.exists(os.path.join(folderpath, d, ".ecce-meta")))


def screen_session():
    host = RESULTS.get("HOST", {}).get("calc")
    if not host:
        say("  no host calculation"); globals()["STOPALL"] = True; return
    hurl = URL(host)
    org("select " + hurl); time.sleep(2)
    for k in ("treecontextmenu", "tablecontextmenu"):
        org("%s %s" % (k, hurl))
    shot = os.path.join(OUT, "screen-dialog.png")
    org("sitescreendialog %s %s" % (hurl, shot))
    say("  [shot] screen-dialog.png (the dialog as the menu opens it)")
    before = set(os.listdir(os.path.dirname(host)))
    r = org("sitescreen %s interstitial Li 1.6 1.0" % hurl, 600) or ""
    say("  sitescreen report:", r[:1500])
    made = sorted(set(os.listdir(os.path.dirname(host))) - before)
    sf = [os.path.join(os.path.dirname(host), m) for m in made if os.path.isdir(os.path.join(os.path.dirname(host), m))]
    say("  new folders:", made)
    if not sf:
        say("  NO site folder"); globals()["STOPALL"] = True; return
    fol = sf[0]
    RESULTS["SCREEN"] = {"folder": fol}
    calcs = dirs_of(fol)
    say("  calculations in", os.path.basename(fol), ":", calcs)
    open(SCR, "w").write("")
    if STAGE == "trial":
        return
    order = [c for c in calcs if c == "host"] + [c for c in calcs if c != "host" and not c.endswith("results")]
    t00 = time.time()
    for c in order:
        cp = os.path.join(fol, c)
        t0 = time.time()
        # Calculations made by Create sites carry no machine (Launch Selected
        # would open the Launcher for each); the walk names the machine.
        a = org("launchselected on=localhost " + URL(cp).replace(" ", "%20"), 120) or ""
        if "skipped" in a or "not launched" in a:
            say("  launch refused: %s" % a[:300]); globals()["STOPALL"] = True; return
        last, wall = wait_done(cp, c, t0, CALC_LIMIT)
        say("  WALL site %s %s %.0f s" % (c, last, wall))
        RESULTS.setdefault("S_" + c, {}).update(wall=wall, state=last, calc=cp)
        if STOPALL:
            return
    say("  WALL all site calculations %.0f s" % (time.time() - t00))
    time.sleep(3)
    r = org("sitescreenresults " + URL(fol).replace(" ", "%20"), 300) or ""
    say("  Site Screening Results:", r[:1500])
    tool = os.path.join(settings["ECCE_HOME"], "bin", "ecce-site-screen")
    envx = dict(os.environ, **{k: str(v) for k, v in settings.items()})
    j = subprocess.run([tool, "results", URL(fol), "--json"], env=envx, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, timeout=600).stdout
    open(os.path.join(OUT, "site-results.json"), "w").write(j)
    try:
        import json
        data = json.loads(j[j.index("{"):])
        RESULTS.setdefault("SCREEN", {})["rows"] = data["rows"]
        RESULTS.setdefault("SCREEN", {})["results"] = data.get("results")
        for rr in data["rows"]:
            say("  RANK %-10s %-10s dE=%s eV  TE=%s Eh  %s" % (rr["name"], rr.get("state", ""), rr.get("de_ev"),
                                                          rr.get("te_hartree"), rr.get("environment")))
    except Exception as e:
        say("  results json unreadable:", e, j[:400])
        return
    shutil.copytree(fol, os.path.join(OUT, "calc-screen"), symlinks=True, dirs_exist_ok=True)
    res = data.get("results")
    if res:
        rp = urlpath(res)
        viewer(rp, ["wait 8000", "background 1 1 1", "panel Sites", "wait 6000", "shot SC3-sites-panel",
                    "plotshot sites-panel 700 600 Sites"], 600)
    sites = [x for x in data["rows"] if not x.get("host")]
    if sites:
        best = sites[0]
        viewer(urlpath(best["url"]), ["wait 8000", "background 1 1 1", "viewall", "wait 2000",
                                      "shot SC4-best-site-viewer",
                                      "saveimage %s/best-site.png 2 white" % OUT], 600)


def continue_session(rank):
    rows = RESULTS.get("SCREEN", {}).get("rows") or []
    sites = [x for x in rows if not x.get("host")]
    if len(sites) <= rank:
        say("  no site of rank %d" % (rank + 1)); return
    s = sites[rank]
    tag = "QE%d" % (rank + 1)
    say("  continuing site %s (rank %d, dE %s eV) in Quantum ESPRESSO" % (s["name"], rank + 1, s.get("de_ev")))
    ed = ["details theory", "wait 4000", "info", "guivalue ES.Theory.PW.EcutWfc", "guivalue ES.Theory.PW.KPointScheme",
          "guivalue ES.Theory.PW.PseudoDir", "shot CE1-%s-qe-theory-details" % tag, "close-details", "wait 1500",
          "runtype Energy", "wait 2000"]
    src = URL(urlpath(s["url"])).replace(" ", "%20")
    calc, wall, last = make_calc(tag, "ML-LiSi-QE", "qe_es", ed=ed, source=src, suffix="_qe%d" % (rank + 1),
                                 label="best site" if rank == 0 else "second site")
    if calc:
        RESULTS[tag].update(site=s["name"], de_ev=s.get("de_ev"), calc=calc)


def dialog_session():
    rows = RESULTS.get("SCREEN", {}).get("rows") or []
    sites = [x for x in rows if not x.get("host")]
    if not sites:
        return
    u = URL(urlpath(sites[0]["url"])).replace(" ", "%20")
    org("select " + u); time.sleep(2)
    m = org("treecontextmenu " + u) or ""
    say("  menu of a finished site calculation:", m)
    items = [x for x in m.split("|") if "Another Code" in x]
    if not items:
        say("  no 'Another Code' item in the menu"); return
    path = items[0].lstrip("~")
    parent = os.path.dirname(urlpath(sites[0]["url"]))
    before = set(os.listdir(parent))
    threading.Timer(0.6, xshot, ("SC6-another-code-dialog", 0)).start()
    r = org("tablecontextclick %s %s" % (u, path), 120)
    time.sleep(4)
    xshot("SC6b-after-dialog")
    org("closetools", 30); time.sleep(3)
    for n in set(os.listdir(parent)) - before:      # the calculation the click made: not a result
        say("  removing the calculation made only for the picture:", n)
        shutil.rmtree(os.path.join(parent, n), ignore_errors=True)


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
        globals()["STOPALL"] = True
    finally:
        stop_ecce()
        time.sleep(5)


def summary():
    say("\n== SUMMARY (energies from Props/TE, Hartree, and in eV)")
    for tag in ("SIMLP", "SIQE", "QE1", "QE2"):
        r = RESULTS.get(tag)
        if not r:
            continue
        te = r.get("TE")
        say("  %-6s state %-10s wall %s s  TE %s Eh = %s eV  cell a,b,c %s" % (
            tag, r.get("state"), "%.0f" % r["wall"] if r.get("wall") else "?", te,
            "%.5f" % (te * HARTREE_EV) if te else "?", ["%.4f" % x for x in r["abc"]] if r.get("abc") else "none"))
    for tag in ("QE1", "QE2"):
        r = RESULTS.get(tag)
        if r:
            say("  %s is MLP site %s (dE_MLP %s eV)" % (tag, r.get("site"), r.get("de_ev")))
    if RESULTS.get("QE1", {}).get("TE") and RESULTS.get("QE2", {}).get("TE"):
        d = (RESULTS["QE2"]["TE"] - RESULTS["QE1"]["TE"]) * HARTREE_EV
        say("  QE: E(site %s) - E(site %s) = %.4f eV (MLP: %.4f eV)" % (
            RESULTS["QE2"]["site"], RESULTS["QE1"]["site"], d,
            (RESULTS["QE2"]["de_ev"] or 0) - (RESULTS["QE1"]["de_ev"] or 0)))
    for k in sorted(RESULTS):
        if k.startswith("S_"):
            say("  %-12s %s wall %.0f s" % (k, RESULTS[k].get("state"), RESULTS[k].get("wall") or 0))


LABELS = """
== CONTROLS USED (exact labels, from the source at this commit)
Organizer: File > New (hook "new URL mlp_es" = MLP (MACE), "new URL qe_es" = Quantum ESPRESSO); calculation menu
  (right click, hooks treecontextmenu / tablecontextmenu print its entries; the lines "menu of a finished site
  calculation" and the two menus printed in the screening session are the labels as the program has them);
  "sitescreendialog" shows the dialog of Follow-up Calculations > Screen Adsorption Sites (MACE)...;
  Site Screening Results; New Calculations in Another Code... (hook "anothercode").
Calculation Editor: Theory Details (Program, Compute on, MACE model), Run type Geometry, Run type Details
  ("Optimize the cell" for MLP, "Optimize cell (variable cell)" for Quantum ESPRESSO), Save, Launch.
Builder: Periodic Builder (create, type Lattice, cell, spacegroup Fd-3m, Generate, Replicate 2 2 2, Show Lattice).
"""


def run():
    global DISP, BASE_ENV
    with xdisplay.Display(screen="1600x1000x24") as d:
        BASE_ENV = d.env(); DISP = BASE_ENV["DISPLAY"]; say("display", DISP)
        assert DISP not in (":0", ":3")
        say("== host", os.uname().nodename, "cores", os.cpu_count(), "stage", STAGE)
        wm = subprocess.Popen([sys.executable, os.path.join(T, "small_wm.py")], env=BASE_ENV)
        stop = threading.Event(); th = threading.Thread(target=shooter, args=(stop,), daemon=True); th.start()
        try:
            session(do_si_mlp)
            if STAGE != "trial":
                session(do_si_qe)
            session(do_host)
            session(screen_session)
            if STAGE != "trial":
                session(continue_session, 0)
                session(continue_session, 1)
                session(dialog_session)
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
