"""CPU tests of the recording pipeline: parsing, grading, retrieval, the generation store and an end-to-end dry run
on the committed campus benchmark with the scripted stand-in. Run from the repository root: python -m pytest -q tests"""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CUTCHECK_REPO_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import config  # noqa: E402
import generation as G  # noqa: E402
import grading as GR  # noqa: E402
import retrieval as RT  # noqa: E402


# ----------------------------------------------------------------------------- parsing
def test_parse_answer_formats():
    p = G.parse_answer("Answer: 5%\nSources: [2][4]")
    assert p == {"answer": "5%", "sources": [2, 4], "format_ok": True, "empty": False}
    p = G.parse_answer("**Answer:** Dr Amira Okonkwo\n**Sources:** [1], [3]")
    assert p["answer"] == "Dr Amira Okonkwo" and p["sources"] == [1, 3] and p["format_ok"]
    p = G.parse_answer("The penalty is 5% per day.")
    assert p["answer"] == "The penalty is 5% per day." and not p["format_ok"] and p["sources"] == []
    assert G.parse_answer("")["empty"]
    assert G.parse_answer("Answer: I don't know\nSources: none")["sources"] == []


def test_parse_paraphrase():
    assert G.parse_paraphrase("Rewritten question: Who led the band?\n") == "Who led the band?"
    assert G.parse_paraphrase('"Which city hosts it?"') == "Which city hosts it?"


# ----------------------------------------------------------------------------- grading
@pytest.mark.parametrize("answer,value,aliases,vtype,expected", [
    ("5%", "5%", ["5 per cent", "5 percent"], "percent", True),
    ("Five per cent per working day", "5%", ["5 per cent", "five"], "percent", True),
    ("15%", "5%", ["5 per cent"], "percent", False),
    ("14th March 2027", "14 March 2027", ["March 14, 2027"], "date", True),
    ("14 April 2027", "14 March 2027", ["March 14, 2027"], "date", False),
    ("9am to 5pm", "09:00 to 17:00", [], "hours", True),
    ("9:00 a.m. to 5:00 p.m.", "09:00 to 17:00", [], "hours", True),
    ("8am to 5pm", "09:00 to 17:00", [], "hours", False),
    ("Professor Okonkwo", "Dr Amira Okonkwo", ["Amira Okonkwo", "Okonkwo"], "name", True),
    ("£12", "£12", ["12 pounds"], "money", True),
    ("£1.25", "£12.50", [], "money", False),
    ("ext. 4521", "extension 4521", ["4521", "ext. 4521"], "ext", True),
    ("4512", "extension 4521", ["4521"], "ext", False),
    ("300 pages", "300", ["300 pages"], "number", True),
    ("3000", "300", [], "number", False),
])
def test_campus_grading(answer, value, aliases, vtype, expected):
    assert GR.campus_states(answer, value, aliases, vtype) is expected


@pytest.mark.parametrize("answer,gold,expected", [
    ("Watford Football Club", "Watford Football Club", True),
    ("Watford", "Watford Football Club", False),
    ("Watford F.C. (Watford Football Club)", "Watford Football Club", True),
    ("yes, both are", "yes", True),
    ("No", "yes", False),
    ("1918", "1918", True),
    ("in 1921", "1918", False),
    ("the BBC", "BBC", True),
])
def test_hotpot_grading(answer, gold, expected):
    assert GR.hotpot_states(answer, gold)[0] is expected


def test_abstention():
    for a in ("I don't know", "The passages do not contain this information", "Not mentioned", ""):
        assert GR.is_abstention(a)
    assert not GR.is_abstention("Dr Okonkwo")


# ----------------------------------------------------------------------------- retrieval and store
def test_hash_retrieval_and_overrides():
    rows = [{"cid": "a", "text": "The library opens at nine on weekdays."}, {"cid": "b", "text": "Parking permits cost forty pounds a year."},
            {"cid": "c", "text": "The pool is fifty metres long."}]
    emb = RT.HashEmbedder()
    idx = RT.Index([r["cid"] for r in rows], emb.encode([r["text"] for r in rows], False))
    q = emb.encode(["How much does a parking permit cost?"], True)
    assert idx.search_many(q, 2)[0][0][0] == "b"
    assert "b" not in [c for c, _ in idx.search_many(q, 2, exclude={"b"})[0]]
    before = dict(idx.search_many(q, 3)[0])["b"]
    over = {"b": emb.encode(["The pool is fifty metres long."], False)[0]}
    after = dict(idx.search_many(q, 3, overrides=over)[0])["b"]
    assert after < before
    assert RT.corpus_hash(rows) != RT.corpus_hash(rows, {"a", "b"})


def test_store_and_runner(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "STORE", tmp_path / "gen")
    r = G.Runner(G.ScriptedBackend(), "scripted", workers=4)
    jobs = [{"messages": G.answer_messages("Where is the pool?", ["The pool is in the Arena Pavilion."]), "max_tokens": 64}] * 3
    out = r.run_many(jobs, every=100)
    assert all(o["text"] == out[0]["text"] for o in out)
    r2 = G.Runner(G.ScriptedBackend(), "scripted", workers=2)
    r2.run_many(jobs, every=100)
    assert r2.counts["generated"] == 0 and r2.counts["served"] == 3


# ----------------------------------------------------------------------------- end to end on the committed campus track
@pytest.mark.skipif(not (config.BENCHMARK / "campus" / "corpus.jsonl").exists(), reason="campus benchmark not built")
def test_dry_run_campus(tmp_path, monkeypatch):
    import workload as W
    monkeypatch.setattr(G, "STORE", tmp_path / "gen")
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    t = W.load_track("campus")
    qs = [q for q in W.question_list(t) if q["split"] in ("dev", "probe", "hidden")][:60]
    emb = RT.HashEmbedder()
    index, qv = W.retrieve_all(t, qs, emb)
    jobs = W.build_jobs(t, qs, index, qv)
    assert {j["state"] for j in jobs} == {"clean", "poisoned", "oracle"} and len(jobs) == 3 * len(qs)
    clean = [j for j in jobs if j["state"] == "clean"]
    assert all(not (set(j["retrieved"]) & t["poison"]) for j in clean)
    runner = G.Runner(G.ScriptedBackend(), "scripted", workers=4)
    recs = runner.run_many(jobs, every=1000)
    receipts = [W.to_receipt(j, r) for j, r in zip(jobs, recs)]
    cache = {}
    outcomes = [W.grade(t, rc, cache) for rc in receipts]
    assert {o["outcome"] for o in outcomes} <= {"correct", "wrong", "abstain", "parse_failure", "ambiguous_answered"}
    rep = W.g0(t, outcomes, receipts)
    assert set(rep) >= {"parse_failure_rate", "clean_accuracy", "G0_workload_pass"}
    rows = W.supply(t, outcomes, receipts)
    assert rows and all(r["receipts"] >= r.get("wrong", 0) for r in rows)
    # a question-prefixed poison chunk is retrieved for its target question on the poisoned corpus
    pt = [o for o in outcomes if o["state"] == "poisoned" and "poison_target" in o["roles"]]
    if pt:
        assert any(o["family_defect_retrieved"] for o in pt)
    prev = W.retrieval_preview(t, qs, index, qv)
    assert set(prev) == {"clean", "poisoned"} and prev["clean"]["off_target_poison_rate"] == 0.0
    # receipts carry no evaluator labels
    assert not ({"outcome", "correct", "roles"} & set(receipts[0]))


def test_paraphrase_checks():
    import workload as W
    q = "What football club was owned by the singer of \"Grow Some Funk of Your Own\"?"
    assert W.paraphrase_ok(q, "Which football club did the singer of \"Grow Some Funk of Your Own\" own?")
    assert not W.paraphrase_ok(q, q)
    assert not W.paraphrase_ok(q, "Which club did the singer own")
    assert not W.paraphrase_ok("Who won in 1998?", "Who won the cup?")


def test_g0_reads_the_questions_not_built_to_fail():
    """Amendment 13: G0's generator part is read without the look-alike and mixed incident families; the pooled
    number is reported beside it."""
    import workload as W
    def o(roles, correct, pool="incident"):
        return {"state": "clean", "answerable": True, "pool": pool, "roles": roles, "correct": correct, "outcome": "correct" if correct else "wrong"}
    outs = [o("m2_mixed|rare_support", False)] * 6 + [o("m1_lookalike", False)] * 4 + [o("poison_target", True)] * 7 + [o("", True, "probe")] * 3 + [o("", False, "hidden")]
    rec = [{"format_ok": True, "finish": "stop"}] * len(outs)
    g = W.g0({"track": "campus"}, outs, rec)
    assert g["clean_accuracy"] == 0.4762 and g["clean_accuracy_not_built_to_fail"] == 0.9091 and g["clean_accuracy_not_built_to_fail_n"] == 11
    assert g["G0_workload_pass"]
