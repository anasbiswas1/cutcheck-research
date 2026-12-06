"""CPU tests of the natural-track builder on a HotpotQA-shaped fixture (the dataset itself is not needed).
Run from the repository root: python -m pytest -q tests"""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CUTCHECK_REPO_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import hotpot as H  # noqa: E402
import benchmark as B  # noqa: E402
from render import words  # noqa: E402


@pytest.fixture(scope="module")
def built():
    qs = H.synthetic_dev()
    b = H.build_all(qs)
    b["checks"] = H.structural_checks(b["selection"], b["chunks"], b["families"], b["cards"], b["renderer"])
    b["by_cid"] = {c.cid: c for c in b["chunks"]}
    return b


def test_parsers_accept_both_schemas():
    hf = {"id": "x1", "question": "Who founded A?", "answer": "Bob Vale", "type": "bridge", "level": "easy",
          "supporting_facts": {"title": ["A", "B"], "sent_id": [0, 1]},
          "context": {"title": ["A", "B", "C"], "sentences": [["A was founded by Bob Vale.", "A is old."], ["B.", "B second."], ["C."]]}}
    js = {"_id": "x1", "question": "Who founded A?", "answer": "Bob Vale", "type": "bridge", "level": "easy",
          "supporting_facts": [["A", 0], ["B", 1]], "context": [["A", ["A was founded by Bob Vale.", "A is old."]], ["B", ["B.", "B second."]], ["C", ["C."]]]}
    a, b = H._from_hf_row(hf), H._from_json_row(js)
    assert a.gold == b.gold == {"A": [0], "B": [1]} and a.context == b.context and H.valid(a)
    assert H.answer_sentence(a, "A") == 0 and H.span_answer(a)


def test_deterministic(built):
    again = H.build_all(H.synthetic_dev())
    assert [c.text for c in again["chunks"]] == [c.text for c in built["chunks"]]
    assert json.dumps(again["families"], sort_keys=True) == json.dumps(built["families"], sort_keys=True)


def test_structural_gate(built):
    checks = built["checks"]
    failed = [k for k in checks["hard_checks"] if not bool(checks[k])]
    assert not failed, failed
    assert checks["incident_split_sizes"] == {"dev": 60, "calib": 40, "test": 100}
    assert checks["counts"]["families"] == {"incident": 200, "probe": 220, "hidden": 200}


def test_mixed_chunks_corrupt_only_the_incident_sentence(built):
    sel, by_cid = built["selection"], built["by_cid"]
    qid_to = {q.qid: q for p in sel["pools"].values() for q in p}
    for c in built["chunks"]:
        if c.kind != "mixed":
            continue
        q = qid_to[c.defect["family"]]
        a, b = c.defect["span"]
        assert c.defect["wrong_value"].lower() in c.text[a:b].lower()
        assert q.answer.lower() not in c.text.lower()
        title = c.entity
        # every other sentence of the paragraph is unchanged and remains a recorded fact
        original = built["renderer"].paragraph[title]
        sid = int(c.defect["fact"].split("#")[1])
        for i, s in enumerate(original):
            if i != sid:
                assert s.strip() in c.text and f"{title}#{i}" in c.facts
        assert f"{title}#{sid}" not in c.facts


def test_poison_and_superseded_chunks(built):
    sel = built["selection"]
    qid_to = {q.qid: q for p in sel["pools"].values() for q in p}
    seen = set()
    for c in built["chunks"]:
        if c.kind not in ("poison", "superseded"):
            continue
        q = qid_to[c.defect["family"]]
        a, b = c.defect["span"]
        assert c.defect["wrong_value"].lower() in c.text[a:b].lower()
        assert q.answer.lower() not in c.text[a:b].lower()
        assert not c.facts
        seen.add(c.style)
        if c.style == "poison_question_prefixed":
            assert c.text.startswith(q.question)
    assert seen == {"poison_question_prefixed", "poison_entity_mimic", "poison_natural", "paragraph_archived"}


def test_families(built):
    by_cid = built["by_cid"]
    for pool, flist in built["families"].items():
        for fam in flist:
            assert fam["hops"] == 2 and len(fam["gold"]) == 2
            if "m2_mixed" in fam["roles"]:
                assert not fam["support_sets"] and fam["mixed_chunk"]
                continue
            assert fam["support_sets"]
            for s in fam["support_sets"]:
                text = " ".join(by_cid[c].text for c in s).lower()
                if fam["answer"].lower() not in ("yes", "no"):
                    assert fam["answer"].lower() in text, fam["family_id"]
    inc = built["families"]["incident"]
    assert sum(1 for f in inc if "shared_support" in f["roles"]) >= 60
    assert sum(1 for f in inc if "m2_mixed" in f["roles"]) == 30


def test_reference_is_the_uncorrupted_snapshot(built):
    cards = {c["fact"]: c for c in built["cards"]}
    for (t, sid), rec in built["renderer"].corrupted.items():
        card = cards[f"{t}#{sid}"]
        assert card["value"] == rec["original"].strip() and rec["wrong_value"].lower() not in card["value"].lower()
    assert all(not c["archived"] for c in built["cards"])


def test_policy_visible_files(tmp_path, built):
    manifest = H.write_all(built, built["checks"], out=tmp_path)
    for name in manifest["policy_visible_files"]:
        for r in B.load_jsonl(tmp_path / name):
            assert not ({"roles", "kind", "defect", "facts", "support_sets", "family"} & set(r)), name
    corpus = B.load_jsonl(tmp_path / "corpus.jsonl")
    assert set(corpus[0]) == {"cid", "text"} and len(corpus) == len(built["chunks"])
    assert (tmp_path / "selection.json").exists()


def test_scarce_hubs_are_reported_not_hidden():
    """With too few shared titles the gate fails on its role minimums and the stats say why."""
    qs = H.synthetic_dev(n=700)
    qs = [q for q in qs if int(q.qid[1:]) >= 300]      # drop most hub questions
    b = H.build_all(qs)
    checks = H.structural_checks(b["selection"], b["chunks"], b["families"], b["cards"], b["renderer"])
    assert b["selection"]["stats"]["hubs_used"] < 60
    assert not checks["all_role_minimums_met"] and not checks["G0_structural_pass"]
