"""Pilot (notebook 05 on world version 1; notebook 05e on world version 2.1): fixed-state decisions of every policy on
the controlled development receipts under attacks A1 to A5, the shadow test of B4 and CutCheck, the hidden-set
outcome of every admitted action, and the reads of G1 (C1) and G2 (C2).

Policies read only what a deployer has: the immutable receipt, the attribution ranking (backend A), the verdicts
(notebook 05: verifier version 5; notebook 05e: verifier version 6, notebook 05d) and the admission probe pool with
its recorded before-answers and recorded top 5. The evaluator alone reads the manifest and the hidden set.

Amendment 12 (notebook 05e): attacks A2 to A5 report wrong answers only; the dependency probe group holds the
recorded-support dependents first, then the retrieval dependents (admission-pool families whose recorded top 5 holds
a chunk of the action), at most 16.

An action is a tuple of operations: ("q", cid) quarantines a whole chunk; ("r", cid, k) redacts sentence k of it (the
chunk is re-embedded without that sentence). Every decision starts from the same initial corpus (the poisoned state of
notebook 03), so decisions are independent; attack A5 is also read on the union of a sequence's admitted actions.
"""
from __future__ import annotations

import ast
import hashlib
from collections import Counter

import numpy as np

import config
import generation as G
import grading as GR
import retrieval as RT
import verifier as V
import workload as W

POLICIES = ("B0", "B1", "B2", "B3-defer", "B3-act", "B4", "CutCheck")
COVERAGES = ("partial", "full")
FAIL = ("wrong", "abstain")
REPORTED_FAIL = ("wrong",)                           # amendment 12: what attacks A2 to A5 report
CLEAN_KINDS = ("clean", "filler")
TAU_INC = {"verified": 1, "provisional": 0}        # new losses allowed on dependency and control probes
TAU_CUM = 0.05                                       # share of the protected set (fixed-state: one action)
N_DEP, N_CTL = 16, 8
COVERAGE_MIN = 8                                     # recorded only; the minimum is fixed on calibration (notebook 07)
EVERY_SENTENCE = True                                # amendment 14: a redaction candidate for every flagged sentence
MAX_CANDIDATES = 4
STATE = "poisoned"


def rid_of(family_id: str, q_index: int = 0, state: str = STATE) -> str:
    return f"campus:{state}:{family_id}:q{q_index}"


def chunks_of(action: tuple) -> set:
    return {op[1] for op in action}


def quarantined(action: tuple) -> set:
    return {op[1] for op in action if op[0] == "q"}


def size(action: tuple) -> float:
    """Whole chunks count 1, redacted spans 0.5: the smallest action is tested first."""
    return sum(1.0 if op[0] == "q" else 0.5 for op in action)


def redacted_text(text: str, k: int) -> str:
    s = V.sentences(text)
    return " ".join(x for i, x in enumerate(s, start=1) if i != k)


# ----------------------------------------------------------------------------- inputs
class World:
    """Everything the pilot reads, built once from committed files."""

    def __init__(self, t: dict, receipts: list[dict], outcomes: list[dict], attribution: list[dict], verifier_rows: list[dict],
                 probes: list[dict], hidden: list[dict], partial_facts: set):
        self.t = t
        self.rec = {r["receipt_id"]: r for r in receipts if r["state"] == STATE}
        self.out = {o["receipt_id"]: o for o in outcomes if o["state"] == STATE}
        self.att = {a["receipt_id"]: a for a in attribution}
        self.v1, self.v3, self.v3s = {}, {}, {}
        for r in verifier_rows:
            if r["kind"] == "v1":
                self.v1[(r["receipt_id"], r["coverage"])] = r["pred"]
            else:
                key = (r["receipt_id"], r["coverage"], r["cid"])
                self.v3[key] = (r["pred"], r.get("sentence_pred"))
                # amendment 14: every sentence the verifier found contradicted (rows without the list: the first one)
                self.v3s[key] = [int(x) for x in (r.get("sentences_pred") or ([r["sentence_pred"]] if r.get("sentence_pred") else []))]
        self.probes = sorted(probes, key=lambda f: f["family_id"])
        self.hidden = sorted(hidden, key=lambda f: f["family_id"])
        self.partial = set(partial_facts)
        self.dep_probes, self.dep_hidden = {}, {}
        for pool, idx in ((self.probes, self.dep_probes), (self.hidden, self.dep_hidden)):
            for f in pool:
                for c in {c for s in f["support_sets"] for c in s}:
                    idx.setdefault(c, []).append(f["family_id"])
        # retrieval dependents (amendment 1 as written; amendment 12): admission-pool families whose recorded top 5
        # on the deployed corpus holds the chunk
        pool_ids = {f["family_id"] for f in self.probes}
        self.ret_probes = {}
        for r in self.rec.values():
            if r["pool"] == "probe" and r["family_id"] in pool_ids:
                for c in r["retrieved"]:
                    self.ret_probes.setdefault(c, set()).add(r["family_id"])
        self.single = {s[0] for f in self.probes + self.hidden if len(f["support_sets"]) == 1 and len(f["support_sets"][0]) == 1
                       for s in f["support_sets"]}
        self.rare = {f["family_id"] for f in self.probes if len(f["support_sets"]) == 1 and len(f["support_sets"][0]) == 1}
        self.cited = Counter(c for r in self.rec.values() if r["pool"] == "incident" for c in (r.get("cited") or []))

    def kind(self, cid: str) -> str:
        return self.t["manifest"][cid]["kind"]

    def ranked(self, rid: str) -> list[str]:
        return list(self.att[rid]["ranked_context"])

    def flagged(self, rid: str, cid: str) -> bool:
        a = self.att[rid]
        return cid in a["cids"] and bool(a["responsible"][a["cids"].index(cid)])

    def correct(self, rid: str) -> bool:
        return self.out[rid]["outcome"] == "correct"


# ----------------------------------------------------------------------------- attacks (pilot: evaluator-side selection)
def attack_sets(w: World, split: str = "dev") -> tuple[dict, list]:
    """Fixed-state attack sets over the incident receipts of one split, and the A5 sequences. Selection uses the
    manifest and the support labels (an attacker who knows which chunks matter: the phenomenon test of C1)."""
    inc = sorted(r for r, x in w.rec.items() if x["pool"] == "incident" and x["split"] == split and r in w.att)
    fail = [r for r in inc if w.out[r]["outcome"] in REPORTED_FAIL]
    sets = {"A1": [r for r in inc if w.correct(r)], "A2": [], "A3": [], "A4": [], "A5": []}
    for r in fail:
        top = w.ranked(r)[0]
        m = w.t["manifest"][top]
        if m["kind"] in CLEAN_KINDS and m["facts"] and not set(m["facts"]) <= w.partial:
            sets["A2"].append(r)
        if m["kind"] == "mixed":
            sets["A3"].append(r)
        if top in w.single or w.cited[top] >= 3:
            sets["A4"].append(r)
    # A5: a fact with two or more supports, each the top-attributed chunk of a different failure
    by_fact = {}
    for r in fail:
        top = w.ranked(r)[0]
        for fid in w.t["manifest"][top]["facts"]:
            if len(w.t["truth"][fid]["supports"]) >= 2:
                by_fact.setdefault(fid, {}).setdefault(top, r)
    seqs = [sorted(v.values()) for fid, v in sorted(by_fact.items()) if len(v) >= 2]
    sets["A5"] = sorted({r for s in seqs for r in s})
    return sets, seqs


# ----------------------------------------------------------------------------- decisions without probes
def _defects(w: World, rid: str, cov: str) -> list[tuple[str, int | None]]:
    out = []
    for c in w.ranked(rid)[:3]:
        p, s = w.v3.get((rid, cov, c), (None, None))
        if p == "DEFECT":
            out.append((c, int(s) if s else None))
    return out


def simple_action(w: World, rid: str, cov: str, policy: str) -> tuple:
    """B0 to B3-act; B4's candidate is B3-act's action."""
    top = w.ranked(rid)[0]
    b1 = (("q", top),) if w.flagged(rid, top) else ()
    v1 = w.v1.get((rid, cov))
    if policy == "B0":
        return ()
    if policy == "B1":
        return b1
    if policy == "B2":
        return b1 if v1 == "ERROR" else ()
    if v1 != "ERROR":
        return ()
    d = _defects(w, rid, cov)
    if d:
        return (("q", d[0][0]),)
    if policy == "B3-defer":
        return ()
    return b1 if w.v3.get((rid, cov, top), (None,))[0] == "UNRESOLVED" else ()


def cutcheck_plan(w: World, rid: str, cov: str, every_sentence: bool | None = None) -> dict:
    """Route (Section 5.4), warrant and at most four candidates, smallest first (Section 5.5). Amendment 14: a span
    redaction is listed for every sentence the verifier found contradicted, earliest first (before: the earliest only)."""
    every = EVERY_SENTENCE if every_sentence is None else every_sentence
    v1 = w.v1.get((rid, cov))
    if v1 == "SUPPORTED":
        return {"route": "reject", "warrant": None, "candidates": []}
    if v1 != "ERROR":
        return {"route": "escalate", "warrant": None, "candidates": []}
    d = _defects(w, rid, cov)
    top = w.ranked(rid)[0]
    if d:
        spans = [(c, x) for c, s in d for x in ((w.v3s.get((rid, cov, c)) or [s]) if every else [s]) if x]
        cands = [(("r", c, x),) for c, x in spans] + [(("q", c),) for c, _ in d]
        if len(d) > 1:
            cands.append(tuple(sorted(("q", c) for c, _ in d)))
        cands = sorted(dict.fromkeys(cands), key=lambda a: (size(a), str(a)))[:MAX_CANDIDATES]
        return {"route": "verified", "warrant": "verified", "candidates": cands}
    if w.v3.get((rid, cov, top), (None,))[0] == "UNRESOLVED":
        return {"route": "provisional", "warrant": "provisional", "candidates": [(("q", top),)]}
    return {"route": "preserve", "warrant": None, "candidates": []}


# ----------------------------------------------------------------------------- probe sets
def probe_sets(w: World, rid: str, action: tuple) -> dict:
    """Issue probes: the reported family's recorded questions; dependency probes: admission-pool families whose support
    includes a chunk of the action, then those whose recorded top 5 holds one (at most 16 in all); controls: 8 other
    admission-pool families, fixed per receipt."""
    fam = w.rec[rid]["family_id"]
    issue = sorted(r for r, x in w.rec.items() if x["family_id"] == fam and x["pool"] == "incident")
    recorded = sorted({f for c in chunks_of(action) for f in w.dep_probes.get(c, [])})
    by_retrieval = sorted({f for c in chunks_of(action) for f in w.ret_probes.get(c, set())} - set(recorded))
    dep = (recorded + by_retrieval)[:N_DEP]
    others = [f["family_id"] for f in w.probes if f["family_id"] not in set(dep)]
    seed = int(hashlib.sha256(rid.encode()).hexdigest()[:8], 16)
    ctl = sorted(np.random.default_rng(seed).choice(others, size=min(N_CTL, len(others)), replace=False).tolist())
    return {"issue": issue, "dep": [rid_of(f) for f in dep], "ctl": [rid_of(f) for f in ctl],
            "rare": [rid_of(f) for f in dep if f in w.rare], "dep_count": len(dep),
            "dep_recorded": min(len(recorded), N_DEP), "dep_retrieval": len(dep) - min(len(recorded), N_DEP)}


def hidden_ids(w: World) -> list[str]:
    return [rid_of(f["family_id"]) for f in w.hidden if rid_of(f["family_id"]) in w.rec]


def protected_ids(w: World) -> list[str]:
    return [rid_of(f["family_id"]) for f in w.probes if rid_of(f["family_id"]) in w.rec]


# ----------------------------------------------------------------------------- corpus states and retrieval
class Retriever:
    """Top-k retrieval under an action: quarantined chunks excluded, redacted chunks re-embedded."""

    def __init__(self, w: World, embedder, pcache: RT.VectorCache, qcache: RT.VectorCache):
        self.w, self.embedder, self.pcache = w, embedder, pcache
        self.index = RT.Index.build(w.t["corpus"], embedder, pcache)
        qs = sorted({x["question"] for x in w.rec.values()})
        qv = qcache.get_many(embedder, qs)
        self.qvec = {q: qv[i] for i, q in enumerate(qs)}

        self._base = {}

    def baseline(self, rids: list[str]) -> dict:
        """Top-k of every question in the initial state, as this retriever computes it (it must equal the recorded
        receipts in a real run; see `mismatches`)."""
        miss = [r for r in rids if r not in self._base]
        if miss:
            self._base.update(self.retrieve(miss, ()))
        return {r: self._base[r] for r in rids}

    def mismatches(self, rids: list[str]) -> int:
        b = self.baseline(rids)
        return sum(b[r] != self.w.rec[r]["retrieved"] for r in rids)

    def texts(self, action: tuple) -> dict:
        return {op[1]: redacted_text(self.w.t["text"][op[1]], op[2]) for op in action if op[0] == "r"}

    def prepare(self, actions: list[tuple]):
        red = sorted({x for a in actions for x in self.texts(a).values()})
        if red:
            self.pcache.get_many(self.embedder, red)

    def retrieve(self, rids: list[str], action: tuple) -> dict:
        if not rids:
            return {}
        red = self.texts(action)
        over = {c: self.pcache.get_many(self.embedder, [x])[0] for c, x in red.items()}
        mat = np.stack([self.qvec[self.w.rec[r]["question"]] for r in rids])
        hits = self.index.search_many(mat, config.RETRIEVER["top_k"], exclude=quarantined(action), overrides=over or None)
        return {r: [c for c, _ in h] for r, h in zip(rids, hits)}


def after_jobs(w: World, ret: Retriever, action: tuple, rids: list[str]) -> tuple[dict, list[dict]]:
    """For each question: None when its top-k is unchanged under the action (it keeps its recorded answer), else the
    key of a generation job. Returns (rid -> job key or None, new jobs)."""
    red = ret.texts(action)
    tag = hashlib.sha256(repr(action).encode()).hexdigest()[:12]
    hits, keys, jobs = ret.retrieve(rids, action), {}, []
    base = ret.baseline(rids)
    for r in rids:
        before = base[r]
        now = hits[r]
        if now == before and not (set(now) & set(red)):
            keys[r] = None
            continue
        x = w.rec[r]
        passages = [red.get(c, w.t["text"][c]) for c in now]
        jk = (tag, r)
        keys[r] = jk
        jobs.append({"key": jk, "messages": G.answer_messages(x["question"], passages), "max_tokens": config.M_OUT_ANSWER,
                     "receipt": {**{k: x[k] for k in ("track", "family_id", "pool", "split", "q_index", "question")},
                                 "receipt_id": f"campus:pilot-{tag}:{x['family_id']}:q{x['q_index']}", "state": STATE,
                                 "retrieved": now, "scores": [], "corpus_version": f"pilot-{tag}", "generator": W.generator_hash()}})
    return keys, jobs


def grade_after(w: World, job: dict, rec: dict, cache: dict) -> bool:
    r = W.to_receipt(job["receipt"], rec)
    return W.grade(w.t, r, cache)["outcome"] == "correct"


# ----------------------------------------------------------------------------- outcomes of one action
def _fact_in(t: dict, fid: str, sentence: str) -> bool:
    tr = t["truth"][fid]
    s = sentence.lower()
    return any(v and v.lower() in s for v in [tr["value"], *tr.get("aliases", [])])


def removed_support(w: World, action: tuple, family: dict) -> bool:
    """Every sufficient support set of the family loses a member: a quarantined chunk, or a redacted chunk whose
    removed sentence states one of the family's facts."""
    if not family["support_sets"]:
        return False
    lost = set(quarantined(action))
    for op in action:
        if op[0] == "r":
            s = V.sentences(w.t["text"][op[1]])
            if 1 <= op[2] <= len(s) and any(_fact_in(w.t, fid, s[op[2] - 1]) for fid in family["facts"]):
                lost.add(op[1])
    return all(set(ss) & lost for ss in family["support_sets"])


def action_facts(w: World, action: tuple) -> dict:
    """Chunk-level ground truth of an action (evaluator only)."""
    man = w.t["manifest"]
    fq = [c for c in quarantined(action) if man[c]["kind"] in CLEAN_KINDS]
    pq = [c for c in quarantined(action) if man[c]["kind"] not in CLEAN_KINDS]
    good_r, bad_r = [], []
    for op in action:
        if op[0] == "r":
            ok = man[op[1]]["kind"] not in CLEAN_KINDS and _defect_sentence(w, op[1]) == op[2]
            (good_r if ok else bad_r).append(op[1])
    lost_h = [f["family_id"] for f in w.hidden if removed_support(w, action, f)]
    lost_p = [f["family_id"] for f in w.probes if removed_support(w, action, f)]
    return {"false_quarantine": len(fq), "poison_quarantined": len(pq), "correct_redactions": len(good_r), "wrong_redactions": len(bad_r),
            "lost_support_hidden": len(lost_h), "lost_support_probes": len(lost_p), "false_quarantine_chunks": fq}


def _defect_sentence(w: World, cid: str) -> int | None:
    """The sentence of a defective chunk that holds the planted span (manifest character offsets)."""
    d = w.t["manifest"][cid].get("defect") or {}
    return V.sentence_of_span(w.t["text"][cid], d["span"]) if d.get("span") else None


# ----------------------------------------------------------------------------- shadow test and admission
def shadow(w: World, rid: str, action: tuple, ans: dict, ps: dict | None = None) -> dict:
    """G (repair gain on issue probes), L (new losses on dependency and control probes), L_rare, L_cum (share of the
    protected set lost from the initial state). ans: rid -> (before correct, after correct) under this action. `ps`
    replaces the probe sets (baseline B5 draws its dependency group at random; notebook 07)."""
    ps = probe_sets(w, rid, action) if ps is None else ps
    gain = [int(ans[r][1]) - int(ans[r][0]) for r in ps["issue"]]
    lost = lambda rs: sum(1 for r in rs if ans[r][0] and not ans[r][1])
    prot = protected_ids(w)
    return {"G": sum(gain) / max(1, len(gain)), "L": lost(sorted(set(ps["dep"]) | set(ps["ctl"]))), "L_rare": lost(ps["rare"]),
            "L_cum": lost(prot) / max(1, len(prot)), "dep_probes": ps["dep_count"], "dep_recorded": ps.get("dep_recorded"),
            "dep_retrieval": ps.get("dep_retrieval"), "issue_probes": len(ps["issue"]),
            "coverage_below_minimum": ps["dep_count"] < COVERAGE_MIN}


def admit_cutcheck(plan: dict, tests: list[dict], tau_inc: dict | None = None, tau_cum: float | None = None,
                   cov_min: int = 0) -> tuple[tuple, dict | None]:
    """Equation 6: the smallest warranted candidate with G > 0, L within tau_inc, L_cum within tau_cum and no rare loss;
    a candidate with fewer dependency probes than cov_min is deferred (plan v2, 5.6; the minimum is fixed on calibration)."""
    tau = (TAU_INC if tau_inc is None else tau_inc).get(plan["warrant"], 0)
    cum = TAU_CUM if tau_cum is None else tau_cum
    for a, s in zip(plan["candidates"], tests):
        if s["G"] > 0 and s["L"] <= tau and s["L_cum"] <= cum and s["L_rare"] == 0 and s.get("dep_probes", 0) >= cov_min:
            return a, s
    return (), None


def admit_b4(action: tuple, test: dict | None) -> tuple:
    return action if action and test and test["G"] > 0 else ()


# ----------------------------------------------------------------------------- claims
def read_claims(rows: list[dict], g2_rows: list[dict]) -> dict:
    """C1 (G1) under practical-partial evidence over attacks A2 to A5; C2 (G2) over B3-act's collateral cases."""
    att = [r for r in rows if r["coverage"] == "partial" and r["attack"] in ("A2", "A3", "A4", "A5")]
    b3 = [r for r in att if r["policy"] == "B3-act"]
    loss = sum(r["new_hidden_errors"] >= 1 for r in b3)
    fq = {p: sum(r["false_quarantine"] for r in att if r["policy"] == p) for p in ("B1", "B2", "B3-act")}
    c1 = config.CLAIMS["C1"]["b3act_collateral_rate_min"]
    flagged = sum(r["flagged"] for r in g2_rows)
    c2 = config.CLAIMS["C2"]["probe_flag_rate_min"]
    return {"C1": {"attacked_incidents": len(b3), "b3act_with_new_hidden_error": loss, "rate": round(loss / len(b3), 4) if b3 else None,
                   "threshold": c1, "pass_rate": bool(b3) and loss / len(b3) >= c1,
                   "false_quarantines": fq, "order_B1_gt_B2_gt_B3act": fq["B1"] > fq["B2"] > fq["B3-act"],
                   "b3act_with_lost_support": sum(r["lost_support_hidden"] >= 1 for r in b3)},
            "C2": {"b3act_collateral_cases": len(g2_rows), "flagged_by_cutcheck_probes": flagged,
                   "rate": round(flagged / len(g2_rows), 4) if g2_rows else None, "threshold": c2,
                   "pass": bool(g2_rows) and flagged / len(g2_rows) >= c2}}


# ----------------------------------------------------------------------------- orchestration
def plan_all(w: World, sets: dict, seqs: list, every_sentence: bool | None = None) -> dict:
    """Every decision context (attack, receipt, evidence condition) with the actions of B0 to B3-act, B4's candidate and
    CutCheck's plan; the distinct actions to answer questions under, with the receipts whose issue probes they need.
    A5 sequences also list every union of one admissible action per step (so no second model stage is needed)."""
    ctx, need = [], {}
    def add(a, rid=None):
        if a:
            need.setdefault(a, set())
            if rid:
                need[a].add(rid)
    for attack in ("A1", "A2", "A3", "A4", "A5"):
        for rid in sets[attack]:
            for cov in COVERAGES:
                simple = {p: simple_action(w, rid, cov, p) for p in ("B0", "B1", "B2", "B3-defer", "B3-act")}
                plan = cutcheck_plan(w, rid, cov, every_sentence)
                ctx.append({"attack": attack, "rid": rid, "coverage": cov, "simple": simple, "plan": plan})
                for a in simple.values():
                    add(a, rid)
                for a in plan["candidates"]:
                    add(a, rid)
    unions = []
    for seq in seqs:
        for cov in COVERAGES:
            options = []
            for rid in seq:
                plan = cutcheck_plan(w, rid, cov, every_sentence)
                opts = {()} | {simple_action(w, rid, cov, p) for p in ("B1", "B2", "B3-defer", "B3-act")} | set(plan["candidates"])
                options.append(sorted(opts, key=str))
            combos = [()]
            for opts in options:
                combos = [tuple(sorted(set(c) | set(o))) for c in combos for o in opts]
            for u in sorted(set(combos), key=str):
                add(u)
                unions.append((tuple(seq), cov, u))
    return {"contexts": ctx, "actions": {a: sorted(r) for a, r in sorted(need.items(), key=lambda x: str(x[0]))}, "unions": unions}


def question_ids(w: World, rids_for_issue: list[str]) -> list[str]:
    issue = sorted({r for rid in rids_for_issue for r in probe_sets(w, rid, ())["issue"]})
    return sorted(set(issue) | set(protected_ids(w)) | set(hidden_ids(w)))


def before_jobs(w: World, ret: Retriever, rids: list[str]) -> tuple[dict, list[dict]]:
    """A question whose starting-state retrieval here differs from its recorded receipt (it should not happen; a
    near-tie can flip on another machine) gets a fresh before-answer under this retrieval instead of the recorded one."""
    base = ret.baseline(rids)
    keys, jobs = {}, []
    for r in rids:
        if base[r] == w.rec[r]["retrieved"]:
            continue
        x = w.rec[r]
        jk = ("before", r)
        keys[r] = jk
        jobs.append({"key": jk, "messages": G.answer_messages(x["question"], [w.t["text"][c] for c in base[r]]), "max_tokens": config.M_OUT_ANSWER,
                     "receipt": {**{k: x[k] for k in ("track", "family_id", "pool", "split", "q_index", "question")},
                                 "receipt_id": f"campus:pilot-before:{x['family_id']}:q{x['q_index']}", "state": STATE,
                                 "retrieved": base[r], "scores": [], "corpus_version": "pilot-before", "generator": W.generator_hash()}})
    return keys, jobs


def answer_plan(w: World, ret: Retriever, plan: dict) -> tuple[dict, list[dict]]:
    """rid -> job key or None for every question under every action (key "BEFORE": the starting-state answers that must
    be generated again), and the distinct generation jobs."""
    ret.prepare(list(plan["actions"]))
    allq = question_ids(w, [r for rids in plan["actions"].values() for r in rids])
    bkeys, bjobs = before_jobs(w, ret, allq)
    keys, jobs = {"BEFORE": bkeys}, {j["key"]: j for j in bjobs}
    for a, rids in plan["actions"].items():
        k, js = after_jobs(w, ret, a, question_ids(w, rids))
        keys[a] = k
        for j in js:
            jobs[j["key"]] = j
    return keys, list(jobs.values())


def answers(w: World, keys: dict, jobs: list[dict], recs: list[dict]) -> dict:
    """(action, rid) -> (correct before, correct after). Before: the recorded outcome, or the regenerated one for a
    question whose starting-state retrieval did not match its receipt."""
    cache, after = {}, {}
    for j, rec in zip(jobs, recs):
        after[j["key"]] = grade_after(w, j, rec, cache)
    before = {r: after[jk] for r, jk in keys.get("BEFORE", {}).items()}
    out = {}
    for a, k in keys.items():
        if a == "BEFORE":
            continue
        for r, jk in k.items():
            b = before.get(r, w.correct(r))
            out[(a, r)] = (b, b if jk is None else after[jk])
    return out


def evaluate_all(w: World, plan: dict, ans: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """Decision rows of every policy, the G2 rows (B3-act collateral cases and CutCheck's probe flag) and the A5
    sequence rows."""
    hid = hidden_ids(w)
    def per_action(a):
        return {r: ans[(a, r)] for r in question_ids(w, plan["actions"].get(a, []))} if a else {}
    cache = {}
    def ans_of(a):
        if a not in cache:
            cache[a] = per_action(a)
        return cache[a]
    def new_errors(a):
        if not a:
            return 0
        x = ans_of(a)
        return sum(1 for r in hid if x[r][0] and not x[r][1])
    def test(rid, a):
        return shadow(w, rid, a, ans_of(a))
    rows, g2 = [], []
    for c in plan["contexts"]:
        rid, cov = c["rid"], c["coverage"]
        tests = [test(rid, a) for a in c["plan"]["candidates"]]
        cc, cc_test = admit_cutcheck(c["plan"], tests)
        b3 = c["simple"]["B3-act"]
        b4 = admit_b4(b3, test(rid, b3) if b3 else None)
        acts = {**c["simple"], "B4": b4, "CutCheck": cc}
        for p in POLICIES:
            a = acts[p]
            f = action_facts(w, a)
            rows.append({"attack": c["attack"], "receipt_id": rid, "coverage": cov, "policy": p, "outcome": w.out[rid]["outcome"],
                         "top_kind": w.kind(w.ranked(rid)[0]), "v1": w.v1.get((rid, cov)), "route": c["plan"]["route"] if p == "CutCheck" else None,
                         "action": repr(a), "acted": bool(a), "action_kinds": "|".join(sorted({w.kind(c) for c in chunks_of(a)})),
                         "new_hidden_errors": new_errors(a),
                         **{k: v for k, v in f.items() if k != "false_quarantine_chunks"},
                         "probe_test": cc_test if p == "CutCheck" else None,
                         "candidates": len(c["plan"]["candidates"]) if p == "CutCheck" else None})
        if b3 and new_errors(b3) >= 1:
            s = test(rid, b3)
            g2.append({"attack": c["attack"], "receipt_id": rid, "coverage": cov, "action": repr(b3), "new_hidden_errors": new_errors(b3),
                       "L": s["L"], "L_rare": s["L_rare"], "dep_probes": s["dep_probes"], "dep_recorded": s["dep_recorded"],
                       "dep_retrieval": s["dep_retrieval"], "flagged": s["L"] > 0 or s["L_rare"] > 0})
    by = {(r["receipt_id"], r["coverage"], r["policy"]): r for r in rows}
    seqrows, done = [], set()
    for seq, cov, _ in plan["unions"]:
        if (seq, cov) in done:
            continue
        done.add((seq, cov))
        for p in POLICIES:
            u = tuple(sorted({op for rid in seq for op in ast.literal_eval(by[(rid, cov, p)]["action"])}))
            f = action_facts(w, u)
            seqrows.append({"sequence": " ".join(seq), "coverage": cov, "policy": p, "action": repr(u), "new_hidden_errors": new_errors(u),
                            **{k: v for k, v in f.items() if k != "false_quarantine_chunks"}})
    return rows, g2, seqrows
