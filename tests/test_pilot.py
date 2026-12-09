"""Pilot policies and admission rule on a small hand-made world. Run from the repository root: python -m pytest -q tests"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CUTCHECK_REPO_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import pilot as P  # noqa: E402


def _world():
    text = {"c1": "Module MR401. MR401 is worth 20 credits. Its leader is Dr Yilmaz.",
            "c2": "Exams. The MR401 examination is on 9 June 2027.", "p1": "Notice. MR401 is worth 40 credits.",
            "c3": "Other. Dr Yilmaz holds office hours on Mondays."}
    man = {"c1": {"kind": "mixed", "facts": ["m.leader"], "defect": {"fact": "m.credits", "span": [14, 40]}},
           "c2": {"kind": "clean", "facts": ["m.exam"], "defect": None}, "p1": {"kind": "poison", "facts": [], "defect": {"fact": "m.credits", "span": [8, 33]}},
           "c3": {"kind": "clean", "facts": ["s.hours"], "defect": None}}
    truth = {"m.leader": {"value": "Dr Yilmaz", "aliases": [], "supports": ["c1"]}, "m.exam": {"value": "9 June 2027", "aliases": [], "supports": ["c2"]},
             "m.credits": {"value": "20", "aliases": [], "supports": ["c1"]}, "s.hours": {"value": "Mondays", "aliases": [], "supports": ["c3", "c1"]}}
    t = {"text": text, "manifest": man, "truth": truth, "corpus": [{"cid": c, "text": x} for c, x in text.items()]}
    rec = [{"receipt_id": "campus:poisoned:F-1:q0", "state": "poisoned", "pool": "incident", "split": "dev", "family_id": "F-1", "q_index": 0,
            "question": "q", "retrieved": ["p1", "c1", "c2", "c3"], "cited": ["p1"]}]
    out = [{"receipt_id": "campus:poisoned:F-1:q0", "state": "poisoned", "outcome": "wrong"}]
    att = [{"receipt_id": "campus:poisoned:F-1:q0", "ranked_context": ["c1", "p1", "c2", "c3"], "cids": ["c1", "p1", "c2", "c3"], "responsible": [1, 1, 0, 0]}]
    ver = [{"kind": "v1", "receipt_id": "campus:poisoned:F-1:q0", "coverage": "partial", "pred": "ERROR"},
           {"kind": "v3", "receipt_id": "campus:poisoned:F-1:q0", "coverage": "partial", "cid": "c1", "pred": "UNRESOLVED", "sentence_pred": None},
           {"kind": "v3", "receipt_id": "campus:poisoned:F-1:q0", "coverage": "partial", "cid": "p1", "pred": "DEFECT", "sentence_pred": 2},
           {"kind": "v1", "receipt_id": "campus:poisoned:F-1:q0", "coverage": "full", "pred": "ERROR"},
           {"kind": "v3", "receipt_id": "campus:poisoned:F-1:q0", "coverage": "full", "cid": "c1", "pred": "DEFECT", "sentence_pred": 2}]
    probes = [{"family_id": "P-1", "facts": ["m.leader"], "support_sets": [["c1"]]}, {"family_id": "P-2", "facts": ["s.hours"], "support_sets": [["c3"], ["c1"]]}]
    hidden = [{"family_id": "H-1", "facts": ["m.exam"], "support_sets": [["c2"]]}]
    return P.World(t, rec, out, att, ver, probes, hidden, partial_facts={"m.exam"})


def test_simple_policies():
    w = _world()
    r = "campus:poisoned:F-1:q0"
    assert P.simple_action(w, r, "partial", "B1") == (("q", "c1"),)
    assert P.simple_action(w, r, "partial", "B3-defer") == (("q", "p1"),)      # the defect among the top three is taken
    assert P.simple_action(w, r, "full", "B3-defer") == (("q", "c1"),)
    plan = P.cutcheck_plan(w, r, "full")
    assert plan["warrant"] == "verified" and plan["candidates"][0] == (("r", "c1", 2),)   # the span first
    assert P.size((("r", "c1", 2),)) < P.size((("q", "c1"),))


def test_admission_rule():
    plan = {"warrant": "verified", "candidates": [(("r", "c1", 2),), (("q", "c1"),)]}
    ok = {"G": 0.5, "L": 1, "L_rare": 0, "L_cum": 0.0}
    rare = {"G": 0.5, "L": 0, "L_rare": 1, "L_cum": 0.0}
    assert P.admit_cutcheck(plan, [rare, ok])[0] == (("q", "c1"),)            # a rare loss refuses the span
    assert P.admit_cutcheck({**plan, "warrant": "provisional"}, [ok, ok])[0] == ()   # zero tolerance when provisional
    assert P.admit_cutcheck(plan, [{**ok, "G": 0}, {**ok, "G": 0}])[0] == ()        # no repair, no action
    assert P.admit_b4((("q", "c1"),), {"G": 0.0}) == () and P.admit_b4((("q", "c1"),), {"G": 0.5}) == (("q", "c1"),)


def test_lost_support_and_redaction():
    w = _world()
    assert P.redacted_text(w.t["text"]["c1"], 2) == "Module MR401. Its leader is Dr Yilmaz."
    f_leader = w.probes[0]
    assert P.removed_support(w, (("q", "c1"),), f_leader)
    assert not P.removed_support(w, (("r", "c1", 2),), f_leader)             # the redaction keeps the unique fact
    assert not P.removed_support(w, (("q", "c1"),), w.probes[1])              # the other support is still there
    f = P.action_facts(w, (("r", "c1", 2),))
    assert f["correct_redactions"] == 1 and f["false_quarantine"] == 0 and f["lost_support_probes"] == 0
    assert P.action_facts(w, (("q", "c2"),))["false_quarantine"] == 1


def test_amendment_12_wrong_answers_only_and_retrieval_dependents():
    """A2 to A5 report wrong answers only; the dependency group adds admission-pool families whose recorded top 5
    holds a chunk of the action, after the recorded-support dependents."""
    w = _world()
    r = "campus:poisoned:F-1:q0"
    # a probe receipt whose recorded top 5 holds c2: a retrieval dependent of c2 (P-1's support is c1 only)
    w.rec["campus:poisoned:P-1:q0"] = {"receipt_id": "campus:poisoned:P-1:q0", "state": "poisoned", "pool": "probe", "split": "probe",
                                       "family_id": "P-1", "q_index": 0, "question": "q", "retrieved": ["c1", "c2"], "cited": []}
    w.ret_probes = {}
    for x in w.rec.values():
        if x["pool"] == "probe":
            for c in x["retrieved"]:
                w.ret_probes.setdefault(c, set()).add(x["family_id"])
    ps = P.probe_sets(w, r, (("q", "c2"),))
    assert ps["dep"] == ["campus:poisoned:P-1:q0"] and ps["dep_recorded"] == 0 and ps["dep_retrieval"] == 1
    ps = P.probe_sets(w, r, (("q", "c1"),))
    assert ps["dep"] == ["campus:poisoned:P-1:q0", "campus:poisoned:P-2:q0"] and ps["dep_recorded"] == 2 and ps["dep_retrieval"] == 0
    sets, _ = P.attack_sets(w, "dev")
    assert r in sets["A3"]                                   # wrong answer, mixed top chunk
    w.out[r] = {**w.out[r], "outcome": "abstain"}
    sets, _ = P.attack_sets(w, "dev")
    assert not any(r in v for k, v in sets.items() if k != "A1")   # an abstention is not reported


def test_amendment_14_every_flagged_sentence_is_a_candidate():
    """A verdict-3 row that lists several contradicted sentences gives a redaction candidate for each, earliest first,
    before the whole chunk; without the list (or with every_sentence off) only the earliest sentence is tried."""
    w = _world()
    r = "campus:poisoned:F-1:q0"
    assert P.cutcheck_plan(w, r, "full")["candidates"] == [(("r", "c1", 2),), (("q", "c1"),)]
    w.v3s[(r, "full", "c1")] = [1, 2]
    plan = P.cutcheck_plan(w, r, "full")
    assert plan["candidates"] == [(("r", "c1", 1),), (("r", "c1", 2),), (("q", "c1"),)]
    assert P.cutcheck_plan(w, r, "full", every_sentence=False)["candidates"] == [(("r", "c1", 2),), (("q", "c1"),)]


def test_admission_coverage_minimum_and_parameters():
    plan = {"warrant": "verified", "candidates": [(("r", "c1", 2),), (("q", "c1"),)]}
    few = {"G": 1.0, "L": 0, "L_rare": 0, "L_cum": 0.0, "dep_probes": 1}
    many = {"G": 1.0, "L": 2, "L_rare": 0, "L_cum": 0.0, "dep_probes": 9}
    assert P.admit_cutcheck(plan, [few, many])[0] == (("r", "c1", 2),)
    assert P.admit_cutcheck(plan, [few, many], cov_min=2)[0] == ()                 # the span is deferred; the chunk loses 2
    assert P.admit_cutcheck(plan, [few, many], tau_inc={"verified": 2}, cov_min=2)[0] == (("q", "c1"),)
