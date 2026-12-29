"""Chapter on spin (H2 dissociation, the methyl radical): the reader's route in
a real ECCE session, driven only by ECCE's own hooks (ECCE_TEST_ORGANIZER,
ECCE_BUILDER_SCRIPT, ECCE_CALCED_SCRIPT, ECCE_TEST_CALCED).  B3LYP/def2-SVP.
  A1  H2 [H][H], rigid scan of H-H 0.6 -> 3.0 A (13 points), closed shell
  A2  the same with "Broken-symmetry singlet" ticked
  SPxxx  BS single points at 0.74 1.2 1.6 2.0 2.5 3.0 A (S2 is one value per run)
  B1  CH3 [CH3] doublet Geometry, Restricted open-shell (default)
  B2  the same, Unrestricted
The Calculation Editor's script runs once per process (the editor lives in
the Organizer's process), so every calculation gets an ECCE session of its own.
The H-H start length is set with Edit > Distort Bonds..., from the length the
first Builder pass (SMILES + Clean) reports.
Runs under run-offload.sh ... run.   usage: spin_walk.py STATE OUT
"""
import os
import signal, sys, time, shutil, subprocess, threading, re, glob, math

STATE, OUT = [os.path.abspath(a) for a in sys.argv[1:3]]
SRC = os.getcwd()
T = os.path.join(SRC, "tests", "apps"); sys.path.insert(0, T)
INSTALL = os.environ["ECCE_TEST_HOME"]; WRAPPERS = os.environ["ECCE_TEST_WRAPPERS"]
os.environ["ECCE_TEST_ANY_BUILD"] = "1"; os.environ["ECCE_TEST_XDISPLAYS"] = "150-199"
BASIS = os.environ.get("SPIN_BASIS", "def2-SVP")
ISO = [("002", math.log10(0.002)), ("005", math.log10(0.005))]   # spin density, both runs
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
    keys = ("BUILDER:", "ECCE_BUILDER_SCRIPT:", "CALCED", "ECCE_CALCED_SCRIPT:", "PLOTSHOT")
    return [l.replace(L, "~L") for l in logtext()[start:end].splitlines() if l.startswith(keys)]


def state(calc):
    try:
        t = open(os.path.join(calc, ".ecce-meta"), errors="replace").read()
    except OSError:
        return "?"
    s = [l.split("\t")[-1].strip() for l in t.splitlines() if "ecce:state" in l]
    return s[-1] if s else "?"


def hh(text):
    """H-H distance from the last two 'BUILDER: atom' lines of a coords dump."""
    at = re.findall(r"BUILDER: atom (\d+) (\S+) (\S+) (\S+) (\S+)", text)
    if len(at) < 2:
        return None
    a, b = at[-2], at[-1]
    return math.dist([float(x) for x in a[2:]], [float(x) for x in b[2:]])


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


def builder_pass1(tag, smiles, shots):
    lines = ["wait 5000", "menustate Add from SMILES...", "smiles " + smiles, "wait 3000"]
    if shots:
        lines += ["shot B1-%s-after-smiles" % tag]
    lines += ["clean", "wait 4000", "coords"]
    if shots:
        lines += ["shot B2-%s-after-clean" % tag, "saveimage %s/structure-%s.png 2 white" % (OUT, tag)]
    lines += ["savemenu", "wait 3000", "savestate", "quit"]
    return lines


def builder_pass2(tag, delta, scan, shots):
    lines = ["wait 5000", "coords", "constraints select 1", "distortdlg open", "wait 1000",
             "distortdlg fill %.4f" % delta, "wait 500", "distortdlg apply", "wait 1500",
             "distortdlg close", "wait 1000", "coords"]
    if scan:
        lines += ["constraints show", "constraints select 1 2", "constraints scan %d %g yes" % scan,
                  "constraints list", "constraints text"]
        if shots:
            lines += ["wait 1500", "shot B3-%s-scan-constraint" % tag]
    lines += ["savemenu", "wait 3000", "constraints stored", "savestate", "quit"]
    return lines


def make_calc(tag, smiles, runtype, gui=(), target=None, scan=None, mult=None, shots=False):
    """One calculation, in an ECCE session already running.  Returns (calc, wall, last state)."""
    say("== %s: %s, %s, %s%s" % (tag, smiles, runtype, " ".join(gui) or "defaults",
                                 (", H-H %.2f A" % target) if target else ""))
    proj = folder("Spin-" + tag)
    org("select " + URL(proj)); time.sleep(2)
    before = set(os.listdir(proj))
    open(SCR, "w").write("\n".join(builder_pass1(tag, smiles, shots)) + "\n")
    holds = lambda p, n: ["shot hold-%s-%d" % (p, k) for k in range(1, n + 1)]
    lines = ["wait 4000"] + (["shot CE0-%s-editor-new" % tag] if shots else []) + \
        ["info", "code-state", "tool Builder"] + holds("b1" + tag, 10)
    if target is not None:
        lines += ["wait 2000", "tool Builder"] + holds("b2" + tag, 10)
    lines += ["wait 3000"]
    if mult:
        lines += ["mult %d" % mult, "wait 1000"]
    lines += ["basis " + BASIS, "wait 1500", "runtype " + runtype, "wait 1500",
              "details theory", "wait 4000"]
    lines += ["gui %s 1" % g for g in gui]
    lines += ["wait 1000", "info", "wait 4000", "shot CE1-%s-theory-details" % tag,
              "guivalue ES.Theory.DFT.XCFunctionals", "guivalue ES.Theory.ECCEQM.BrokenSymmetry",
              "guivalue ES.Theory.ECCEQM.Unrestricted", "close-details", "wait 1500", "info",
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
    say("  builder pass 1 done:", bool(q1))
    if q1 and target is not None:
        l0 = hh(logtext()[st:q1])
        say("  H-H after SMILES + Clean: %s A" % ("%.4f" % l0 if l0 else "?"))
        delta = target - (l0 or 0.74)
        open(SCR, "w").write("\n".join(builder_pass2(tag, delta, scan, shots)) + "\n")
        RELEASED.add("b1" + tag)
        q2 = waitlog("ECCE_BUILDER_SCRIPT: quit", q1, 300)
        l1 = hh(logtext()[q1:q2]) if q2 else None
        say("  builder pass 2 done: %s, H-H now %s A (wanted %.3f)" % (bool(q2), "%.4f" % l1 if l1 else "?", target))
        RESULTS.setdefault(tag, {})["start_hh"] = l1
        for l in toollines(q1, q2):
            if "constraint" in l or "distort" in l or "FAIL" in l:
                say("   ", l[:400])
        RELEASED.add("b2" + tag)
    else:
        RELEASED.add("b1" + tag)
    if not waitlog("ECCE_CALCED_SCRIPT: shot CE3-%s-launch-panel" % tag, st, 400):
        for l in toollines(st):
            say("   ", l[:400])
        return calc, None, None
    time.sleep(6)
    for w in ("info", "machine", "procs", "threads", "memory", "state"):
        ced("setup launch get " + w)
    for l in toollines(st):
        if l.startswith(("CALCED: guivalue", "CALCED: ES.Theory.ECCEQM", "CALCED: ES.Runtype")) or "FAIL" in l:
            say("   ", l[:300])
    if shots:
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
    while time.time() - t0 < 2 * 3600:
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
    if shots:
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


def harvest(tag, calc):
    out = glob.glob(os.path.join(calc, "Outputs", "*.qmout"))
    text = open(out[0], errors="replace").read() if out else ""
    r = RESULTS.setdefault(tag, {})
    r["E"] = re.findall(r"^energy_total\s+(\S+)", text, re.M)
    r["S2"] = re.findall(r"^s_squared\s+(\S+)", text, re.M)
    r["S2ideal"] = re.findall(r"^s_squared_ideal\s+(\S+)", text, re.M)
    r["bs"] = re.findall(r"^broken_symmetry (.*)", text, re.M)
    tabs = re.findall(r"^begin scan_table[^\n]*\n(.*?)^end scan_table", text, re.S | re.M)
    r["scan"] = [l.split() for l in tabs[-1].splitlines() if l.strip()] if tabs else []
    geoms = re.findall(r"^begin geometry[^\n]*\n(.*?)^end geometry", text, re.S | re.M)
    r["geom"] = geoms[-1].strip() if geoms else ""
    say("  -- %s qmout: energy_total %s | s_squared %s (ideal %s) | broken_symmetry %s" % (
        tag, r["E"][-3:], r["S2"], r["S2ideal"][-1:], r["bs"][-2:]))
    for k in ("TE", "S2"):
        v = prop(calc, k)
        say("  -- Props/%s: %s" % (k, (v or "missing").strip().replace("\n", " | ")[:300]))
    if r["scan"]:
        say("  -- scan_table (point value energy converged):")
        for row in r["scan"]:
            say("     ", " ".join(row))
    if r["geom"]:
        say("  -- final geometry:\n" + "\n".join("     " + l for l in r["geom"].splitlines()))


def viewer(tag, calc, lines, timeout=600):
    open(SCR, "w").write("\n".join(lines + ["wait 1500", "quit"]) + "\n")
    st = len(logtext())
    org("select " + URL(calc)); time.sleep(2)
    org("toolsmenu " + URL(calc))
    org("toolsclick Viewer...")
    waitlog("ECCE_BUILDER_SCRIPT: quit", st, timeout)
    for l in toollines(st):
        if not l.startswith("BUILDER: atom ") or "coords" in l:
            say("   ", l[:500])
    org("closetools", 30); time.sleep(4)


def scan_pictures(tag, calc):
    say("== V %s Viewer: Rigid Scan panel" % tag)
    lines = ["wait 8000", "background 1 1 1", "panel Rigid Scan", "wait 6000", "scanstatus",
             "scancsv %s/scan-%s.csv hartree" % (OUT, tag),
             "scanpng %s/scan-%s.png 1000 700" % (OUT, tag),
             "shot V1-%s-viewer-scan" % tag,
             "plotshot scanpanel-%s 1000 820 Rigid Scan" % tag]
    viewer(tag, calc, lines)


def spin_pictures(tag, calc):
    say("== V %s Viewer: Surfaces panel, Spin Density" % tag)
    lines = ["wait 8000", "background 1 1 1", "coords", "panel MOs", "wait 5000",
             "mofield Spin Density", "wait 1500", "mopanel compute", "wait 5000", "shot V2-%s-surfaces-default" % tag]
    for name, lg in ISO:
        lines += ["moiso %.5f" % lg, "wait 4000", "gridfaces sd-%s-%s" % (tag, name),
                  "rotate 25", "rotatex 20", "viewall",
                  "saveimage %s/spin-%s-iso%s.png 2 white" % (OUT, tag, name),
                  "rotatex -20", "rotate -25", "shot V3-%s-spin-iso%s" % (tag, name)]
    lines += ["plotshot surfacespanel-%s 500 700 MOs" % tag]
    viewer(tag, calc, lines)
    for name, _ in ISO:
        f = os.path.join(STATE, "sd-%s-%s.txt" % (tag, name))
        say("  -- gridfaces sd-%s-%s: %s" % (tag, name, open(f).read().replace("\n", " | ") if os.path.exists(f) else "missing"))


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


BS = "ES.Theory.ECCEQM.BrokenSymmetry"
UHF = "ES.Theory.ECCEQM.Unrestricted"


def do_scan(tag, gui):
    calc, wall, last = make_calc(tag, "[H][H]", "Energy", gui, target=0.6, scan=(12, 0.2), shots=True)
    if last and last.lower() == "complete":
        scan_pictures(tag, calc)


def do_ch3(tag, gui):
    calc, wall, last = make_calc(tag, "[CH3]", "Geometry", gui, mult=2, shots=True)
    if last and last.lower() == "complete":
        spin_pictures(tag, calc)


def do_sp(d):
    make_calc("SP%03d" % round(d * 100), "[H][H]", "Energy", [BS], target=d)


def summary():
    say("\n== SUMMARY (B3LYP/%s)" % BASIS)
    for tag in sorted(RESULTS):
        r = RESULTS[tag]
        say("  %-7s state=%s wall=%s s  E_last=%s  S2=%s  start H-H=%s" % (
            tag, r.get("state"), "%.0f" % r["wall"] if r.get("wall") else "?",
            (r.get("E") or ["?"])[-1], r.get("S2"), "%.4f" % r["start_hh"] if r.get("start_hh") else "-"))
    a1 = {row[1]: row[2] for row in RESULTS.get("A1", {}).get("scan", [])}
    a2 = {row[1]: row[2] for row in RESULTS.get("A2", {}).get("scan", [])}
    if a1 or a2:
        say("  R/A        E(A1 closed)      E(A2 BS)        A2-A1 (kcal/mol)")
        for k in sorted(set(a1) | set(a2), key=float):
            e1, e2 = a1.get(k), a2.get(k)
            dd = "%.2f" % ((float(e2) - float(e1)) * 627.5095) if e1 and e2 else ""
            say("  %-8s %-16s %-16s %s" % (k, e1, e2, dd))


LABELS = """
== CONTROLS USED (exact labels, from the source at this commit)
Organizer: File > New > ECCE-QM calculation (hook "new ... ecceqm_es"); Tools menu (calculation selected) >
  "Electronic Structure Editor..." and "Viewer...".
Calculation Editor: Builder button (Builder tool); Basis set quick pick "def2-SVP"; Run type choice "Energy" (A, SP)
  or "Geometry" (B); Spin multiplicity box "2" (B); Theory "DFT" with functional B3LYP (default, checked by guivalue);
  "Details..." beside Theory opens the theory dialog; box "Open shells":
    radio "Restricted open-shell (ROHF/ROKS)" (default) / radio "Unrestricted (UHF/UKS)" [ES.Theory.ECCEQM.Unrestricted];
    "Closed shell (RHF/RKS), unless a lower open one is looked for:" check box
    " Broken-symmetry singlet (diradical, stretched bond)" [ES.Theory.ECCEQM.BrokenSymmetry];
  Save, Launch (Set-up tab: Launch panel, machine localhost, "Launch").
Builder: Tools > "Add from SMILES..." ([H][H], [CH3]); Clean; Edit > "Distort Bonds..." (atom H1 selected:
  "Change in each bond to H1, in A (positive stretches, negative shrinks):", "All the same:" + Fill, Apply);
  Tools > "Geometry Constraints" panel: atoms 1 2 selected, "Scan..." (Steps 12, step 0.2 A); File > Save.
Viewer: property panel "Rigid Scan" (scan plot, CSV/PNG export); Properties > MOs, field choice "Spin Density"
  (the panel turns into Surfaces),
  "Compute", isovalue slider.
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
            session(do_scan, "A1", [])
            session(do_scan, "A2", [BS])
            session(do_ch3, "B1", [])
            session(do_ch3, "B2", [UHF])
            if not any(len(RESULTS.get(t, {}).get("S2", [])) > 3 for t in ("A2",)):
                for dist in (0.74, 1.2, 1.6, 2.0, 2.5, 3.0):
                    session(do_sp, dist)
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
