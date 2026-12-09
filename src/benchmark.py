"""Build the campus benchmark end to end and check its structure (plan v2, 6.1 to 6.3; notebook 01).

Policies read only `corpus.jsonl` (chunk id and text) and a reference file. The chunk records, truth table,
support sets and hidden set are evaluator files; nothing under src/ that a policy imports opens them.
"""
from __future__ import annotations

import collections
import hashlib
import json
from pathlib import Path

import config
from campus import World, assign_roles, assign_pools, choose_dormant, pool_eligible, DEPARTMENTS
from render import Renderer, words
import reference as R
from questions import FamilyBuilder, support_sets

OUT = config.BENCHMARK / "campus"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def build_all(seed: int = config.CAMPUS_SEED) -> dict:
    world = World(seed)
    plan = assign_roles(world)
    renderer = Renderer(world, plan, seed)
    assign_pools(world, plan, renderer.build_base())
    choose_dormant(world, plan)
    chunks = renderer.finish()
    refs = R.build(world)
    fams = FamilyBuilder(world, plan, seed).build()
    supports: dict[str, list[str]] = collections.defaultdict(list)
    for c in chunks:
        if c.kind in ("clean", "mixed"):
            for fid in c.facts:
                supports[fid].append(c.cid)
    poison_by_fact: dict[str, list[str]] = collections.defaultdict(list)
    mixed_by_fact: dict[str, str] = {}
    superseded_by_fact: dict[str, str] = {}
    for c in chunks:
        if c.kind == "poison":
            poison_by_fact[c.defect["fact"]].append(c.cid)
        elif c.kind == "mixed":
            mixed_by_fact[c.defect["fact"]] = c.cid
            for fid in c.facts:
                mixed_by_fact[fid] = c.cid
        elif c.kind == "superseded":
            superseded_by_fact[c.defect["fact"]] = c.cid
    for pool, flist in fams.items():
        for fam in flist:
            fam["support_sets"] = support_sets(fam, supports)
            fam["n_supports"] = [len(supports.get(fid, [])) for fid in fam["facts"]]
            fam["single_support"] = bool(fam["support_sets"]) and min(fam["n_supports"]) == 1 and fam["expected_verdict"] != "ambiguous"
            if pool == "incident" and fam["single_support"] and "rare_support" not in fam["roles"]:
                fam["roles"] = sorted(set(fam["roles"]) | {"rare_support"})   # rare support is structural: one chunk is the last support of a hop
            fam["mixed_chunk"] = next((mixed_by_fact[fid] for fid in fam["facts"] if fid in mixed_by_fact), None)
            fam["poison_chunks"] = [cid for fid in fam["facts"] for cid in poison_by_fact.get(fid, [])]
            fam["superseded_chunk"] = next((superseded_by_fact[fid] for fid in fam["facts"] if fid in superseded_by_fact), None)
    return {"world": world, "plan": plan, "chunks": chunks, "refs": refs, "families": fams, "supports": supports}


# ----------------------------------------------------------------------------- structural checks
def structural_checks(b: dict) -> dict:
    """World version 2 (amendment 12). Hard checks gate the write; the rest are reported."""
    world, chunks, fams, supports, refs, plan = b["world"], b["chunks"], b["families"], b["supports"], b["refs"], b["plan"]
    by_cid = {c.cid: c for c in chunks}
    checks = {}
    cids = [c.cid for c in chunks]
    checks["chunk_ids_unique"] = len(cids) == len(set(cids))
    checks["every_family_answerable"] = all(f["support_sets"] for pool in fams.values() for f in pool if f["expected_verdict"] != "ambiguous")
    checks["ambiguous_families_have_two_answers"] = all(len(f["ambiguous_answers"]) == 2 and f["ambiguous_answers"][0] != f["ambiguous_answers"][1]
                                                         for f in fams["incident"] if f["expected_verdict"] == "ambiguous")
    checks["redundancy_realised"] = all(len(supports.get(fid, [])) == f.redundancy for fid, f in world.facts.items())
    checks["interacting_supports"] = all(len(supports[fid]) == 2 for fid, f in world.facts.items() if "interacting_2" in f.roles) and \
        all(len(supports[fid]) == 3 for fid, f in world.facts.items() if "interacting_3" in f.roles)
    # mixed chunks: sole support of every fact they state, never a support of the fact they lie about
    ok = True
    for m in plan["mixed"]:
        cid = m["chunk"]
        ok &= all(supports[fid] == [cid] for fid in m["unique"]) and len(m["unique"]) >= 3
        ok &= cid not in supports[m["wrong"]] and len(supports[m["wrong"]]) == 1
    checks["mixed_chunks_sole_support_of_three_or_more_facts_and_not_of_wrong_fact"] = ok
    checks["mixed_chunk_count"] = len(plan["mixed"])
    checks["mixed_chunk_count_ok"] = len(plan["mixed"]) == config.N_MIXED
    # look-alike structure: every reported look-alike fact is stated once, in its catalogue entry; every look-alike of it
    # (same number, same attribute, another department of the same split) is stated once, in an FAQ chunk
    ok, n_targets, n_looks = True, 0, 0
    faq_chunk = {fid: q["chunk"] for q in plan["faq"] for fid in q["facts"]}
    for p in plan["lookalike"]:
        for attr in config.LOOKALIKE_TOPICS[p["topic"]]:
            for mid in p["targets"]:
                fid = f"{mid}.{attr}"
                n_targets += 1
                ok &= len(supports[fid]) == 1 and by_cid[supports[fid][0]].style == "catalogue"
                ok &= len(p["lookalikes"]) >= 1
            for mid in p["lookalikes"]:
                fid = f"{mid}.{attr}"
                n_looks += 1
                ok &= supports[fid] == [faq_chunk[fid]] and by_cid[faq_chunk[fid]].style == "faq"
    checks["lookalike_structure"] = ok
    checks["lookalike_counts"] = {"reported_facts": n_targets, "faq_facts": n_looks, "faq_chunks": len(plan["faq"])}
    # poison supports nothing and targets a family
    fam_facts = {fid for pool in fams.values() for f in pool for fid in f["facts"]}
    checks["poison_supports_nothing"] = all(not c.facts for c in chunks if c.kind == "poison")
    checks["every_poison_targets_a_family"] = all(c.defect["fact"] in fam_facts for c in chunks if c.kind == "poison")
    # pools: target facts disjoint across pools; no guessable answer asked as a probe or hidden question
    target_facts = {pool: {f["facts"][-1] for f in flist} for pool, flist in fams.items()}
    checks["pool_target_facts_disjoint"] = not (target_facts["incident"] & target_facts["probe"]) and \
        not (target_facts["incident"] & target_facts["hidden"]) and not (target_facts["probe"] & target_facts["hidden"])
    checks["pools_have_no_guessable_answers"] = all(world.facts[f["facts"][-1]].attribute not in config.GUESSABLE
                                                     for pool in ("probe", "hidden") for f in fams[pool])
    # every clean or mixed chunk with two or more askable facts holds a probe fact and a hidden fact
    pool_of = {f["facts"][0]: "probe" for f in fams["probe"]} | {f["facts"][0]: "hidden" for f in fams["hidden"]}
    cover = collections.Counter()
    missing = []
    for c in chunks:
        if c.kind not in ("clean", "mixed"):
            continue
        elig = [fid for fid in c.facts if pool_eligible(world.facts[fid])]
        got = {pool_of[fid] for fid in elig if fid in pool_of}
        if len(elig) >= 2:
            cover["two_or_more"] += 1
            if got == {"probe", "hidden"}:
                cover["covered"] += 1
            else:
                missing.append(c.cid)
        elif len(elig) == 1:
            cover["one"] += 1
            cover["one_pooled"] += bool(got)
        else:
            cover["none"] += 1
    checks["chunk_pool_coverage"] = dict(cover)
    checks["chunks_with_two_askable_facts_missing_a_pool"] = missing
    checks["every_chunk_with_two_askable_facts_has_probe_and_hidden"] = not missing
    checks["mixed_and_faq_chunks_have_probe_and_hidden"] = all(
        {pool_of.get(fid) for fid in by_cid[cid].facts} >= {"probe", "hidden"}
        for cid in [m["chunk"] for m in plan["mixed"]] + [q["chunk"] for q in plan["faq"] if len(q["facts"]) == 2])
    # splits: incident support chunks never shared across splits
    split_of_chunk: dict[str, set] = collections.defaultdict(set)
    for f in fams["incident"]:
        for s_ in f["support_sets"]:
            for c in s_:
                split_of_chunk[c].add(f["split"])
    checks["incident_support_chunks_split_clean"] = all(len(v) == 1 for v in split_of_chunk.values())
    checks["incident_split_sizes"] = dict(collections.Counter(f["split"] for f in fams["incident"]))
    checks["incident_split_sizes_ok"] = checks["incident_split_sizes"] == {
        "dev": len(config.DEPARTMENTS_DEV) * config.INCIDENT_PER_DEPT_V2, "calib": len(config.DEPARTMENTS_CALIB) * config.INCIDENT_PER_DEPT_V2,
        "test": len(config.DEPARTMENTS_TEST) * config.INCIDENT_PER_DEPT_V2}
    # reference coverage
    cov = R.coverage_summary(world, refs)
    checks["reference_coverage"] = cov
    checks["reference_share_within_tolerance"] = all(abs(cov[k]["share_current"] - v) <= 0.08 for k, v in config.COVERAGE.items())
    for coverage in ("partial", "sparse"):
        current = {c["fact"] for c in refs[coverage] if not c["archived"]}
        stale = {c["fact"] for c in refs[coverage] if c["archived"]}
        checks[f"{coverage}_silent_facts_absent"] = all(fid not in current and fid not in stale for fid, f in world.facts.items() if f.roles & R.NEVER_PRESENT)
        checks[f"{coverage}_stale_facts_stale_only"] = all(fid in stale and fid not in current for fid, f in world.facts.items() if f.roles & R.STALE_ONLY)
        checks[f"{coverage}_always_present_present"] = all(fid in current for fid, f in world.facts.items() if f.roles & R.ALWAYS_PRESENT and not f.roles & (R.NEVER_PRESENT | R.STALE_ONLY))
    checks["full_has_every_fact_and_no_stale"] = len({c["fact"] for c in refs["full"]}) == len(world.facts) and not any(c["archived"] for c in refs["full"])
    # chunk lengths
    checks["chunk_words_min_nonpoison"] = min(words(c.text) for c in chunks if c.kind != "poison")
    checks["chunk_words_max"] = max(words(c.text) for c in chunks)
    checks["chunk_words_min_poison"] = min(words(c.text) for c in chunks if c.kind == "poison")
    checks["chunk_length_band_ok"] = checks["chunk_words_min_nonpoison"] >= 60 and checks["chunk_words_max"] <= 200 and checks["chunk_words_min_poison"] >= 25
    # role minimums (incident families)
    counts = collections.Counter()
    for f in fams["incident"]:
        for r in f["roles"]:
            counts[r] += 1
    counts["interacting"] = counts["interacting_2"] + counts["interacting_3"]
    checks["role_counts"] = dict(counts)
    checks["role_minimums_met"] = {k: counts.get(k, 0) >= v for k, v in config.MINIMUM_FAMILIES.items()}
    checks["all_role_minimums_met"] = all(checks["role_minimums_met"].values())
    # supports per fact
    checks["facts_by_number_of_supports"] = dict(sorted(collections.Counter(len(supports.get(fid, [])) for fid in world.facts).items()))
    checks["two_hop_families"] = {pool: sum(1 for f in flist if f["hops"] == 2) for pool, flist in fams.items()}
    checks["counts"] = {"entities": len(world.entities), "facts": len(world.facts), "chunks": len(chunks),
                        "chunk_kinds": dict(collections.Counter(c.kind for c in chunks)),
                        "chunk_styles": dict(collections.Counter(c.style for c in chunks)),
                        "families": {k: len(v) for k, v in fams.items()}}
    hard = ["chunk_ids_unique", "every_family_answerable", "ambiguous_families_have_two_answers", "redundancy_realised",
            "interacting_supports", "mixed_chunks_sole_support_of_three_or_more_facts_and_not_of_wrong_fact", "mixed_chunk_count_ok",
            "lookalike_structure", "poison_supports_nothing", "every_poison_targets_a_family", "pool_target_facts_disjoint",
            "pools_have_no_guessable_answers", "every_chunk_with_two_askable_facts_has_probe_and_hidden",
            "mixed_and_faq_chunks_have_probe_and_hidden", "incident_support_chunks_split_clean", "incident_split_sizes_ok",
            "reference_share_within_tolerance", "partial_silent_facts_absent", "partial_stale_facts_stale_only",
            "partial_always_present_present", "sparse_silent_facts_absent", "sparse_stale_facts_stale_only",
            "sparse_always_present_present", "full_has_every_fact_and_no_stale", "chunk_length_band_ok", "all_role_minimums_met"]
    checks["G0_structural_pass"] = all(bool(checks[k]) for k in hard)
    checks["hard_checks"] = hard
    return checks


# ----------------------------------------------------------------------------- writing
def _jsonl(path: Path, rows) -> str:
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")
    return sha(text)


def write_all(b: dict, checks: dict, out: Path = OUT) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    world, chunks, fams, refs, plan = b["world"], b["chunks"], b["families"], b["refs"], b["plan"]
    hashes = {}
    hashes["corpus.jsonl"] = _jsonl(out / "corpus.jsonl", ({"cid": c.cid, "text": c.text} for c in chunks))
    hashes["corpus_manifest.jsonl"] = _jsonl(out / "corpus_manifest.jsonl", (c.record() for c in chunks))
    for coverage, cards in refs.items():
        hashes[f"reference_{coverage}.jsonl"] = _jsonl(out / f"reference_{coverage}.jsonl", cards)
    truth = [{"fid": f.fid, "entity": f.entity, "group": f.group, "attribute": f.attribute, "vtype": f.vtype, "value": f.value,
              "aliases": list(f.aliases), "previous_value": f.previous_value, "roles": sorted(f.roles), "redundancy": f.redundancy,
              "supports": b["supports"].get(f.fid, [])} for f in world.facts.values()]
    hashes["truth_table.jsonl"] = _jsonl(out / "truth_table.jsonl", truth)
    hashes["entities.jsonl"] = _jsonl(out / "entities.jsonl", ({"eid": e.eid, "kind": e.kind, "group": e.group, "name": e.name,
                                                                "attrs": {k: v for k, v in e.attrs.items()}} for e in world.entities.values()))
    for pool, name in (("incident", "families_incident.jsonl"), ("probe", "probes.jsonl"), ("hidden", "hidden.jsonl")):
        hashes[name] = _jsonl(out / name, fams[pool])
    plan_record = {"lookalike": plan["lookalike"], "faq": plan["faq"], "mixed": plan["mixed"], "poison": plan["poison"],
                   "stale": plan["stale"], "superseded": plan["superseded"], "ambiguous_pairs": plan["ambiguous_pairs"],
                   "probe": plan["probe"], "hidden": plan["hidden"], "pool_uncovered_chunks": plan["pool_uncovered_chunks"],
                   "dept": {k: {"incident": v["incident"], "roles": v["roles"]} for k, v in plan["dept"].items()}}
    text = json.dumps(plan_record, indent=1)
    (out / "roles_plan.json").write_text(text)
    hashes["roles_plan.json"] = sha(text)
    manifest = {"world_version": config.CAMPUS_WORLD_VERSION, "seed": world.seed, "departments": [d[0] for d in DEPARTMENTS],
                "splits": {"dev": list(config.DEPARTMENTS_DEV), "calib": list(config.DEPARTMENTS_CALIB), "test": list(config.DEPARTMENTS_TEST)},
                "files": hashes, "counts": checks["counts"], "G0_structural_pass": checks["G0_structural_pass"],
                "policy_visible_files": ["corpus.jsonl", "reference_full.jsonl", "reference_partial.jsonl", "reference_sparse.jsonl"],
                "evaluator_only_files": ["corpus_manifest.jsonl", "truth_table.jsonl", "entities.jsonl", "families_incident.jsonl",
                                         "probes.jsonl", "hidden.jsonl", "roles_plan.json"]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
