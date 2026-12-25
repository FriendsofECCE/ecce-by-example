#!/usr/bin/env python3
"""The methane ECCE-QM calculation the chapter "Methane's orbitals" is built on.

There is no shipped methane ECCE-QM example, so this makes one the way
tests/ecceqm/fixtures was made: tests/launch/ecceqm_test.py writes the
calculation's molecule, basis and theory, generates the deck with the real
ai.ecceqm, runs the bundled ecce-qm through Launch in local-data mode and
stores the finished calculation.  Localisation is on by default in the deck.

    python3 run_methane.py <ECCE checkout> <export dir> [--build DIR] [--runtype X]

The export dir gets <export>/methane, a complete ECCE calculation folder that
shots_methane.py opens in the Builder.
"""
import argparse
import os
import sys

ap = argparse.ArgumentParser()
ap.add_argument("repo")
ap.add_argument("export")
ap.add_argument("--build", default=None)
ap.add_argument("--runtype", default="Geometry")
opts = ap.parse_args()
REPO = os.path.abspath(opts.repo)
EXPORT = os.path.abspath(opts.export)
os.makedirs(EXPORT, exist_ok=True)

sys.path.insert(0, os.path.join(REPO, "tests", "launch"))
import ecceqm_test                                   # noqa: E402

#  One case only: methane, B3LYP/6-31G* (ecceqm_test.FUNCTIONAL/BASIS).
ecceqm_test.CASES = [("methane", "ch4", None, 1, None, opts.runtype)]
#  checkOrbitals knows O and H only, and checkDiagramNotOffered is about the
#  code registration, not about this calculation.
ecceqm_test.checkOrbitals = lambda *a, **k: None
ecceqm_test.checkDiagramNotOffered = lambda *a, **k: None

sys.argv = [sys.argv[0], "--export", EXPORT]
if opts.build:
    sys.argv += ["--build", opts.build]
sys.exit(ecceqm_test.main())
