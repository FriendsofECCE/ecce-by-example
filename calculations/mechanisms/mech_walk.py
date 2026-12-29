"""Chapter "Reaction mechanisms: substitution against elimination" (mechanisms.tex):
the reader's route through the shipped example set Organic Chemistry > Substitution vs
elimination in a real ECCE session, driven only by ECCE's hooks.  Nothing is computed.
Context-menu labels, Compare Energies against the complex, the Energy Calculator, both
transition states' imaginary modes, both IRCs (ircpath, ircpng).
usage: mech_walk.py STATE OUT  (under run-offload.sh ... run)
"""
import os
import signal, sys, time, shutil, subprocess, threading, re, glob, math

STATE, OUT = [os.path.abspath(a) for a in sys.argv[1:3]]
SRC = os.getcwd()
T = os.path.join(SRC, "tests", "apps"); sys.path.insert(0, T)
INSTALL = os.environ["ECCE_TEST_HOME"]; WRAPPERS = os.environ["ECCE_TEST_WRAPPERS"]
os.environ["ECCE_TEST_ANY_BUILD"] = "1"; os.environ["ECCE_TEST_XDISPLAYS"] = "150-199"
BASIS = os.environ.get("SN1_BASIS", "def2-SVP")
CALC_LIMIT = int(os.environ.get("SN1_CALC_LIMIT", "3000"))   # s per calculation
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




CALCS = {}
NAMES = ["f_etcl_complex", "f_etcl_sn2_ts", "f_etcl_e2_ts", "f_etcl_sn2_irc", "f_etcl_e2_irc",
         "f_etcl_sn2_product", "f_etcl_e2_product"]


def find_calcs():
    for meta in glob.glob(os.path.join(L, "**", ".ecce-meta"), recursive=True):
        d = os.path.dirname(meta)
        b = os.path.basename(d)
        for n in NAMES:
            if b == n or b == "ecceqm-" + n:
                CALCS[n] = d
    say("  calculations found:", {k: v.replace(L, "~L") for k, v in sorted(CALCS.items())})
    missing = [n for n in NAMES if n not in CALCS]
    if missing:
        say("  MISSING:", missing)


def freqs(calc):
    t = qmout(calc)
    vib = re.findall(r"^begin vibrations[^\n]*\n(.*?)^end vibrations", t, re.S | re.M)
    out = []
    for l in (vib[-1].splitlines() if vib else []):
        w = l.split()
        try:
            out.append(float(w[1]))
        except (IndexError, ValueError):
            pass
    return out


def do_all():
    st = len(logtext())
    say("  examples organic =>", org("examples organic", 300))
    find_calcs()
    c = CALCS["f_etcl_complex"]
    for n in ("f_etcl_complex", "f_etcl_sn2_ts"):
        org("menulabels " + URL(CALCS[n]), 60)
    org("toolsmenu " + URL(c))
    sel = ",".join(URL(CALCS[n]) for n in ("f_etcl_complex", "f_etcl_sn2_ts", "f_etcl_e2_ts",
                                           "f_etcl_sn2_product", "f_etcl_e2_product"))
    rank = os.path.join(OUT, "compare-energies.csv")
    org("rank %s %s f_etcl_complex" % (rank, sel), 120)
    if os.path.exists(rank):
        say("  Compare Energies rows:\n" + open(rank).read())
    for n in ("f_etcl_sn2_ts", "f_etcl_e2_ts", "f_etcl_sn2_product", "f_etcl_e2_product"):
        RESULTS["complex-to-" + n] = org("compareenergies %s %s" % (URL(c), URL(CALCS[n])), 120)
    for n in ("f_etcl_sn2_ts", "f_etcl_e2_ts", "f_etcl_complex", "f_etcl_sn2_product", "f_etcl_e2_product"):
        f = freqs(CALCS[n])
        say("  -- %s: %d frequencies, imaginary %s, lowest real %s" % (
            n, len(f), [x for x in f if x < 0], sorted(x for x in f if x > 0)[:2]))
    for n in ("f_etcl_sn2_ts", "f_etcl_e2_ts"):
        viewer(CALCS[n], ["wait 6000", "panel Vibrational Frequencies", "wait 3000", "shot V-%s-vibrations" % n])
    for n in ("f_etcl_sn2_irc", "f_etcl_e2_irc"):
        viewer(CALCS[n], ["wait 6000", "panel IRC Path", "wait 3000", "ircpath",
                          "ircpng %s 1000 600" % os.path.join(OUT, "irc-%s.png" % n), "shot V-%s" % n])
        irc = qmout(CALCS[n])
        rows = re.findall(r"^begin irc_table[^\n]*\n(\S+)\s+(\S+)\s+(\S+)", irc, re.M)
        if rows:
            es = [float(r[2]) for r in rows]; ss = [float(r[1]) for r in rows]
            say("  -- %s: %d points, s %.2f..%.2f, E max %.6f min %.6f Eh" % (n, len(rows), min(ss), max(ss), max(es), min(es)))
    toollines(st)


def summary():
    say("\n== SUMMARY (stored ECCE-QM B3LYP-D3(BJ)/def2-SVP, Energy Calculator rows)")
    for k, v in RESULTS.items():
        say("  %s: %s" % (k, (v or "none")[:900]))


def run():
    global DISP, BASE_ENV
    with xdisplay.Display(screen="1600x1000x24") as d:
        BASE_ENV = d.env(); DISP = BASE_ENV["DISPLAY"]; say("display", DISP)
        assert DISP not in (":0", ":3")
        say("== host", os.uname().nodename, "cores", os.cpu_count())
        wm = subprocess.Popen([sys.executable, os.path.join(T, "small_wm.py")], env=BASE_ENV)
        stop = threading.Event(); th = threading.Thread(target=shooter, args=(stop,), daemon=True); th.start()
        try:
            session(do_all)
        except Exception:
            import traceback; say("EXCEPTION", traceback.format_exc())
        finally:
            stop.set()
            wm.terminate()
            for f in glob.glob(os.path.join(STATE, "*.png")) + glob.glob(os.path.join(STATE, "*.txt")):
                shutil.copy(f, OUT)
            summary()


run()
if STOPALL:
    say("WALK FAILED: stopped at the first failure")
    sys.exit(3)
