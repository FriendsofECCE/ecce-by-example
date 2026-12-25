#!/usr/bin/env python3
"""Figures and numbers for the chapter "Methane's orbitals", headless.

    ECCE_TEST_HOME=<install> ECCE_TEST_WRAPPERS=<wrappers> \\
        python3 shots_methane.py <ECCE checkout> <png dir>

The calculation is the one run_methane.py makes (ECCE-QM, B3LYP/6-31G*,
geometry optimisation of CH4) in calculations/methane-orbitals/stored/methane.
Same shape as calculations/localised-bonds/shots_locbonds.py: the tests/apps
harness (isolated HOME, Xvfb) and the Builder's scene hooks.

Pass 1 prints the canonical MO table (MOs:dockedtable), the localised table
(MOs:dockedloctable) and saves the MO Diagram panel.  Pass 2 draws each
orbital surface with mofield/moselect/mopanel compute and saveimage ... white,
every surface at the one isovalue ISO so the pictures compare honestly.
"""
import os, shutil, sys
REPO, PNG = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(REPO, "tests", "apps"))
import apps, fixture, run_tests, xdisplay          # noqa: E402
from ecceqm_builder_test import installLocal        # noqa: E402
from ecceqm_motable_test import parseState          # noqa: E402

SUF = os.environ.get("METHANE_SUF", ".ecce-9.6.0")
CALCS = {"methane": os.path.join(HERE, "stored", "methane")}
ISO = os.environ.get("METHANE_ISO", "-1.3")        # one isovalue for every surface
#  canonical orbital number -> picture name (ORBENG order; 1 is the C 1s core)
CANON = {1: "core-a1", 2: "valence-a1", 3: "t2-x", 4: "t2-y", 5: "t2-z"}
#  localised orbital number -> picture name (order as stored in LOCMOLABEL)
LOCAL = {2: "ch-bond-1", 3: "ch-bond-2"}
VIEWS = (("v1", ["viewall"], []),
         ("v2", ["rotate 90", "viewall"], ["rotate -90"]),
         ("v3", ["rotatex 90", "viewall"], ["rotatex -90"]))


def main():
    xdisplay.SCREEN = os.environ.get("ECCE_XVFB_SCREEN", "1800x1024x24")
    os.makedirs(PNG, exist_ok=True)

    def checkApp(display, name, results, verbose=False):
        folder = os.path.join(fixture.stateDir(), "methane-localdata")
        urls = installLocal(folder, CALCS)
        os.environ["ECCE_LOCAL_DATA"] = folder
        restore = fixture.settleUpgradeNotices()
        out = os.path.join(folder, "shots"); os.makedirs(out, exist_ok=True)
        scene = os.path.join(folder, "scene")
        url = urls["methane"]
        try:
            #  --- tables ---------------------------------------------------
            for shot, mode in (("motable-methane", "MOs:dockedtable"),
                               ("loctable-methane", "MOs:dockedloctable")):
                open(scene, "w").write("plotshot %s 0 0 %s\nhold 1\n" % (shot, mode))
                r = apps.run(display, "builder", args=("-context", url), windowTimeout=120,
                             settle=300, env={"ECCE_PANEL_FULLSCREEN": "1",
                                              "ECCE_VIEWER_SCENE": scene,
                                              "ECCE_VIEWER_SCENE_OUT": out})
                st = parseState(r.log or "", shot)
                print("---- %s header %s" % (shot, st.get("header")))
                for row in st["row"]:
                    print("ROW %s | %s" % (shot, " | ".join(row)))
                src = os.path.join(out, shot + ".png")
                if os.path.exists(src):
                    shutil.copy(src, os.path.join(PNG, shot + SUF + ".png"))
                    os.unlink(src)
                else:
                    print("MISSING %s.png" % shot)

            #  --- the MO diagram --------------------------------------------
            #  Floating, placed clear of the 3-D viewer (which is copied over
            #  it otherwise), after a hold that lets the diagram be built.
            shot = "modiagram-methane"
            open(scene, "w").write("hold 15\nmodioptions 0\nplotshot %s 900 1000 MO Diagram\nhold 2\n" % shot)
            r = apps.run(display, "builder", args=("-context", url), windowTimeout=120, settle=120,
                         env={"ECCE_OPEN_PANEL": "MO Diagram", "ECCE_VIEWER_SCENE": scene,
                              "ECCE_VIEWER_SCENE_OUT": out, "ECCE_PLOTSHOT_POS": "1200,40",
                              "GDK_DPI_SCALE": "1.6", "ECCE_MODIAGRAM_AUFBAU_SCALE": "1"})
            print("\n".join(l for l in (r.log or "").splitlines()
                            if "PLOTSHOT" in l or "FAIL" in l)[-1500:])
            src = os.path.join(out, shot + ".png")
            if os.path.exists(src):
                shutil.copy(src, os.path.join(PNG, shot + SUF + ".png"))
            else:
                print("MISSING %s.png" % shot)
            if os.path.exists(os.path.join(out, "FAILED")):
                print("FAILED(pass1):", open(os.path.join(out, "FAILED")).read())
                os.unlink(os.path.join(out, "FAILED"))

            #  --- orbital surfaces ------------------------------------------
            for field, orbs, tagPrefix in (() if os.environ.get("METHANE_TABLES_ONLY")
                                           else (("MO", CANON, ""),
                                                 ("Localised MO", LOCAL, ""))):
                lines = ["mofield " + field, "background 1 1 1", "moiso " + ISO]
                for n, tag in orbs.items():
                    lines += ["moselect %d" % n, "motable sel-%s-%d" % (tag, n),
                              "mopanel compute", "mosurf surf-%s" % tag]
                    for view, pre, post in VIEWS:
                        lines += pre + ["saveimage %s/methane-%s-%s%s.png 2 white"
                                        % (PNG, tag, view, SUF)] + post
                open(scene, "w").write("\n".join(lines) + "\n")
                r = apps.run(display, "builder", args=("-context", url), windowTimeout=120, settle=900,
                             env={"ECCE_OPEN_PANEL": "MOs", "ECCE_VIEWER_SCENE": scene,
                                  "ECCE_VIEWER_SCENE_OUT": out,
                                  "ECCE_TRANSPARENCY_FALLBACK_MS": "0"})
                print("\n".join(l for l in (r.log or "").splitlines()
                                if "SCENE" in l or "FAIL" in l or "MOPANEL" in l)[-2000:])
                for n, tag in orbs.items():
                    for kind in ("sel-%s-%d" % (tag, n), "surf-%s" % tag):
                        p = os.path.join(out, kind + ".txt")
                        print("%s: %s" % (kind, open(p).read().replace("\n", " ; ")[:400]
                                          if os.path.exists(p) else "missing"))
                if os.path.exists(os.path.join(out, "FAILED")):
                    print("FAILED(%s):" % field, open(os.path.join(out, "FAILED")).read())
                    os.unlink(os.path.join(out, "FAILED"))
        finally:
            restore()
            os.environ.pop("ECCE_LOCAL_DATA", None)
    run_tests.checkApp = checkApp
    sys.argv = [sys.argv[0], "--app", "builder"]
    return run_tests.main()


if __name__ == "__main__":
    sys.exit(main())
