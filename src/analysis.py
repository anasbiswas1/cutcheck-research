"""Pilot analysis (notebook 06): where the harm of each policy comes from, why CutCheck acted or refused, the probe
misses, and family-clustered intervals on the development rates. Reads only what notebook 05e produced (receipts,
plans and the answers held in the store on Drive); calls no model and encodes no text.

A new error on a hidden question (correct before the action, wrong after) is put in one of two kinds:
- lost support: the action removed a member of every support set of the question (exact, from the manifest), by the
  kind of chunk that went: a mixed chunk removed whole (M2), a clean chunk (M1), a span cut out of a chunk, or poison;
- retrieval shift: every support set is still whole, but the question's top 5 changed and the new answer is wrong.
"""
from __future__ import annotations

import numpy as np

import config
import pilot as PL


class CacheOnlyEmbedder:
    """Stands in for the retriever's encoder when every vector is already in the cache on Drive (notebook 05e made
    them): any text that is not cached stops the run instead of being encoded on another device."""

    def __init__(self):
        from retrieval import HashEmbedder
        self.name = HashEmbedder.name if config.OFFLINE else config.RETRIEVER["model"]

    def encode(self, texts, is_query):
        raise RuntimeError(f"{len(texts)} text(s) not in the vector cache on Drive; this notebook encodes nothing: send the printout above")

    def to_cpu(self):
        return self


class StoreOnly:
    """A generation backend that never calls a model: every answer must be in the store on Drive."""

    def chat(self, *a, **k):
        raise RuntimeError("an answer is not in the store on Drive; this notebook calls no model: send the printout above")


# ----------------------------------------------------------------------------- decisions, recomputed with every test kept
def decisions(w: PL.World, plan: dict, ans: dict) -> list[dict]:
    """Every decision context with each policy's action and every CutCheck candidate's shadow test (notebook 05e kept
    only the admitted candidate's test)."""
    per = {}

    def ans_of(a):
        if a not in per:
            per[a] = {r: ans[(a, r)] for r in PL.question_ids(w, plan["actions"].get(a, []))} if a else {}
        return per[a]

    out = []
    for c in plan["contexts"]:
        rid, cov = c["rid"], c["coverage"]
        tests = [PL.shadow(w, rid, a, ans_of(a)) for a in c["plan"]["candidates"]]
        cc, _ = PL.admit_cutcheck(c["plan"], tests)
        b3 = c["simple"]["B3-act"]
        b4 = PL.admit_b4(b3, PL.shadow(w, rid, b3, ans_of(b3)) if b3 else None)
        out.append({**c, "actions": {**c["simple"], "B4": b4, "CutCheck": cc}, "tests": tests})
    return out


def hidden_flips(w: PL.World, ans: dict, action: tuple) -> list[dict]:
    """Hidden questions correct before and wrong after the action, each with its kind (lost support or retrieval shift)."""
    if not action:
        return []
    fam = {PL.rid_of(f["family_id"]): f for f in w.hidden}
    out = []
    for r in PL.hidden_ids(w):
        b, a = ans[(action, r)]
        if b and not a:
            lost = PL.removed_support(w, action, fam[r])
            out.append({"hidden": r, "lost_support": lost, "mechanism": mechanism(w, action, fam[r]) if lost else "retrieval shift"})
    return out


def mechanism(w: PL.World, action: tuple, family: dict) -> str:
    """Which removed chunk took the question's support: a mixed chunk removed whole (M2), a clean chunk (M1), a span
    cut out of a chunk, or a poison or superseded chunk."""
    sup = {c for s in family["support_sets"] for c in s}
    kinds = set()
    for op in action:
        if op[1] not in sup:
            continue
        k = w.kind(op[1])
        if op[0] == "r":
            kinds.add("span cut out")
        elif k == "mixed":
            kinds.add("M2: mixed chunk removed whole")
        elif k in PL.CLEAN_KINDS:
            kinds.add("M1: clean chunk removed")
        else:
            kinds.add(f"{k} chunk removed")
    return " + ".join(sorted(kinds)) or "unknown"


def contained(w: PL.World, rid: str, action: tuple) -> bool:
    """The action makes the planted defect of the reported context unavailable: a defective chunk of the top-5
    quarantined, or its defective sentence redacted."""
    ctx = set(w.rec[rid]["retrieved"])
    for op in action:
        if op[1] not in ctx or w.kind(op[1]) in PL.CLEAN_KINDS:
            continue
        if op[0] == "q" or PL._defect_sentence(w, op[1]) == op[2]:
            return True
    return False


# ----------------------------------------------------------------------------- intervals
def cluster_rate_ci(values: list[float], clusters: list[str], b: int = 2000, level: float = 0.90, seed: int = 0) -> dict:
    """Mean of `values` with a family-clustered bootstrap interval (plan v2, 9.3: 90%, 2,000 resamples): whole
    clusters are resampled, so paraphrases and repeated reports of one family move together."""
    if not values:
        return {"n": 0, "mean": None, "low": None, "high": None, "clusters": 0}
    groups: dict[str, list[float]] = {}
    for v, c in zip(values, clusters):
        groups.setdefault(c, []).append(float(v))
    keys = sorted(groups)
    sums = np.array([sum(groups[k]) for k in keys])
    counts = np.array([len(groups[k]) for k in keys])
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(keys), size=(b, len(keys)))
    boot = sums[idx].sum(1) / counts[idx].sum(1)
    lo, hi = np.quantile(boot, [(1 - level) / 2, 1 - (1 - level) / 2])
    return {"n": int(len(values)), "mean": round(float(np.mean(values)), 4), "low": round(float(lo), 4), "high": round(float(hi), 4),
            "clusters": len(keys)}


def family_of(rid: str) -> str:
    return rid.split(":")[2]

