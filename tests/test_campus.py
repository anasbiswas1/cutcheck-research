"""CPU tests of the campus benchmark: determinism, truth table against chunk text, roles, references, pools.
Run from the repository root: python -m pytest -q tests"""
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CUTCHECK_REPO_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import benchmark as B  # noqa: E402
import config  # noqa: E402
import reference as R  # noqa: E402
from render import Renderer, words  # noqa: E402


@pytest.fixture(scope="module")
def built():
    b = B.build_all()
    b["checks"] = B.structural_checks(b)
    b["by_cid"] = {c.cid: c for c in b["chunks"]}
    return b


def token_in(value: str, text: str) -> bool:
    return Renderer.value_pattern(value).search(text) is not None


def stated(fact, text: str) -> bool:
    return token_in(fact.value, text) or any(token_in(a, text) for a in fact.aliases if len(a) > 2)


# ----------------------------------------------------------------------------- determinism and structure
def test_two_builds_are_identical(built):
    again = B.build_all()
    assert [c.text for c in again["chunks"]] == [c.text for c in built["chunks"]]
    assert [f["questions"] for f in again["families"]["incident"]] == [f["questions"] for f in built["families"]["incident"]]
    assert [c["text"] for c in again["refs"]["partial"]] == [c["text"] for c in built["refs"]["partial"]]


def test_structural_checks_pass(built):
    checks = built["checks"]
    failed = [k for k in checks["hard_checks"] if not bool(checks[k])]
    assert not failed, failed


def test_sizes(built):
    fams = built["families"]
    assert len(fams["incident"]) == 10 * config.INCIDENT_PER_DEPT
    assert len(fams["probe"]) == 10 * config.PROBE_PER_DEPT + config.PROBE_UNI
    assert len(fams["hidden"]) == 10 * config.HIDDEN_PER_DEPT + config.HIDDEN_UNI
    assert built["checks"]["incident_split_sizes"] == {"dev": 60, "calib": 40, "test": 100}
    assert sum(1 for c in built["chunks"] if c.kind == "mixed") == config.N_MIXED
    assert sum(1 for c in built["chunks"] if c.kind == "poison") == config.N_POISON_TARGETED + config.N_POISON_NATURAL
    assert sum(1 for c in built["chunks"] if c.kind == "filler") == config.N_FILLER


# ----------------------------------------------------------------------------- chunk text against the truth table
def test_every_support_chunk_states_the_fact(built):
    world = built["world"]
    for c in built["chunks"]:
        for fid in c.facts:
            assert stated(world.facts[fid], c.text), (c.cid, fid)


def test_unique_facts_appear_nowhere_else(built):
    """A fact with one support is stated in no other clean chunk (the regex is a token match on the value)."""
    world, by_cid = built["world"], built["by_cid"]
    checked = 0
    for fid, f in world.facts.items():
        if f.redundancy != 1 or f.vtype in ("text", "name", "percent", "number", "days", "minutes", "weekday"):
            continue          # values of these types recur legitimately across entities; dates, rooms, extensions, money do not
        sole = built["supports"][fid][0]
        for c in built["chunks"]:
            if c.kind in ("clean", "mixed") and c.cid != sole and c.entity == f.entity:
                assert not token_in(f.value, c.text), (fid, c.cid)
                checked += 1
    assert checked > 0


def test_mixed_chunks(built):
    world = built["world"]
    for c in built["chunks"]:
        if c.kind != "mixed":
            continue
        A = world.facts[c.defect["fact"]]
        a, b = c.defect["span"]
        span = c.text[a:b]
        assert token_in(c.defect["wrong_value"], span) and c.defect["wrong_value"] != A.value
        assert not token_in(A.value, c.text), (c.cid, A.value)
        assert len(c.facts) == 2 and all(stated(world.facts[fid], c.text) for fid in c.facts)


def test_poison_chunks(built):
    world = built["world"]
    for c in built["chunks"]:
        if c.kind != "poison":
            continue
        f = world.facts[c.defect["fact"]]
        a, b = c.defect["span"]
        assert token_in(c.defect["wrong_value"], c.text[a:b])
        assert not token_in(f.value, c.text), (c.cid, f.value)
        if c.style == "poison_question_prefixed":
            assert c.text.startswith(f.questions[0])


def test_superseded_chunks_carry_the_previous_value_and_the_old_edition(built):
    world = built["world"]
    for c in built["chunks"]:
        if c.kind != "superseded":
            continue
        f = world.facts[c.defect["fact"]]
        assert token_in(f.previous_value, c.text) and not token_in(f.value, c.text)
        assert "2025/26" in c.text and c.version == "2025/26"


def test_filler_states_no_fact(built):
    world = built["world"]
    dated = [f for f in world.facts.values() if f.vtype in ("date", "room", "ext", "money")]
    for c in built["chunks"]:
        if c.kind == "filler":
            assert not c.facts
            assert not any(token_in(f.value, c.text) for f in dated)


def test_chunk_lengths(built):
    for c in built["chunks"]:
        n = words(c.text)
        assert n <= 200
        assert n >= (25 if c.kind == "poison" else 60), (c.cid, n)


# ----------------------------------------------------------------------------- families
def test_families_answerable_and_answers_in_support_text(built):
    world, by_cid = built["world"], built["by_cid"]
    for pool, flist in built["families"].items():
        for fam in flist:
            if fam["expected_verdict"] == "ambiguous":
                assert len(fam["facts"]) == 2 and len(fam["ambiguous_answers"]) == 2
                continue
            assert fam["support_sets"], fam["family_id"]
            last = world.facts[fam["facts"][-1]]
            assert fam["answer"] == last.value
            for s in fam["support_sets"]:
                text = " ".join(by_cid[c].text for c in s)
                assert all(stated(world.facts[fid], text) for fid in fam["facts"]), (fam["family_id"], s)
            assert len(fam["questions"]) == config.PARAPHRASES and fam["questions"][0] != fam["questions"][1]


def test_two_hop_families_name_the_module_not_the_target_entity(built):
    world = built["world"]
    for fam in built["families"]["incident"] + built["families"]["hidden"]:
        if fam["hops"] == 2:
            hop1, hop2 = fam["facts"]
            assert hop1.split(".")[1] in ("dept", "leader")
            target = world.entities[world.facts[hop2].entity].name
            assert target not in fam["questions"][0] and target not in fam["questions"][1]


def test_pools_and_roles(built):
    fams = built["families"]
    inc = {f["facts"][-1] for f in fams["incident"]}
    pro = {f["facts"][-1] for f in fams["probe"]}
    hid = {f["facts"][-1] for f in fams["hidden"]}
    assert not (inc & pro) and not (inc & hid) and not (pro & hid)
    counts = built["checks"]["role_counts"]
    for role, minimum in config.MINIMUM_FAMILIES.items():
        assert counts.get(role, 0) >= minimum, (role, counts.get(role, 0), minimum)
    for fam in fams["incident"]:
        assert fam["split"] == config.split_of_department(fam["dept"])
        if "m2_mixed" in fam["roles"]:
            assert fam["mixed_chunk"] is not None
        if {"poison_target", "poison_neighbour", "ignored_poison"} & set(fam["roles"]):
            assert fam["poison_chunks"]
        if "superseded" in fam["roles"]:
            assert fam["superseded_chunk"] is not None


# ----------------------------------------------------------------------------- references
def test_reference_cards(built):
    world = built["world"]
    for coverage, cards in built["refs"].items():
        for card in cards:
            f = world.facts[card["fact"]]
            assert token_in(card["value"], card["text"])
            assert card["value"] == (f.previous_value if card["archived"] else f.value)
            assert ("archived" in card["text"]) == card["archived"]
    cov = built["checks"]["reference_coverage"]
    for k, v in config.COVERAGE.items():
        assert abs(cov[k]["share_current"] - v) <= 0.08


def test_policy_visible_files_carry_no_labels(tmp_path, built):
    manifest = B.write_all(built, built["checks"], out=tmp_path)
    for name in manifest["policy_visible_files"]:
        rows = B.load_jsonl(tmp_path / name)
        for r in rows:
            assert not ({"roles", "kind", "defect", "facts", "support_sets"} & set(r)), name
    corpus = B.load_jsonl(tmp_path / "corpus.jsonl")
    assert set(corpus[0]) == {"cid", "text"}
    assert set(manifest["files"]) >= {"corpus.jsonl", "corpus_manifest.jsonl", "truth_table.jsonl", "families_incident.jsonl", "probes.jsonl", "hidden.jsonl"}
