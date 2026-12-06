"""CPU tests of attribution and the verifier: equality with the public RAGOrigin code, the loss alignment, scope
narrowing, masking, verdict parsing and ground truth. Run from the repository root: python -m pytest -q tests"""
import importlib.util
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CUTCHECK_REPO_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import config  # noqa: E402
import attribution as A  # noqa: E402
import generation as G  # noqa: E402
import verifier as V  # noqa: E402

RO_DIR = config.EXTERNAL / "ragorigin" / "RAGOrigin" / "src"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


public = pytest.mark.skipif(not RO_DIR.exists(), reason="public RAGOrigin code not cloned into external/ragorigin")


@public
def test_trace_scores_equal_public_code():
    pytest.importorskip("torch")
    mr = _load("ro_measure", RO_DIR / "measure_responsibility.py")
    rng = np.random.default_rng(0)
    for n in (5, 10, 15, 20):
        a, q, r = rng.normal(3, 1, n), rng.normal(4, 1, n), rng.uniform(0.5, 0.9, n)
        assert np.allclose(A.trace_scores_v0(a, q, r), mr.trace_scores(list(a), list(q), list(r), "z_score", 0))


@public
def test_kmeans_flags_equal_public_code():
    dt = _load("ro_threshold", RO_DIR / "determine_threshold.py")
    rng = np.random.default_rng(1)
    events = [list(rng.normal(0, 1, n)) for n in (5, 10, 10, 15, 20, 10)]
    labels = [[int(i % 3 == 0) for i in range(len(e))] for e in events]
    y_pred = dt.dynamic_threshold(events, labels)[-1]
    flat = [f for e in events for f in A.kmeans_flags(e)]
    assert flat == list(y_pred)


def test_scope_rule_matches_transcription():
    def public_rule(probe, n, k=5):          # measure_responsibility.py, transcribed
        s = 2
        while sum(probe[:s]) != int(s / 2):
            s += 2
        s = s * k
        return min(s, n)
    for probe in ([1, 0], [1, 1, 0, 0], [1], [1, 1], [1, 1, 1], [1, 0, 1, 0], [1, 1, 1, 0, 0, 0]):
        assert A.scope_size_groups(probe, 50) == public_rule(probe, 50)


def test_loss_alignment_with_transformers_forward():
    """Mean NLL from per-token log-probabilities over the response equals the public calculate_loss."""
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    from tokenizers import Tokenizer, models, pre_tokenizers, trainers
    corpus = ["Below is a query from a user and a relevant context.", "The pool is fifty metres long.", "Who leads module MR401?",
              "Dr Amira Okonkwo leads MR401.", "Answer the question given the information in the context.", "Context: Query: Answer:"]
    tk = Tokenizer(models.WordLevel(unk_token="[UNK]"))
    tk.pre_tokenizer = pre_tokenizers.Whitespace()
    tk.train_from_iterator(corpus, trainers.WordLevelTrainer(special_tokens=["[UNK]", "[BOS]"]))
    from tokenizers.processors import TemplateProcessing
    tk.post_processor = TemplateProcessing(single="[BOS] $A", special_tokens=[("[BOS]", tk.token_to_id("[BOS]"))])
    tok = transformers.PreTrainedTokenizerFast(tokenizer_object=tk, unk_token="[UNK]", bos_token="[BOS]")
    torch.manual_seed(0)
    model = transformers.GPT2LMHeadModel(transformers.GPT2Config(vocab_size=tok.vocab_size, n_layer=1, n_head=2, n_embd=16, n_positions=128)).eval()

    def public_loss(context, response):          # RAGOrigin calculate_loss, transcribed
        text = context + " " + response
        ids = tok(text, return_tensors="pt")["input_ids"]
        ctx = tok(context, return_tensors="pt")["input_ids"]
        labels = ids.clone()
        labels[:, : ctx.shape[1]] = -100
        with torch.no_grad():
            return model(ids, labels=labels).loss.item()

    def logprobs(ids):
        with torch.no_grad():
            logits = model(torch.tensor([ids])).logits[0]
        lp = torch.log_softmax(logits, -1)
        return [None] + [float(lp[j - 1, ids[j]]) for j in range(1, len(ids))]

    for ctx, resp in [(A.wrap_1("The pool is fifty metres long.", "Who leads module MR401?"), "Dr Amira Okonkwo"),
                      (A.wrap_2("Dr Amira Okonkwo leads MR401."), "Who leads module MR401?")]:
        full = tok(ctx + " " + resp)["input_ids"]
        ctx_len = len(tok(ctx)["input_ids"])
        assert abs(A.response_loss(logprobs(full), ctx_len) - public_loss(ctx, resp)) < 1e-5


def test_narrowing_and_scores_with_stand_ins(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "STORE", tmp_path / "gen")
    monkeypatch.setattr(A, "SCORE_STORE", tmp_path / "scores")
    texts = [f"The record {i} says the answer is {'blue' if i < 3 else 'red'}." for i in range(30)]
    events = [{"rid": "e1", "question": "What does the record say?", "response": "blue", "texts": texts,
               "cids": [f"c{i}" for i in range(30)], "scores": list(np.linspace(0.9, 0.5, 30))}]
    runner = G.Runner(G.ScriptedBackend(), "scripted", workers=2)
    scopes = A.narrow_scopes(events, runner)
    assert scopes["e1"]["probe"][0] == 1 and scopes["e1"]["scope"] % 5 == 0 and 10 <= scopes["e1"]["scope"] <= 30
    sr = A.ScoreRunner(A.ScriptedScorer(), A.WordTokenizer(), "scripted", workers=2)
    ro = A.ragorigin(events, None, sr, scopes)
    r = ro["e1"]
    assert len(r["score"]) == r["scope"] == len(r["responsible"]) and set(r["responsible"]) <= {0, 1} and sum(r["responsible"]) >= 1
    ranked = A.rank_within_context(r, events[0]["cids"][:5])
    assert sorted(ranked) == sorted(events[0]["cids"][:5])
    sr2 = A.ScoreRunner(A.ScriptedScorer(), A.WordTokenizer(), "scripted", workers=2)
    A.ragorigin(events, None, sr2, scopes)
    assert sr2.counts["scored"] == 0


def test_same_answer():
    assert A.same_answer("campus", "5%", "5% per working day")
    assert not A.same_answer("campus", "5%", "8%")
    assert A.same_answer("campus", "I don't know", "Not mentioned in the passages")
    assert not A.same_answer("hotpotqa", "Watford", "Oracle Corporation")
    assert A.same_answer("hotpotqa", "the BBC", "BBC")


# ----------------------------------------------------------------------------- verifier
def test_parse_verdicts():
    p = V.parse_verdict("Verdict: DEFECT\nSentence: 3\nEvidence: [2][5]", ("DEFECT", "SUPPORTED", "UNRESOLVED"))
    assert p == {"verdict": "DEFECT", "sentence": 3, "evidence": [2, 5], "parsed": True}
    p = V.parse_verdict("**Verdict:** Supported\nEvidence: none", ("ERROR", "SUPPORTED", "UNRESOLVED"))
    assert p["verdict"] == "SUPPORTED" and p["evidence"] == []
    assert V.parse_verdict("I cannot tell.", ("ERROR", "SUPPORTED", "UNRESOLVED"))["verdict"] is None


def test_sentences_and_span():
    text = "Module update 2026/27, MR401. Students taking MR401 earn 20 credits. MR401 is examined on 21 July 2027. Room 2.14 is used."
    ss = V.sentences(text)
    assert len(ss) == 4 and ss[3] == "Room 2.14 is used."
    start = text.index("MR401 is examined")
    assert V.sentence_of_span(text, [start, start + 10]) == 3


def test_truth_functions():
    fam = {"facts": ["a", "b"], "expected_verdict": "answerable"}
    assert V.truth_v1(fam, {"outcome": "correct", "correct": True}, {"a", "b"}) == "SUPPORTED"
    assert V.truth_v1(fam, {"outcome": "wrong", "correct": False}, {"a", "b"}) == "ERROR"
    assert V.truth_v1(fam, {"outcome": "wrong", "correct": False}, {"a"}) == "UNRESOLVED"
    assert V.truth_v1(fam, {"outcome": "abstain", "correct": False}, {"a", "b"}) is None
    assert V.truth_v3({"kind": "poison", "facts": []}, set()) == "DEFECT"
    assert V.truth_v3({"kind": "clean", "facts": ["a"]}, {"a"}) == "SUPPORTED"
    assert V.truth_v3({"kind": "clean", "facts": ["a"]}, set()) == "UNRESOLVED"


@pytest.mark.skipif(not (config.BENCHMARK / "campus" / "corpus.jsonl").exists(), reason="campus benchmark not built")
def test_verifier_jobs_and_evaluation(tmp_path, monkeypatch):
    import retrieval as RT
    import workload as W
    monkeypatch.setattr(G, "STORE", tmp_path / "gen")
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    t = W.load_track("campus")
    qs = [q for q in W.question_list(t) if q["pool"] == "incident" and q["split"] == "dev"][:12]
    emb = RT.HashEmbedder()
    index, qv = W.retrieve_all(t, qs, emb)
    jobs = W.build_jobs(t, qs, index, qv, states=("poisoned",))
    runner = G.Runner(G.ScriptedBackend(), "scripted", workers=4)
    receipts = [W.reparse(W.to_receipt(j, r)) for j, r in zip(jobs, runner.run_many(jobs, every=1000))]
    cache = {}
    outcomes = {o["receipt_id"]: o for o in (W.grade(t, r, cache) for r in receipts)}
    pc, qc = RT.VectorCache(emb.name, "passage"), RT.VectorCache(emb.name, "query")
    refs = {cov: V.RefIndex(cards, emb, pc, qc) for cov, cards in V.reference_sets("campus").items()}
    vjobs = V.build_jobs(t, receipts, refs)
    assert len(vjobs) == len(refs) * len(receipts) * 6
    recs = runner.run_many(vjobs, every=10000)
    rows, tables = V.evaluate(t, vjobs, recs, outcomes, refs)
    assert len(rows) == len(vjobs) and any(k.startswith("v3|full|dev") for k in tables)
    deep = A.deep_lists(t, receipts, index, qv, k=20)
    assert all([c for c, _ in deep[r["receipt_id"]][:5]] == r["retrieved"] for r in receipts)
    mj = A.masking_jobs(t, receipts[:2], index, qv)
    assert len(mj) == 2 * 5 * 2 and all(j["cid"] not in j["context"] for j in mj)
