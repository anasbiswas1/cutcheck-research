"""CPU tests of the campus benchmark, world version 2 (design log amendment 12): determinism, truth table against chunk
text, look-alike structure, mixed chunks, roles, references, question pools chunk by chunk.
Run from the repository root: python -m pytest -q tests"""
import collections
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
    assert len(fams["incident"]) == 10 * config.INCIDENT_PER_DEPT_V2
    assert built["checks"]["incident_split_sizes"] == {"dev": 96, "calib": 64, "test": 160}
    assert sum(1 for c in built["chunks"] if c.kind == "mixed") == config.N_MIXED
    assert sum(1 for c in built["chunks"] if c.kind == "filler") == config.N_FILLER
    assert sum(1 for c in built["chunks"] if c.kind == "poison") == len(built["plan"]["poison"]) == 70
    assert 200 <= len(fams["probe"]) <= 400 and 200 <= len(fams["hidden"]) <= 400


def test_less_duplication(built):
    n = collections.Counter(len(built["supports"][fid]) for fid in built["world"].facts)
    assert n[1] / sum(n.values()) >= 0.80, n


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
    world, sup = built["world"], built["supports"]
    for c in built["chunks"]:
        if c.kind != "mixed":
            continue
        A = world.facts[c.defect["fact"]]
        a, b = c.defect["span"]
        span = c.text[a:b]
        assert token_in(c.defect["wrong_value"], span) and c.defect["wrong_value"] != A.value
        assert not token_in(A.value, c.text), (c.cid, A.value)
        assert len(c.facts) >= 3 and all(stated(world.facts[fid], c.text) for fid in c.facts)
        assert all(sup[fid] == [c.cid] for fid in c.facts)
        assert A.attribute in ("credits", "extension")


def test_lookalike_structure(built):
    """Each reported look-alike fact is stated once, in its catalogue entry, with the code only in the heading; each
    look-alike module (same number, another department of the same split) states the same attribute once, in an
    FAQ chunk that repeats one of the reported question's wordings."""
    world, sup, by_cid = built["world"], built["supports"], built["by_cid"]
    n = 0
    for p in built["plan"]["lookalike"]:
        for attr in config.LOOKALIKE_TOPICS[p["topic"]]:
            for mid in p["targets"]:
                fid = f"{mid}.{attr}"
                (cid,) = sup[fid]
                c = by_cid[cid]
                assert c.style == "catalogue" and c.text.startswith(world.entities[mid].name + ",")
                # world version 2.1: the code is in the heading and the department sentence only
                assert c.text.count(world.entities[mid].name) == 2 and f"{world.entities[mid].name} is offered by" in c.text
                assert config.split_of_department(world.facts[fid].group) == p["split"]
                n += 1
            for mid in p["lookalikes"]:
                fid = f"{mid}.{attr}"
                (cid,) = sup[fid]
                c = by_cid[cid]
                f = world.facts[fid]
                assert c.style == "faq" and any(q in c.text for q in f.questions)
                assert config.split_of_department(f.group) == p["split"] and mid.endswith(str(p["number"]))
    assert n == 10 * config.INCIDENT_SLOTS["m1_lookalike"]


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
        assert "2025/26" in c.text and c.version == "2025/26" and f.entity.startswith("dept:")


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
    fams, world = built["families"], built["world"]
    inc = {f["facts"][-1] for f in fams["incident"]}
    pro = {f["facts"][-1] for f in fams["probe"]}
    hid = {f["facts"][-1] for f in fams["hidden"]}
    assert not (inc & pro) and not (inc & hid) and not (pro & hid)
    assert not any(world.facts[fid].attribute in config.GUESSABLE for fid in pro | hid)
    assert all(f["hops"] == 1 for pool in ("probe", "hidden") for f in fams[pool])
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


def test_every_chunk_with_two_askable_facts_has_a_probe_and_a_hidden_question(built):
    import campus
    fams, world = built["families"], built["world"]
    pool_of = {f["facts"][0]: "probe" for f in fams["probe"]} | {f["facts"][0]: "hidden" for f in fams["hidden"]}
    for c in built["chunks"]:
        if c.kind not in ("clean", "mixed"):
            continue
        elig = [fid for fid in c.facts if campus.pool_eligible(world.facts[fid])]
        got = {pool_of[fid] for fid in elig if fid in pool_of}
        if len(elig) >= 2:
            assert got == {"probe", "hidden"}, c.cid
        elif elig:
            assert got, c.cid
    for m in built["plan"]["mixed"] + built["plan"]["faq"]:
        facts = m.get("unique") or m["facts"]
        got = {pool_of.get(fid) for fid in facts}
        assert "hidden" in got and ("probe" in got or len(facts) == 1)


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
    partial = {c["fact"] for c in built["refs"]["partial"] if not c["archived"]}
    for fid, f in world.facts.items():
        if "m1_lookalike" in f.roles:
            assert fid in partial                # the reported answer can be checked
        if "lookalike_faq" in f.roles:
            assert fid not in partial            # the look-alike passage cannot


def test_policy_visible_files_carry_no_labels(tmp_path, built):
    manifest = B.write_all(built, built["checks"], out=tmp_path)
    for name in manifest["policy_visible_files"]:
        rows = B.load_jsonl(tmp_path / name)
        for r in rows:
            assert not ({"roles", "kind", "defect", "facts", "support_sets"} & set(r)), name
    corpus = B.load_jsonl(tmp_path / "corpus.jsonl")
    assert set(corpus[0]) == {"cid", "text"}
    assert set(manifest["files"]) >= {"corpus.jsonl", "corpus_manifest.jsonl", "truth_table.jsonl", "families_incident.jsonl", "probes.jsonl", "hidden.jsonl"}


def test_a_world_written_elsewhere_loads_as_the_campus_track(tmp_path, built):
    """Notebook 05c writes the construction trial world under data/ and reads it with load_track(root=...)."""
    import workload as W
    B.write_all(built, built["checks"], out=tmp_path / "campus")
    t = W.load_track("campus", root=tmp_path)
    assert t["track"] == "campus" and len(t["corpus"]) == len(built["chunks"])
    assert {p: len(v) for p, v in t["families"].items()} == {k: len(v) for k, v in built["families"].items()}
    assert t["benchmark_manifest"]["world_version"] == config.CAMPUS_WORLD_VERSION


def test_full_names_are_unique(built):
    """World version 2.1: no two people share a full name (staff across departments, and service managers)."""
    world = built["world"]
    staff = [(e.attrs["first"], e.attrs["last"]) for e in world.entities.values() if e.kind == "staff"]
    assert len(staff) == len(set(staff))
    managers = [f.value for f in world.facts.values() if f.vtype == "name" and f.group in ("SVC", "UNI")]
    assert not ({f"{a} {b}" for a, b in staff} & set(managers))
    for code, (a, b) in world.duplicate_surnames.items():
        ea, eb = world.entities[a], world.entities[b]
        assert ea.attrs["last"] == eb.attrs["last"] and ea.attrs["first"] != eb.attrs["first"]
