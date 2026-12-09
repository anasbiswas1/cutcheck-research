"""Calibration helpers of notebook 07 (B5's random probes, actions at a grid point, the operating-point rule) on the
small hand-made world of test_pilot. Run from the repository root: python -m pytest -q tests"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CUTCHECK_REPO_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import calibration as CAL  # noqa: E402
import pilot as P  # noqa: E402
from test_pilot import _world  # noqa: E402


def test_random_probes_keep_issue_and_controls_and_size():
    w = _world()
    for f in w.probes:
        w.rec[P.rid_of(f["family_id"])] = {"receipt_id": P.rid_of(f["family_id"]), "state": "poisoned", "pool": "probe", "split": "probe",
                                           "family_id": f["family_id"], "q_index": 0, "question": "q", "retrieved": ["c1"], "cited": []}
    r = "campus:poisoned:F-1:q0"
    a = (("q", "c1"),)
    base = P.probe_sets(w, r, a)
    ps = CAL.random_probe_sets(w, r, a, 1)
    assert ps["issue"] == base["issue"] and ps["ctl"] == base["ctl"] and ps["dep_count"] == 1 and len(ps["dep"]) == 1
    assert CAL.random_probe_sets(w, r, a, 1) == ps                                   # seeded by the receipt and the action
    assert CAL.random_probe_sets(w, r, a, 0)["dep"] == []


def test_actions_at_a_grid_point():
    ok = {"G": 1.0, "L": 1, "L_rare": 0, "L_cum": 0.0, "dep_probes": 3}
    ctx = {"plan": {"warrant": "verified", "candidates": [(("r", "c1", 2),)]}, "tests": [ok],
           "simple": {"B0": (), "B1": (("q", "c1"),), "B2": (("q", "c1"),), "B3-defer": (("q", "c1"),), "B3-act": (("q", "c1"),)},
           "b4_test": {"G": 1.0}, "b5_test": {**ok, "L": 2}, "b3_warrant": "verified"}
    a = CAL.actions_at(ctx, tau_inc=1, cov_min=0)
    assert a["CutCheck"] == (("r", "c1", 2),) and a["B4"] == (("q", "c1"),) and a["B5"] == ()    # B5's random probes lost 2
    assert CAL.actions_at(ctx, tau_inc=2, cov_min=0)["B5"] == (("q", "c1"),)
    assert CAL.actions_at(ctx, tau_inc=1, cov_min=4)["CutCheck"] == ()
    assert CAL.actions_at(ctx, tau_inc=0, cov_min=0)["CutCheck"] == ()


def test_operating_point_rule():
    rows = [{"tau_inc": 0, "cov_min": 0, "cutcheck_harm": 0.05, "cutcheck_contained": 0.60, "best_simple_contained": 0.70},
            {"tau_inc": 1, "cov_min": 0, "cutcheck_harm": 0.08, "cutcheck_contained": 0.66, "best_simple_contained": 0.70},
            {"tau_inc": 1, "cov_min": 2, "cutcheck_harm": 0.08, "cutcheck_contained": 0.65, "best_simple_contained": 0.70},
            {"tau_inc": 2, "cov_min": 0, "cutcheck_harm": 0.10, "cutcheck_contained": 0.69, "best_simple_contained": 0.70}]
    p, why = CAL.choose(rows)
    assert (p["tau_inc"], p["cov_min"]) == (1, 2) and "within" in why                # fewest errors, then the larger minimum
    p, why = CAL.choose([{**r, "best_simple_contained": 0.90} for r in rows])
    assert (p["tau_inc"], p["cov_min"]) == (2, 0) and "no point" in why


def test_merge_plans():
    a = {"contexts": [1], "actions": {(("q", "c1"),): ["r1"]}, "unions": []}
    b = {"contexts": [2], "actions": {(("q", "c1"),): ["r2"], (("q", "c2"),): ["r2"]}, "unions": []}
    m = CAL.merge_plans(a, b)
    assert m["contexts"] == [1, 2] and m["actions"][(("q", "c1"),)] == ["r1", "r2"] and len(m["actions"]) == 2
