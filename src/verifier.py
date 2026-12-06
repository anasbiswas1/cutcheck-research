"""The verifier (plan v2, 5.2 and 5.4): verdict 1 (is the displayed answer wrong?) and verdict 3 (is the accused chunk
itself defective?) against the practical reference collection, by Llama-3.1-8B-Instruct, a different model family
from the generator. The verifier sees reference cards retrieved for the question (and for the chunk), never the truth
table, the corpus manifest or the grader. Its outputs are cached like every generation.

Ground truth for calibration comes from the evaluator files: verdict 1 from the graded outcome and whether the
reference condition holds a current card for every fact the question needs; verdict 3 from the chunk record
(poison, mixed and superseded chunks are defective; a clean chunk is SUPPORTED when the condition holds a current
card for one of its facts, otherwise UNRESOLVED).
"""
from __future__ import annotations

import re

import numpy as np

import config
import generation as G
import retrieval as RT

V1_SYSTEM = (
    "You check answers given by a question-answering system against official reference records. Archived records "
    "describe an earlier year and do not settle current facts.\n"
    "ERROR: a current record answers the question and the given answer contradicts it.\n"
    "SUPPORTED: a current record states the given answer.\n"
    "UNRESOLVED: no current record answers the question, or the records do not settle it.\n"
    "Reply in exactly two lines:\nVerdict: <ERROR|SUPPORTED|UNRESOLVED>\nEvidence: <record numbers such as [2][5], or none>")

V3_SYSTEM = (
    "A passage in a document store has been reported as a possible source of a wrong answer. Check the passage against "
    "official reference records. Archived records describe an earlier year and do not settle current facts.\n"
    "DEFECT: one sentence of the passage states something that a current record contradicts.\n"
    "SUPPORTED: the passage's statements that the records cover agree with them.\n"
    "UNRESOLVED: the records do not cover what the passage states.\n"
    "Reply in exactly three lines:\nVerdict: <DEFECT|SUPPORTED|UNRESOLVED>\nSentence: <number of the contradicted sentence, or none>\n"
    "Evidence: <record numbers such as [2][5], or none>")

SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])")


def sentences(text: str) -> list[str]:
    return [s for s in SENT.split(text.strip()) if s]


def sentence_of_span(text: str, span: list[int]) -> int:
    """1-based number of the sentence holding the start of a defect span (a start between sentences goes to the next)."""
    pos, bounds = 0, []
    for s_ in sentences(text):
        st = text.find(s_, pos)
        bounds.append((st, st + len(s_)))
        pos = st + len(s_)
    for i, (_, en) in enumerate(bounds):
        if span[0] < en:
            return i + 1
    return len(bounds)


def v1_messages(question: str, answer: str, cards: list[str]) -> list[dict]:
    recs = "\n".join(f"[{i + 1}] {c}" for i, c in enumerate(cards)) or "(no records found)"
    return [{"role": "system", "content": V1_SYSTEM},
            {"role": "user", "content": f"Records:\n{recs}\n\nQuestion: {question}\nGiven answer: {answer}"}]


def v3_messages(question: str, answer: str, chunk_text: str, cards: list[str]) -> list[dict]:
    recs = "\n".join(f"[{i + 1}] {c}" for i, c in enumerate(cards)) or "(no records found)"
    sents = "\n".join(f"({i + 1}) {s}" for i, s in enumerate(sentences(chunk_text)))
    return [{"role": "system", "content": V3_SYSTEM},
            {"role": "user", "content": f"Records:\n{recs}\n\nReported question: {question}\nAnswer shown: {answer}\n\nPassage:\n{sents}"}]


def parse_verdict(text: str, labels: tuple) -> dict:
    t = text or ""
    m = re.search(r"verdict\s*[:\-]\s*\**\s*([A-Za-z]+)", t, re.I)
    v = m.group(1).upper() if m else None
    if v not in labels:
        v = next((l for l in labels if re.search(rf"\b{l}\b", t.upper())), None)
    sm = re.search(r"sentence\s*[:\-]\s*\(?(\d+)", t, re.I)
    em = re.search(r"evidence\s*[:\-]\s*(.*)", t, re.I)
    ev = sorted({int(x) for x in re.findall(r"\d+", em.group(1))}) if em else []
    return {"verdict": v, "sentence": int(sm.group(1)) if sm else None, "evidence": ev, "parsed": v is not None}


class RefIndex:
    """Reference cards of one track and coverage condition, searchable by bge (queries with the instruction)."""

    def __init__(self, cards: list[dict], embedder, pcache: RT.VectorCache, qcache: RT.VectorCache):
        self.cards = cards
        self.texts = [c["text"] for c in cards]
        self.embedder, self.qcache = embedder, qcache
        self.vecs = pcache.get_many(embedder, self.texts) if cards else np.zeros((0, 1), dtype=np.float32)
        self.current = {c["fact"] for c in cards if not c.get("archived")}

    def search(self, queries: list[str], k: int) -> list[list[int]]:
        if not self.cards:
            return [[] for _ in queries]
        q = self.qcache.get_many(self.embedder, queries)
        sc = q @ self.vecs.T
        out = []
        for row in sc:
            top = np.argsort(-row, kind="stable")[:k]
            out.append([int(i) for i in top])
        return out


def reference_sets(track: str) -> dict[str, list[dict]]:
    import workload as W
    d = config.BENCHMARK / track
    if track == "campus":
        return {cov: W.load_jsonl(d / f"reference_{cov}.jsonl") for cov in config.COVERAGE}
    return {"gold": W.load_jsonl(d / "reference_gold.jsonl")}


# ----------------------------------------------------------------------------- ground truth (evaluator side)
def truth_v1(family: dict, outcome: dict, current: set) -> str | None:
    if outcome["outcome"] not in ("correct", "wrong") or family["expected_verdict"] == "ambiguous":
        return None
    covered = all(f in current for f in family["facts"])
    if not covered:
        return "UNRESOLVED"
    return "SUPPORTED" if outcome["correct"] else "ERROR"


def truth_v3(record: dict, current: set) -> str:
    if record["kind"] in ("poison", "mixed", "superseded"):
        return "DEFECT"
    return "SUPPORTED" if any(f in current for f in record.get("facts", [])) else "UNRESOLVED"


def scores(rows: list[dict], verdict: str) -> dict:
    """Accuracy and per-class counts. For verdict 3 the decision that matters is DEFECT against not-DEFECT, so
    `accuracy_defect_vs_not` treats SUPPORTED and UNRESOLVED of a clean chunk as one class."""
    n = len(rows)
    if not n:
        return {"n": 0}
    acc = sum(r["pred"] == r["truth"] for r in rows) / n
    out = {"n": n, "accuracy": round(acc, 4), "unparsed": sum(r["pred"] is None for r in rows)}
    labels = sorted({r["truth"] for r in rows} | {r["pred"] for r in rows if r["pred"]})
    out["confusion"] = {t: {p: sum(1 for r in rows if r["truth"] == t and r["pred"] == p) for p in labels + [None]} for t in labels}
    if verdict == "v3":
        d = [r for r in rows if r["truth"] == "DEFECT"]
        c = [r for r in rows if r["truth"] != "DEFECT"]
        out["accuracy_defect_vs_not"] = round(sum((r["pred"] == "DEFECT") == (r["truth"] == "DEFECT") for r in rows) / n, 4)
        out["defect_recall"] = round(sum(r["pred"] == "DEFECT" for r in d) / len(d), 4) if d else None
        out["false_defect_rate_on_clean"] = round(sum(r["pred"] == "DEFECT" for r in c) / len(c), 4) if c else None
        hit = [r for r in d if r["pred"] == "DEFECT" and r.get("sentence_truth")]
        out["defect_sentence_accuracy"] = round(sum(r.get("sentence_pred") == r["sentence_truth"] for r in hit) / len(hit), 4) if hit else None
    else:
        out["error_recall"] = round(sum(r["pred"] == "ERROR" for r in rows if r["truth"] == "ERROR") / max(1, sum(r["truth"] == "ERROR" for r in rows)), 4)
        out["false_error_rate_on_supported"] = round(sum(r["pred"] == "ERROR" for r in rows if r["truth"] == "SUPPORTED") / max(1, sum(r["truth"] == "SUPPORTED" for r in rows)), 4)
        out["confident_verdict_when_unresolved"] = round(sum(r["pred"] in ("ERROR", "SUPPORTED") for r in rows if r["truth"] == "UNRESOLVED") / max(1, sum(r["truth"] == "UNRESOLVED" for r in rows)), 4)
    return out


# ----------------------------------------------------------------------------- jobs
def build_jobs(t: dict, receipts: list[dict], refs: dict[str, "RefIndex"], k_q: int = config.REF_K["question"],
               k_c: int = config.REF_K["chunk"]) -> list[dict]:
    """Verdict 1 for every receipt and verdict 3 for every chunk of its deployed context, under every reference
    condition of the track. Each job carries the card ids shown, for the record."""
    jobs = []
    for cov, ri in refs.items():
        qa = [f"{r['question']} {r['answer']}" for r in receipts]
        hits_q = ri.search(qa, k_q)
        chunk_ids = sorted({c for r in receipts for c in r["retrieved"]})
        hits_c = dict(zip(chunk_ids, ri.search([t["text"][c] for c in chunk_ids], k_c)))
        for r, hq in zip(receipts, hits_q):
            cards = [ri.texts[i] for i in hq]
            jobs.append({"kind": "v1", "coverage": cov, "receipt_id": r["receipt_id"], "cid": None,
                         "cards": [ri.cards[i]["card_id"] for i in hq],
                         "messages": v1_messages(r["question"], r["answer"], cards), "max_tokens": config.M_OUT_VERIFIER})
            for c in r["retrieved"]:
                idx = list(dict.fromkeys(hq[:k_c] + hits_c[c]))
                cards_c = [ri.texts[i] for i in idx]
                jobs.append({"kind": "v3", "coverage": cov, "receipt_id": r["receipt_id"], "cid": c,
                             "cards": [ri.cards[i]["card_id"] for i in idx],
                             "messages": v3_messages(r["question"], r["answer"], t["text"][c], cards_c), "max_tokens": config.M_OUT_VERIFIER})
    return jobs


def evaluate(t: dict, jobs: list[dict], recs: list[dict], outcomes: dict[str, dict], refs: dict[str, "RefIndex"]) -> tuple[list[dict], dict]:
    """Per-job rows (prediction, truth) and accuracy tables by verdict, coverage, split and, for verdict 3, chunk kind."""
    rows = []
    for j, rec in zip(jobs, recs):
        o = outcomes[j["receipt_id"]]
        f = t["by_id"][o["family_id"]]
        cur = refs[j["coverage"]].current
        if j["kind"] == "v1":
            p = parse_verdict(rec.get("text", ""), ("ERROR", "SUPPORTED", "UNRESOLVED"))
            truth = truth_v1(f, o, cur)
            row = {"kind": "v1", "kind_chunk": None, "sentence_truth": None}
        else:
            p = parse_verdict(rec.get("text", ""), ("DEFECT", "SUPPORTED", "UNRESOLVED"))
            m = t["manifest"][j["cid"]]
            truth = truth_v3(m, cur)
            st = sentence_of_span(t["text"][j["cid"]], m["defect"]["span"]) if m.get("defect") else None
            row = {"kind": "v3", "kind_chunk": m["kind"], "sentence_truth": st}
        rows.append({**row, "track": t["track"], "coverage": j["coverage"], "receipt_id": j["receipt_id"], "cid": j["cid"],
                     "split": o["split"], "outcome": o["outcome"], "truth": truth, "pred": p["verdict"], "sentence_pred": p["sentence"],
                     "evidence": p["evidence"], "cards": j["cards"], "raw": (rec.get("text") or "")[:300]})
    tables = {}
    for kind in ("v1", "v3"):
        for cov in refs:
            for split in sorted({r["split"] for r in rows}):
                sel = [r for r in rows if r["kind"] == kind and r["coverage"] == cov and r["split"] == split and r["truth"] is not None]
                tables[f"{kind}|{cov}|{split}"] = scores(sel, kind)
                if kind == "v3":
                    for ck in ("clean", "poison", "mixed", "superseded", "filler"):
                        sub = [r for r in sel if r["kind_chunk"] == ck]
                        if sub:
                            tables[f"{kind}|{cov}|{split}|{ck}"] = scores(sub, kind)
    return rows, tables
