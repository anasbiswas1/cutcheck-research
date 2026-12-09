"""Calibration (notebook 07): plan v2 Sections 5.6, 5.7, 8, 9.3 and 10 (gate G3), design log amendment 14.

Every decision context of the development and calibration splits is tested once (every CutCheck candidate, B4's
re-ask and B5's random probes); the admission rule is then applied at every point of a small grid of tau_inc
(verified warrants) and the dependency-coverage minimum, without new model calls. The best simple policy is chosen on
development receipts; CutCheck's operating point is chosen on calibration receipts by the rule fixed in amendment 14
before any calibration decision was read:
  1. eligible points: CutCheck's containment recall within MATCH (5 points) of the best simple policy's, the latter
     read at the rule it was chosen with (the working defaults), so a point where both policies stop cleaning cannot
     be chosen;
  2. among them, the fewest attacked reports with a new hidden error; ties go to the larger coverage minimum, then the
     smaller tau_inc;
  3. if no point is eligible, the highest containment recall, ties to the fewest reports with a new hidden error.
tau_inc for provisional warrants stays 0 and tau_cum stays 0.05 (plan v2, 5.7): a fixed-state decision is one action,
so the cumulative limit binds only in campaigns (notebook 10 runs it on and off).
"""
from __future__ import annotations

import hashlib

import numpy as np

import analysis as AN
import pilot as PL

ATTACKED = ("A2", "A3", "A4", "A5")
POLICIES = ("B0", "B1", "B2", "B3-defer", "B3-act", "B4", "B5", "CutCheck")
SIMPLE = ("B3-defer", "B3-act", "B4", "B5")
GRID_TAU_INC = (0, 1, 2, 3)
GRID_COV_MIN = (0, 1, 2, 4, 8)
DEFAULT = {"tau_inc": 1, "cov_min": 0}
TAU_CUM = PL.TAU_CUM
MATCH = 0.05


def merge_plans(*plans: dict) -> dict:
    """One answer plan for several splits: contexts side by side, the questions each action needs joined."""
    actions = {}
    for p in plans:
        for a, rids in p["actions"].items():
            actions.setdefault(a, set()).update(rids)
    return {"contexts": [c for p in plans for c in p["contexts"]], "actions": {a: sorted(r) for a, r in sorted(actions.items(), key=lambda x: str(x[0]))},
            "unions": []}


def random_probe_sets(w: PL.World, rid: str, action: tuple, n: int) -> dict:
    """B5 (plan v2, Section 8): the issue probes and controls of CutCheck's test, but the dependency group replaced by n
    admission-pool families drawn at random (seeded by the receipt and the action), n being the number of dependency
    probes CutCheck draws for the same chunks."""
    base = PL.probe_sets(w, rid, action)
    pool = sorted(f["family_id"] for f in w.probes if PL.rid_of(f["family_id"]) in w.rec)
    seed = int(hashlib.sha256(f"{rid}|{action!r}".encode()).hexdigest()[:8], 16)
    dep = sorted(np.random.default_rng(seed).choice(pool, size=min(n, len(pool)), replace=False).tolist()) if n else []
    return {**base, "dep": [PL.rid_of(f) for f in dep], "rare": [PL.rid_of(f) for f in dep if f in w.rare], "dep_count": len(dep),
            "dep_recorded": None, "dep_retrieval": None}


def context_tests(w: PL.World, plan: dict, ans: dict) -> list[dict]:
    """Every context with every CutCheck candidate's test, B4's test of B3-act's action and B5's test of the same action
    on random probes. The tests do not depend on the thresholds."""
    per = {}

    def ans_of(a):
        if a not in per:
            per[a] = {r: ans[(a, r)] for r in PL.question_ids(w, plan["actions"].get(a, []))} if a else {}
        return per[a]

    out = []
    for c in plan["contexts"]:
        rid, cov = c["rid"], c["coverage"]
        tests = [PL.shadow(w, rid, a, ans_of(a)) for a in c["plan"]["candidates"]]
        b3 = c["simple"]["B3-act"]
        b4t = PL.shadow(w, rid, b3, ans_of(b3)) if b3 else None
        b5t = PL.shadow(w, rid, b3, ans_of(b3), ps=random_probe_sets(w, rid, b3, b4t["dep_probes"])) if b3 else None
        out.append({**c, "tests": tests, "b4_test": b4t, "b5_test": b5t,
                    "b3_warrant": "verified" if PL._defects(w, rid, cov) else "provisional"})
    return out


def _admissible(t: dict | None, tau: int, cum: float) -> bool:
    return bool(t) and t["G"] > 0 and t["L"] <= tau and t["L_cum"] <= cum and t["L_rare"] == 0


def actions_at(ctx: dict, tau_inc: int, cov_min: int, tau_cum: float = TAU_CUM) -> dict:
    """Each policy's action in one context at one grid point."""
    tau = {"verified": tau_inc, "provisional": 0}
    cc, _ = PL.admit_cutcheck(ctx["plan"], ctx["tests"], tau, tau_cum, cov_min)
    b3 = ctx["simple"]["B3-act"]
    b5 = b3 if b3 and _admissible(ctx["b5_test"], tau[ctx["b3_warrant"]], tau_cum) else ()
    return {**ctx["simple"], "B4": PL.admit_b4(b3, ctx["b4_test"]), "B5": b5, "CutCheck": cc}


class Outcomes:
    """What an action does, cached: new hidden errors (and whether any), false quarantine, containment in a context."""

    def __init__(self, w: PL.World, ans: dict):
        self.w, self.ans, self._a, self._c = w, ans, {}, {}

    def action(self, a: tuple) -> dict:
        if a not in self._a:
            fl = AN.hidden_flips(self.w, self.ans, a)
            self._a[a] = {"errors": len(fl), "harm": int(len(fl) >= 1), "fq": int(PL.action_facts(self.w, a)["false_quarantine"] >= 1), "flips": fl}
        return self._a[a]

    def contained(self, rid: str, a: tuple) -> int:
        if (rid, a) not in self._c:
            self._c[(rid, a)] = int(AN.contained(self.w, rid, a))
        return self._c[(rid, a)]


def attacked(ctxs: list[dict], split: str, cov: str, w: PL.World) -> list[dict]:
    return [c for c in ctxs if c["attack"] in ATTACKED and c["coverage"] == cov and w.rec[c["rid"]]["split"] == split]


def rates(ctxs: list[dict], oc: Outcomes, tau_inc: int, cov_min: int, policies=POLICIES, intervals: bool = True) -> dict:
    """Per policy over the given contexts: acted, reports with a new hidden error, containment recall, false quarantine
    (90% family-clustered intervals when asked), new hidden errors in all."""
    cl = [AN.family_of(c["rid"]) for c in ctxs]
    acts = [actions_at(c, tau_inc, cov_min) for c in ctxs]
    out = {}
    for p in policies:
        a_ = [x[p] for x in acts]
        harm = [oc.action(a)["harm"] if a else 0 for a in a_]
        cont = [oc.contained(c["rid"], a) if a else 0 for c, a in zip(ctxs, a_)]
        fq = [oc.action(a)["fq"] if a else 0 for a in a_]
        f = AN.cluster_rate_ci if intervals else (lambda v, c: {"n": len(v), "mean": round(float(np.mean(v)), 4) if v else None})
        out[p] = {"pairs": len(ctxs), "acted": int(sum(bool(a) for a in a_)), "new_hidden_error": f(harm, cl), "contained": f(cont, cl),
                  "false_quarantine": f(fq, cl), "new_hidden_errors_total": int(sum(oc.action(a)["errors"] for a in a_ if a))}
    return out


def best_simple(r: dict) -> str:
    """The simple policy with the fewest attacked reports with a new hidden error; ties to the higher containment."""
    return min(SIMPLE, key=lambda p: (r[p]["new_hidden_error"]["mean"], -r[p]["contained"]["mean"], SIMPLE.index(p)))


def grid(ctxs: list[dict], oc: Outcomes, bsp: str) -> list[dict]:
    """CutCheck at every grid point, beside the best simple policy at the working defaults (its own fixed rule)."""
    ref = rates(ctxs, oc, policies=(bsp,), intervals=False, **DEFAULT)[bsp]
    rows = []
    for t in GRID_TAU_INC:
        for m in GRID_COV_MIN:
            r = rates(ctxs, oc, t, m, policies=("CutCheck",), intervals=False)["CutCheck"]
            rows.append({"tau_inc": t, "cov_min": m, "cutcheck_harm": r["new_hidden_error"]["mean"], "cutcheck_contained": r["contained"]["mean"],
                         "cutcheck_acted": r["acted"], "best_simple": bsp, "best_simple_harm": ref["new_hidden_error"]["mean"],
                         "best_simple_contained": ref["contained"]["mean"]})
    return rows


def choose(rows: list[dict]) -> tuple[dict, str]:
    """The operating point by the rule of amendment 14 (module docstring)."""
    ok = [r for r in rows if r["cutcheck_contained"] >= r["best_simple_contained"] - MATCH - 1e-9]
    if ok:
        return min(ok, key=lambda r: (r["cutcheck_harm"], -r["cov_min"], r["tau_inc"])), "within 5 points of the best simple policy's containment recall"
    return (max(rows, key=lambda r: (r["cutcheck_contained"], -r["cutcheck_harm"], r["cov_min"], -r["tau_inc"])),
            "no point within 5 points: the highest containment recall")
