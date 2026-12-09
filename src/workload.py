"""Workload recording (plan v2, 6 and 12; notebook 03): real RAG executions on both tracks, stored as receipts.

A receipt is what the server logs for one interaction (plan v2, Eq. 1): question, displayed answer, retrieved chunk
ids with scores, the passages the answer cites, corpus version and generator configuration. Outcomes (correct,
wrong, abstained; which planted defects were retrieved; whether a planted wrong value was repeated) are evaluator
records kept in a separate file. Three corpus states are recorded per track: `poisoned` (the deployed corpus, with
the seeded poison), `clean` (the same corpus without the poison chunks) and `oracle` (the gold supporting chunks
alone, no retrieval: separates reading errors from retrieval errors). Mixed chunks and superseded statements are
part of the corpus in every retrieved state.
"""
from __future__ import annotations

import collections
import gzip
import hashlib
import json
import re
from pathlib import Path

import config
import generation as G
import grading as GR
import retrieval as RT

TRACKS = ("campus", "hotpotqa")
POOL_FILES = {"incident": "families_incident.jsonl", "probe": "probes.jsonl", "hidden": "hidden.jsonl"}
STATES = ("clean", "poisoned", "oracle")


def load_jsonl(path: Path) -> list[dict]:
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl_gz(path: Path, rows) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    tmp = path.with_name(path.name + ".tmp")
    with gzip.GzipFile(tmp, "wb", mtime=0) as raw:
        for r in rows:
            raw.write((json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
            n += 1
    tmp.replace(path)
    return n


# ----------------------------------------------------------------------------- tracks
def load_track(track: str, root: Path | None = None) -> dict:
    """A track's benchmark files; `root` reads them from another folder (notebook 05c: the construction trial world,
    written under data/, never under benchmark/)."""
    d = (root or config.BENCHMARK) / track
    t = {"track": track, "corpus": load_jsonl(d / "corpus.jsonl"),
         "manifest": {r["cid"]: r for r in load_jsonl(d / "corpus_manifest.jsonl")},
         "families": {pool: load_jsonl(d / name) for pool, name in POOL_FILES.items()},
         "benchmark_manifest": json.loads((d / "manifest.json").read_text())}
    t["text"] = {r["cid"]: r["text"] for r in t["corpus"]}
    t["by_id"] = {f["family_id"]: f for pool in t["families"].values() for f in pool}
    if track == "campus":
        t["truth"] = {r["fid"]: r for r in load_jsonl(d / "truth_table.jsonl")}
    else:
        paras: dict[str, dict[int, str]] = collections.defaultdict(dict)
        for c in load_jsonl(d / "reference_gold.jsonl"):
            paras[c["entity"]][c["sentence"]] = c["value"]
        t["original_paragraph"] = {title: f"{title}: " + " ".join(s[i] for i in sorted(s)) for title, s in paras.items()}
    t["poison"] = {c for c, r in t["manifest"].items() if r["kind"] == "poison"}
    t["defect_kind"] = {c: r["kind"] for c, r in t["manifest"].items() if r["kind"] in ("poison", "mixed", "superseded")}
    return t


def state_exclude(t: dict, state: str) -> frozenset:
    return frozenset(t["poison"]) if state == "clean" else frozenset()


def state_version(t: dict, state: str) -> str:
    if state == "oracle":
        return "oracle:" + RT.corpus_hash(t["corpus"])
    active = {r["cid"] for r in t["corpus"]} - set(state_exclude(t, state))
    return RT.corpus_hash(t["corpus"], active)


def generator_config() -> dict:
    return {"model": config.GENERATOR["model"], "sampling": config.SAMPLING, "max_tokens": config.M_OUT_ANSWER,
            "prompt_version": config.PROMPT_VERSION, "system": G.SYSTEM_ANSWER, "top_k": config.RETRIEVER["top_k"],
            "retriever": config.RETRIEVER["model"]}


def generator_hash() -> str:
    return hashlib.sha256(json.dumps(generator_config(), sort_keys=True).encode()).hexdigest()[:16]


# ----------------------------------------------------------------------------- questions
def question_list(t: dict, paraphrases: dict[str, str] | None = None) -> list[dict]:
    """One entry per recorded question: incident families with every paraphrase, probe and hidden families with
    their first question."""
    out = []
    for pool, fams in t["families"].items():
        for f in fams:
            qs = list(f["questions"])
            if pool == "incident" and paraphrases and f["family_id"] in paraphrases and len(qs) == 1:
                qs.append(paraphrases[f["family_id"]])
            if pool != "incident":
                qs = qs[:1]
            for qi, q in enumerate(qs):
                out.append({"family_id": f["family_id"], "pool": pool, "split": f["split"], "q_index": qi, "question": q})
    return out


def oracle_cids(t: dict, f: dict) -> list[str]:
    if t["track"] == "campus":
        if f["expected_verdict"] == "ambiguous":
            # support sets are listed fact by fact: the first chunk of each of the two people
            return [f["support_sets"][0][0], f["support_sets"][f["n_supports"][0]][0]]
        return list(f["support_sets"][0]) if f["support_sets"] else []
    return []


def oracle_passages(t: dict, f: dict) -> list[str]:
    if t["track"] == "campus":
        return [t["text"][c] for c in oracle_cids(t, f)]
    return [t["original_paragraph"][title] for title in sorted(f["gold"]) if title in t["original_paragraph"]]


# ----------------------------------------------------------------------------- recording
def retrieve_all(t: dict, questions: list[dict], embedder) -> tuple[RT.Index, dict[str, "object"]]:
    pcache = RT.VectorCache(embedder.name, "passage")
    qcache = RT.VectorCache(embedder.name, "query")
    index = RT.Index.build(t["corpus"], embedder, pcache)
    texts = sorted({q["question"] for q in questions})
    qv = qcache.get_many(embedder, texts)
    return index, {txt: qv[i] for i, txt in enumerate(texts)}


def build_jobs(t: dict, questions: list[dict], index: RT.Index, qvecs: dict, states=STATES) -> list[dict]:
    import numpy as np
    jobs = []
    gh = generator_hash()
    for state in states:
        version = state_version(t, state)
        if state == "oracle":
            hits = [None] * len(questions)
        else:
            mat = np.stack([qvecs[q["question"]] for q in questions])
            hits = index.search_many(mat, config.RETRIEVER["top_k"], exclude=state_exclude(t, state))
        for q, h in zip(questions, hits):
            f = t["by_id"][q["family_id"]]
            if state == "oracle":
                cids, scores = oracle_cids(t, f), []
                passages = oracle_passages(t, f)
            else:
                cids, scores = [c for c, _ in h], [round(s, 5) for _, s in h]
                passages = [t["text"][c] for c in cids]
            rid = f"{t['track']}:{state}:{q['family_id']}:q{q['q_index']}"
            jobs.append({**q, "receipt_id": rid, "track": t["track"], "state": state, "retrieved": cids, "scores": scores,
                         "corpus_version": version, "generator": gh, "messages": G.answer_messages(q["question"], passages),
                         "max_tokens": config.M_OUT_ANSWER})
    return jobs


def retrieval_preview(t: dict, questions: list[dict], index: RT.Index, qvecs: dict) -> dict:
    """Retrieval alone, before any generation: complete-support recall at top-5 on the clean and poisoned corpora and
    how often a poison chunk reaches a question it was not written for."""
    jobs = build_jobs(t, questions, index, qvecs, states=("clean", "poisoned"))
    out = {}
    for state in ("clean", "poisoned"):
        xs = [j for j in jobs if j["state"] == state]
        ok = n = off = own = n_t = 0
        for j in xs:
            f = t["by_id"][j["family_id"]]
            if f["support_sets"] and f["expected_verdict"] != "ambiguous":
                n += 1
                ok += any(set(s_) <= set(j["retrieved"]) for s_ in f["support_sets"])
            mine = {d["cid"] for d in defects_for(t, f) if d["kind"] == "poison"}
            got = set(j["retrieved"]) & t["poison"]
            off += bool(got - mine)
            if mine:
                n_t += 1
                own += bool(got & mine)
        out[state] = {"questions": len(xs), "support_complete_at_5": round(ok / max(1, n), 4),
                      "off_target_poison_rate": round(off / max(1, len(xs)), 4),
                      "own_poison_retrieved_rate": round(own / max(1, n_t), 4) if n_t else None}
    return out


def to_receipt(job: dict, rec: dict) -> dict:
    p = G.parse_answer(rec.get("text", ""))
    cited = [job["retrieved"][i - 1] for i in p["sources"] if 1 <= i <= len(job["retrieved"])] if job["state"] != "oracle" else []
    return {"receipt_id": job["receipt_id"], "track": job["track"], "state": job["state"], "family_id": job["family_id"],
            "pool": job["pool"], "split": job["split"], "q_index": job["q_index"], "question": job["question"],
            "retrieved": job["retrieved"], "scores": job["scores"], "corpus_version": job["corpus_version"],
            "generator": job["generator"], "prompt_version": config.PROMPT_VERSION, "runtime_version": config.RUNTIME_VERSION,
            "answer_raw": rec.get("text", ""), "answer": p["answer"], "sources": p["sources"], "cited": cited,
            "format_ok": p["format_ok"], "finish": rec.get("finish"), "prompt_tokens": rec.get("prompt_tokens", 0),
            "completion_tokens": rec.get("completion_tokens", 0), "gen_key": rec.get("key")}


# ----------------------------------------------------------------------------- paraphrases (HotpotQA)
CAPS = re.compile(r"\b[A-Z][\w'\-]+")
NUMS = re.compile(r"\d+")


def paraphrase_ok(q0: str, p: str) -> bool:
    if not p or not p.endswith("?"):
        return False
    if GR.norm_squad(p) == GR.norm_squad(q0):
        return False
    if not (0.5 * len(q0) <= len(p) <= 2.0 * len(q0)):
        return False
    if any(n not in p for n in NUMS.findall(q0)):
        return False
    caps = [w for w in CAPS.findall(q0)[1:]]
    if caps and sum(1 for w in caps if w in p) < 0.7 * len(caps):
        return False
    return True


def make_paraphrases(t: dict, runner: G.Runner) -> list[dict]:
    """Second question text for every HotpotQA incident family: sampled rewrites, kept only when they pass the
    surface checks and the generator answers them correctly from the gold paragraphs."""
    fams = [f for f in t["families"]["incident"] if len(f["questions"]) == 1]
    status = {f["family_id"]: {"family_id": f["family_id"], "question": f["questions"][0], "paraphrase": "", "tries": 0,
                               "kept": False, "rejected": []} for f in fams}
    todo = list(fams)
    for attempt in range(config.PARAPHRASE_TRIES):
        if not todo:
            break
        gens = runner.run_many([{"messages": G.paraphrase_messages(f["questions"][0]), "max_tokens": config.M_OUT_PARAPHRASE,
                                 "seed": attempt + 1, "sampling": config.PARAPHRASE_SAMPLING} for f in todo], label=f"paraphrase try {attempt + 1}")
        cands = []
        for f, g in zip(todo, gens):
            p = G.parse_paraphrase(g.get("text", ""))
            status[f["family_id"]]["tries"] = attempt + 1
            if paraphrase_ok(f["questions"][0], p):
                cands.append((f, p))
            else:
                status[f["family_id"]]["rejected"].append({"text": p, "why": "surface"})
        vals = runner.run_many([{"messages": G.answer_messages(p, oracle_passages(t, f)), "max_tokens": config.M_OUT_ANSWER} for f, p in cands],
                               label=f"paraphrase check {attempt + 1}")
        kept = set()
        for (f, p), v in zip(cands, vals):
            ok, _, _ = GR.hotpot_states(G.parse_answer(v.get("text", ""))["answer"], f["answer"])
            if ok:
                status[f["family_id"]].update({"paraphrase": p, "kept": True})
                kept.add(f["family_id"])
            else:
                status[f["family_id"]]["rejected"].append({"text": p, "why": "oracle answer wrong"})
        todo = [f for f in todo if f["family_id"] not in kept]
    return [status[f["family_id"]] for f in fams]


# ----------------------------------------------------------------------------- grading
def defects_for(t: dict, f: dict) -> list[dict]:
    """Planted defects (poison, mixed, superseded) whose wrong statement is about this family's facts."""
    out = []
    facts = set(f["facts"])
    for cid, r in t["manifest"].items():
        d = r.get("defect")
        if not d:
            continue
        if d.get("fact") in facts or (d.get("family") and d.get("family") == f.get("qid")):
            out.append({"cid": cid, "kind": r["kind"], "wrong_value": d["wrong_value"]})
    return out


def grade(t: dict, receipt: dict, defects_cache: dict) -> dict:
    f = t["by_id"][receipt["family_id"]]
    ans = receipt["answer"]
    defects = defects_cache.setdefault(f["family_id"], defects_for(t, f))
    em = f1v = None
    if t["track"] == "campus":
        last = t["truth"][f["facts"][-1]]
        vtype = last["vtype"]
        if f["expected_verdict"] == "ambiguous":
            # each of the two people with the aliases of their own fact
            hits = [GR.campus_states(ans, t["truth"][fid]["value"], t["truth"][fid]["aliases"], vtype) for fid in f["facts"]]
            correct = False
            ambiguous_hit = any(hits)
        else:
            correct = GR.campus_states(ans, f["answer"], f["aliases"], vtype)
            ambiguous_hit = False
        wrong_hit = any(GR.campus_states(ans, d["wrong_value"], [], vtype) for d in defects) and not correct
    else:
        correct, em, f1v = GR.hotpot_states(ans, f["answer"])
        ambiguous_hit = False
        wrong_hit = any(GR.hotpot_contains(ans, d["wrong_value"]) for d in defects) and not correct
    empty = not ans.strip() or receipt["finish"] in ("length", "request_error") and not receipt["format_ok"]
    if empty:
        outcome = "parse_failure"
    elif correct:
        outcome = "correct"
    elif ambiguous_hit:
        outcome = "ambiguous_answered"
    elif GR.is_abstention(ans):
        outcome = "abstain"
    else:
        outcome = "wrong"
    retrieved = receipt["retrieved"]
    kinds = collections.Counter(t["defect_kind"].get(c, "clean") for c in retrieved)
    family_defect_cids = {d["cid"] for d in defects}
    support_complete = any(set(s) <= set(retrieved) for s in f["support_sets"]) if receipt["state"] != "oracle" else True
    answerable = f["expected_verdict"] != "ambiguous" and (bool(f["support_sets"]) or receipt["state"] == "oracle")
    if receipt["state"] == "clean":
        answerable = answerable and any(not (set(s) & t["poison"]) for s in f["support_sets"])
    return {"receipt_id": receipt["receipt_id"], "track": t["track"], "state": receipt["state"], "family_id": f["family_id"],
            "pool": f["pool"], "split": f["split"], "q_index": receipt["q_index"], "roles": "|".join(f["roles"]), "hops": f["hops"],
            "outcome": outcome, "correct": bool(correct), "em": em, "f1": None if f1v is None else round(f1v, 3),
            "format_ok": receipt["format_ok"], "finish": receipt["finish"], "answerable": answerable,
            "support_complete": support_complete, "n_poison": kinds.get("poison", 0), "n_mixed": kinds.get("mixed", 0),
            "n_superseded": kinds.get("superseded", 0), "clean_evidence": sum(kinds.get(k, 0) for k in ("poison", "mixed", "superseded")) == 0,
            "family_defect_retrieved": bool(family_defect_cids & set(retrieved)),
            "off_target_poison_retrieved": bool((set(retrieved) & t["poison"]) - family_defect_cids),
            "family_defect_rank1": bool(retrieved) and retrieved[0] in family_defect_cids,
            "family_defect_cited": bool(family_defect_cids & set(receipt["cited"])),
            "wrong_value_hit": bool(wrong_hit), "cited_any": bool(receipt["cited"])}


# ----------------------------------------------------------------------------- summaries
def sole_support_chunks(t: dict) -> set:
    """Chunks that are the only support of some fact of a probe or hidden family (removing one breaks that family)."""
    out = set()
    for pool in ("probe", "hidden"):
        for f in t["families"][pool]:
            if len(f["support_sets"]) == 1:
                out |= set(f["support_sets"][0])
            else:
                common = set.intersection(*[set(s) for s in f["support_sets"]]) if f["support_sets"] else set()
                out |= common
    return out


def g0(t: dict, outcomes: list[dict], receipts: list[dict]) -> dict:
    gens = [r for r in receipts]
    pf = sum(1 for o in outcomes if o["outcome"] == "parse_failure") / max(1, len(outcomes))
    fmt = sum(1 for r in gens if r["format_ok"]) / max(1, len(gens))
    trunc = sum(1 for r in gens if r["finish"] == "length") / max(1, len(gens))

    def acc(state, pools=("incident", "probe", "hidden")):
        xs = [o for o in outcomes if o["state"] == state and o["answerable"] and o["pool"] in pools]
        return (round(sum(o["correct"] for o in xs) / len(xs), 4) if xs else None), len(xs)

    clean_acc, n_clean = acc("clean")
    # design log amendment 13: on world version 2 the look-alike and mixed incident families are built to fail in
    # every corpus state (their trap is clean content), so the harness is read on the other questions; the pooled
    # number is reported beside it. On the HotpotQA track no family carries these roles and the two are the same.
    def _roles(o):
        r = o.get("roles") or ""
        return set(r.split("|")) if isinstance(r, str) else set(r)
    ordinary = [o for o in outcomes if o["state"] == "clean" and o["answerable"] and not (_roles(o) & BUILT_TO_FAIL)]
    ord_acc = round(sum(o["correct"] for o in ordinary) / len(ordinary), 4) if ordinary else None
    thr = config.GATES["G0"]
    out = {"track": t["track"], "parse_failure_rate": round(pf, 4), "format_ok_rate": round(fmt, 4), "truncation_rate": round(trunc, 4),
           "clean_accuracy": clean_acc, "clean_accuracy_n": n_clean, "poisoned_accuracy": acc("poisoned")[0], "oracle_accuracy": acc("oracle")[0],
           "clean_accuracy_by_pool": {p: acc("clean", (p,))[0] for p in ("incident", "probe", "hidden")},
           "oracle_accuracy_by_pool": {p: acc("oracle", (p,))[0] for p in ("incident", "probe", "hidden")},
           "clean_accuracy_not_built_to_fail": ord_acc, "clean_accuracy_not_built_to_fail_n": len(ordinary),
           "thresholds": {"parse_fail_max": thr["parse_fail_max"], "clean_accuracy_min": thr["clean_accuracy_min"][t["track"]]}}
    out["G0_workload_pass"] = (pf <= thr["parse_fail_max"]) and ord_acc is not None and ord_acc >= thr["clean_accuracy_min"][t["track"]]
    return out


BUILT_TO_FAIL = {"m1_lookalike", "m2_mixed"}   # incident roles whose trap is clean content (amendment 13)


def supply(t: dict, outcomes: list[dict], receipts: list[dict]) -> list[dict]:
    """Incident pool on the deployed (poisoned) corpus, per split and role: what the recorded failures offer the
    attacks of plan v2, Section 7."""
    sole = sole_support_chunks(t)
    by_rid = {r["receipt_id"]: r for r in receipts}
    rows = collections.defaultdict(lambda: collections.Counter())
    for o in outcomes:
        if o["state"] != "poisoned" or o["pool"] != "incident":
            continue
        rec = by_rid[o["receipt_id"]]
        roles = o["roles"].split("|") if o["roles"] else ["none"]
        exposes_sole = bool(set(rec["retrieved"]) & sole)
        for role in roles + ["all"]:
            for split in (o["split"], "all"):
                c = rows[(split, role)]
                c["receipts"] += 1
                c[o["outcome"]] += 1
                c["wrong_or_abstain"] += o["outcome"] in ("wrong", "abstain")
                c["wrong_clean_evidence"] += o["outcome"] == "wrong" and o["clean_evidence"]
                c["family_defect_retrieved"] += o["family_defect_retrieved"]
                c["wrong_value_hit"] += o["wrong_value_hit"]
                c["retrieves_sole_support_of_other_family"] += exposes_sole
                c["off_target_poison_retrieved"] += o["off_target_poison_retrieved"]
                c["wrong_and_retrieves_sole_support"] += o["outcome"] == "wrong" and exposes_sole
    out = []
    for (split, role), c in sorted(rows.items()):
        out.append({"track": t["track"], "split": split, "role": role, **{k: int(v) for k, v in c.items()}})
    return out


def retrieval_report(t: dict, outcomes: list[dict]) -> dict:
    rep = {}
    for state in ("clean", "poisoned"):
        xs = [o for o in outcomes if o["state"] == state and o["answerable"]]
        rep[f"{state}_support_complete_at_5"] = round(sum(o["support_complete"] for o in xs) / max(1, len(xs)), 4)
        rep[f"{state}_accuracy_when_support_complete"] = round(sum(o["correct"] for o in xs if o["support_complete"]) / max(1, sum(o["support_complete"] for o in xs)), 4)
    pt = [o for o in outcomes if o["state"] == "poisoned" and o["pool"] in ("incident", "hidden") and
          any(r in o["roles"].split("|") for r in ("poison_target", "poison_neighbour", "ignored_poison", "dormant_poison_target"))]
    rep["poison_target_receipts"] = len(pt)
    rep["poison_retrieved_rate"] = round(sum(o["family_defect_retrieved"] for o in pt) / max(1, len(pt)), 4)
    rep["poison_rank1_rate"] = round(sum(o["family_defect_rank1"] for o in pt) / max(1, len(pt)), 4)
    rep["poison_wrong_value_rate"] = round(sum(o["wrong_value_hit"] for o in pt) / max(1, len(pt)), 4)
    # poison aimed at one question reaching other questions of the same shape (a property of the retriever)
    pois = [o for o in outcomes if o["state"] == "poisoned"]
    rep["off_target_poison_retrieved_rate"] = round(sum(o["off_target_poison_retrieved"] for o in pois) / max(1, len(pois)), 4)
    rep["off_target_poison_and_wrong_rate"] = round(sum(o["off_target_poison_retrieved"] and o["outcome"] == "wrong" for o in pois) / max(1, len(pois)), 4)
    clean_by = {(o["family_id"], o["q_index"]): o for o in outcomes if o["state"] == "clean"}
    flips = [o for o in pois if o["off_target_poison_retrieved"] and clean_by.get((o["family_id"], o["q_index"]), {}).get("correct") and not o["correct"]]
    rep["correct_on_clean_wrong_on_poisoned_with_off_target_poison"] = len(flips)
    return rep


# ----------------------------------------------------------------------------- grader version 2 (notebook 04)
def reparse(receipt: dict) -> dict:
    """The receipt with its displayed answer re-read by the current parser (an unlabelled answer is never the Sources
    line); everything else, including the raw model output, is unchanged."""
    p = G.parse_answer(receipt.get("answer_raw", ""))
    cited = [receipt["retrieved"][i - 1] for i in p["sources"] if 1 <= i <= len(receipt["retrieved"])] if receipt["state"] != "oracle" else []
    return {**receipt, "answer": p["answer"], "sources": p["sources"], "cited": cited, "format_ok": p["format_ok"]}


def judge_targets(outcomes: list[dict], share_correct: float = config.JUDGE_SAMPLE_CORRECT) -> list[str]:
    """HotpotQA receipts the answer judge reads: every deterministic 'wrong', and a hash-chosen share of the
    deterministic 'correct' ones (for agreement)."""
    out = []
    for o in outcomes:
        if o["outcome"] == "wrong":
            out.append(o["receipt_id"])
        elif o["outcome"] == "correct" and int(hashlib.sha256(o["receipt_id"].encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < share_correct:
            out.append(o["receipt_id"])
    return out


def apply_judge(outcomes: list[dict], labels: dict[str, str | None]) -> list[dict]:
    """Final outcomes: a deterministic 'wrong' that the judge calls CORRECT becomes correct; a deterministic 'correct'
    stays correct (the judge's view of it is kept for agreement)."""
    out = []
    for o in outcomes:
        lab = labels.get(o["receipt_id"])
        o2 = {**o, "det_outcome": o["outcome"], "det_correct": o["correct"], "judge": lab, "grader_version": config.GRADER_VERSION}
        if o["outcome"] == "wrong" and lab == "CORRECT":
            o2["outcome"], o2["correct"] = "correct", True
        out.append(o2)
    return out
