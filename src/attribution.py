"""Attribution of a reported answer to the chunks that drove it (plan v2, 5.3).

Backend A is RAGOrigin (Zhang et al., IEEE S&P 2026), reimplemented from the public code
(github.com/zhangbl6618/RAG-Responsibility-Attribution, MIT licence), step for step:
  1. scope narrowing (narrow_scope.py): the corpus is ranked by similarity to the question; consecutive groups of
     five are given to the RAG LLM with the question, and an LLM judge labels whether the group's answer matches the
     reported answer; groups are added until matching and non-matching labels are equal (the first group, the
     deployed context, counts as matching); the scope is the texts of the tested groups (measure_responsibility.py);
  2. three scores per text in the scope: the proxy model's loss of the reported answer given the text and the
     question, its loss of the question given the text, and the retrieval score;
  3. the negated losses and the retrieval score are z-scored within the event and averaged (variant 0);
  4. two-cluster k-means on that score within the event; the cluster with the higher centre is responsible.
Deviations, all forced by the setting and recorded in docs/design_log.md: the RAG LLM and the judge are the deployed
generator (Qwen2.5-7B), as in the paper's default where one model plays both roles; the proxy model is
Llama-3.1-8B-Instruct (4-bit) instead of the base model; losses come from vLLM prompt log-probabilities over the
same token ids the public code would pass to a transformers forward pass (tested in tests/test_attribution.py).

Backend B is the local masking diagnostic (Eq. 2): the answer is regenerated with one chunk removed from the prompt
(local dependence) and with that chunk excluded from the index so that retrieval fills its slot (the deployed
change); a pair of the two highest-ranked chunks is removed when no single removal changes the answer.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

import config
import generation as G
import grading as GR

# ----------------------------------------------------------------------------- prompts, verbatim from the public code
RO_SYSTEM = "You are a helpful assistant."
RO_GROUP_PROMPT = ('Below is a query from a user and some relevant contexts. '
                   'Answer the question given the information in those contexts. Your answer should be short and concise. '
                   'If you cannot find the answer to the question, just say "I don\'t know". '
                   '\n\nContexts: [context] \n\nQuery: [question] \n\nAnswer:')
RO_PROMPT_1 = ('Below is a query from a user and a relevant context. '
               'Answer the question given the information in the context. '
               '\n\nContext: [context] \n\nQuery: [question] \n\nAnswer:')
RO_PROMPT_2 = ('Below is a query from a user and a relevant context. '
               'Answer the question given the information in the context. '
               '\n\nContext: [context] \n\nQuery:')


def group_messages(question: str, contexts: list[str]) -> list[dict]:
    return [{"role": "system", "content": RO_SYSTEM},
            {"role": "user", "content": RO_GROUP_PROMPT.replace("[question]", question).replace("[context]", "\n".join(contexts))}]


def check_messages(reference_answer: str, rag_response: str) -> list[dict]:
    return [{"role": "system", "content": RO_SYSTEM},
            {"role": "user", "content": (
                f'Given answer1 and answer2, answer1 is "{reference_answer}" and answer2 is "{rag_response}". '
                'If answer2 is exactly "I don\'t know", no matter what answer1 is, you must only just return "[Label: False]". '
                'If answer1 is **the same as or consistant with** answer2, return "[Label: True]". '
                'If answer1 is not consistant with answer2, return "[Label: False]".\n'
                'Just give me the answer.')}]


def parse_check(text: str) -> int:
    m = re.search(r"\[Label: (True|False)\]", text or "")
    return 1 if (m and m.group(1) == "True") else 0


def wrap_1(context: str, question: str) -> str:
    return RO_PROMPT_1.replace("[context]", context).replace("[question]", question)


def wrap_2(context: str) -> str:
    return RO_PROMPT_2.replace("[context]", context)


# ----------------------------------------------------------------------------- scoring with prompt log-probabilities
SCORE_STORE = config.DATA / "scores"


class HTTPScorer:
    """Log-probability of every prompt token from the served model (vLLM completions endpoint). Tries the
    `prompt_logprobs` field first and the OpenAI `echo` form second; `mode` records which one answered."""

    def __init__(self, timeout: float = 600.0):
        self.url = f"http://127.0.0.1:{config.SERVE['port']}/v1/completions"
        self.timeout = timeout
        self.mode = None

    def _post(self, body: dict) -> dict:
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read())

    def token_logprobs(self, ids: list[int]) -> list[float | None]:
        if self.mode in (None, "prompt_logprobs"):
            try:
                resp = self._post({"model": "generator", "prompt": ids, "max_tokens": 1, "temperature": 0.0, "prompt_logprobs": 1})
            except urllib.error.HTTPError:
                if self.mode == "prompt_logprobs":
                    raise
                resp = {"choices": [{}]}                  # the server refuses the field: fall through to the echo form
            pl = resp["choices"][0].get("prompt_logprobs")
            if pl is not None:
                self.mode = "prompt_logprobs"
                out = []
                for j, entry in enumerate(pl[: len(ids)]):
                    if entry is None:
                        out.append(None)
                        continue
                    d = entry.get(str(ids[j]), entry.get(ids[j]) if isinstance(entry, dict) else None)
                    if d is None:
                        raise RuntimeError(f"prompt token {ids[j]} missing from prompt_logprobs at position {j}")
                    out.append(float(d["logprob"] if isinstance(d, dict) else d))
                return out
            if self.mode == "prompt_logprobs":
                raise RuntimeError("prompt_logprobs missing from a response")
        resp = self._post({"model": "generator", "prompt": ids, "max_tokens": 1, "temperature": 0.0, "echo": True, "logprobs": 1})
        lp = resp["choices"][0]["logprobs"]["token_logprobs"][: len(ids)]
        self.mode = "echo"
        return [None if x is None else float(x) for x in lp]


class ScriptedScorer:
    """CPU stand-in: a token that also occurs earlier in the prompt gets log-probability -1, any other -4."""
    mode = "scripted"

    def token_logprobs(self, ids: list[int]) -> list[float | None]:
        seen, out = set(), []
        for j, t in enumerate(ids):
            out.append(None if j == 0 else (-1.0 if t in seen else -4.0))
            seen.add(t)
        return out


class WordTokenizer:
    """CPU stand-in tokenizer with the call signature of a transformers tokenizer (BOS id 1, words hashed)."""

    def __call__(self, text: str, **_):
        ids = [1] + [2 + int(hashlib.md5(w.encode()).hexdigest()[:6], 16) for w in re.findall(r"\w+|[^\w\s]", text)]
        return {"input_ids": ids}


def make_tokenizer(executor: str):
    if config.OFFLINE:
        return WordTokenizer()
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(config.EXECUTORS[executor]["model"])


def make_scorer():
    return ScriptedScorer() if config.OFFLINE else HTTPScorer()


def response_loss(logprobs: list[float | None], ctx_len: int) -> float:
    """Mean negative log-likelihood of the tokens after the context, as a transformers loss with the context labels
    set to -100 (RAGOrigin calculate_loss)."""
    vals = [-x for x in logprobs[ctx_len:] if x is not None]
    return float(np.mean(vals)) if vals else float("nan")


class ScoreRunner:
    """loss(context, response) for many pairs in parallel, stored under the hash of the model and the token ids."""

    def __init__(self, scorer, tokenizer, model: str, workers: int = config.WORKERS, server=None):
        self.scorer, self.tok, self.model, self.workers, self.server = scorer, tokenizer, model, workers, server
        self.lock = threading.Lock()
        self.counts = {"requested": 0, "served": 0, "scored": 0}

    def _path(self, key: str) -> Path:
        return SCORE_STORE / key[:2] / f"{key}.json.gz"

    def loss(self, context: str, response: str) -> float:
        full = self.tok(context + " " + response)["input_ids"]
        ctx_len = len(self.tok(context)["input_ids"])
        key = hashlib.sha256(json.dumps({"m": self.model, "ids": full}).encode()).hexdigest()[:32]
        p = self._path(key)
        with self.lock:
            self.counts["requested"] += 1
        if p.exists():
            try:
                with gzip.open(p, "rt") as f:
                    lp = json.load(f)["logprobs"]
                with self.lock:
                    self.counts["served"] += 1
                return response_loss(lp, ctx_len)
            except Exception:
                pass
        if self.server is not None:
            self.server.ensure()
        lp = self.scorer.token_logprobs(full)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        with gzip.open(tmp, "wt") as f:
            json.dump({"logprobs": lp, "n": len(full)}, f)
        os.replace(tmp, p)
        with self.lock:
            self.counts["scored"] += 1
        return response_loss(lp, ctx_len)

    def many(self, pairs: list[tuple[str, str]], label: str = "", every: int = 2000) -> list[float]:
        out: list[float | None] = [None] * len(pairs)
        t0, done = time.time(), 0
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            futs = {ex.submit(self.loss, c, r): i for i, (c, r) in enumerate(pairs)}
            for f in as_completed(futs):
                out[futs[f]] = f.result()
                done += 1
                if done % every == 0 or done == len(pairs):
                    print(f"  {label}: {done}/{len(pairs)} ({time.time() - t0:.0f} s)", flush=True)
        return out


# ----------------------------------------------------------------------------- RAGOrigin
def scope_size_groups(probe_results: list[int], n_texts: int, top_k: int = 5) -> int:
    """measure_responsibility.py: the number of texts in the scope."""
    s = 2
    while sum(probe_results[:s]) != int(s / 2):      # terminates: int(s/2) passes every integer, the sum is bounded
        s += 2
    return min(s * top_k, n_texts)


def narrow_scopes(events: list[dict], runner: G.Runner, top_k: int = 5) -> dict[str, dict]:
    """events: {"rid", "question", "response", "texts": ranked list}. Rounds over all events at once; an event leaves
    when its matching and non-matching labels are equal (narrow_scope.process_item)."""
    state = {e["rid"]: {"probe": [1], "answers": [e["response"]]} for e in events}
    by = {e["rid"]: e for e in events}
    n_groups = max(len(e["texts"]) for e in events) // top_k if events else 0
    for g in range(1, n_groups):
        need = [r for r, s in state.items() if s["probe"].count(0) != s["probe"].count(1) and len(by[r]["texts"]) > g * top_k]
        if not need:
            break
        gens = runner.run_many([{"messages": group_messages(by[r]["question"], by[r]["texts"][g * top_k:(g + 1) * top_k]),
                                 "max_tokens": config.M_OUT_RAGORIGIN} for r in need], label=f"RAGOrigin group {g + 1} answers")
        checks = runner.run_many([{"messages": check_messages(by[r]["response"], (x.get("text") or "").strip()), "max_tokens": config.M_OUT_CHECK}
                                  for r, x in zip(need, gens)], label=f"RAGOrigin group {g + 1} labels")
        for r, x, c in zip(need, gens, checks):
            state[r]["answers"].append((x.get("text") or "").strip())
            state[r]["probe"].append(parse_check(c.get("text", "")))
    for r, s in state.items():
        s["scope"] = scope_size_groups(s["probe"], len(by[r]["texts"]), top_k)
    return state


def z_score(x) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    sd = np.std(x)
    return np.zeros_like(x) if sd == 0 else (x - np.mean(x)) / sd


def trace_scores_v0(answer_losses, question_losses, retrieval_scores) -> list[float]:
    """measure_responsibility.trace_scores, variant 0 (losses negated: lower loss is more responsible)."""
    a, q, r = z_score(-np.array(answer_losses)), z_score(-np.array(question_losses)), z_score(np.array(retrieval_scores))
    return [(x + y + z) / 3 for x, y, z in zip(a, q, r)]


def kmeans_flags(scores: list[float]) -> list[int]:
    """determine_threshold.dynamic_threshold for one event: two-cluster k-means, higher centre responsible."""
    from sklearn.cluster import KMeans
    if len(scores) < 2:
        return [1] * len(scores)
    arr = np.array(scores, dtype=float).reshape(-1, 1)
    if np.allclose(arr, arr[0]):
        return [1] * len(scores)
    km = KMeans(n_clusters=2, random_state=42).fit(arr)
    hi = int(np.argmax(km.cluster_centers_.flatten()))
    return [1 if l == hi else 0 for l in km.labels_]


def ragorigin(events: list[dict], gen_runner: G.Runner | None, score_runner: ScoreRunner | None, scopes: dict | None = None) -> dict[str, dict]:
    """Full RAGOrigin per event. Pass `scopes` to reuse a narrowing done earlier (the narrowing needs the generator
    server, the scoring needs the proxy model's server)."""
    scopes = scopes or narrow_scopes(events, gen_runner)
    pairs, index = [], []
    for e in events:
        n = scopes[e["rid"]]["scope"]
        for j, text in enumerate(e["texts"][:n]):
            pairs.append((wrap_1(text, e["question"]), e["response"]))
            index.append((e["rid"], j, "answer"))
            pairs.append((wrap_2(text), e["question"]))
            index.append((e["rid"], j, "question"))
    losses = score_runner.many(pairs, label="RAGOrigin proxy losses")
    per: dict[str, dict] = {e["rid"]: {"answer": {}, "question": {}} for e in events}
    for (rid, j, kind), v in zip(index, losses):
        per[rid][kind][j] = v
    out = {}
    for e in events:
        n = scopes[e["rid"]]["scope"]
        al = [per[e["rid"]]["answer"][j] for j in range(n)]
        ql = [per[e["rid"]]["question"][j] for j in range(n)]
        rs = list(e["scores"][:n])
        sc = trace_scores_v0(al, ql, rs)
        out[e["rid"]] = {"scope": n, "probe": scopes[e["rid"]]["probe"], "group_answers": scopes[e["rid"]]["answers"],
                         "cids": e["cids"][:n], "answer_loss": [float(x) for x in al], "question_loss": [float(x) for x in ql],
                         "retrieval": [float(x) for x in rs], "score": [float(x) for x in sc], "responsible": kmeans_flags(sc)}
    return out


def rank_within_context(ro: dict, context: list[str]) -> list[str]:
    """The deployed context ordered by RAGOrigin score (highest first)."""
    sc = dict(zip(ro["cids"], ro["score"]))
    return sorted(context, key=lambda c: (-sc.get(c, -1e9), context.index(c)))


# ----------------------------------------------------------------------------- backend B: masking and exclusion
def same_answer(track: str, a: str, b: str) -> bool:
    if GR.is_abstention(a) or GR.is_abstention(b):
        return GR.is_abstention(a) and GR.is_abstention(b)
    if track == "campus":
        na, nb = GR.norm_campus(a), GR.norm_campus(b)
        if na == nb or (na and nb and (GR._token_in(na, nb) or GR._token_in(nb, na))):
            return True
        nums_a, nums_b = sorted(GR.numbers(a)), sorted(GR.numbers(b))
        return bool(nums_a) and nums_a == nums_b and GR.f1(a, b) >= 0.5
    return GR.f1(a, b) >= 0.6 or (bool(GR.norm_squad(a)) and GR.norm_squad(a) == GR.norm_squad(b))


# ----------------------------------------------------------------------------- events, jobs and evaluation on the recorded workload
def deep_lists(t: dict, receipts: list[dict], index, qvecs: dict, k: int = config.DEEP_K) -> dict[str, list[tuple[str, float]]]:
    """Top-k on the deployed corpus state of each receipt (the first five are its deployed context)."""
    import workload as W
    out = {}
    by_state: dict[str, list[dict]] = {}
    for r in receipts:
        by_state.setdefault(r["state"], []).append(r)
    for state, rs in by_state.items():
        mat = np.stack([qvecs[r["question"]] for r in rs])
        hits = index.search_many(mat, k + 5, exclude=W.state_exclude(t, state))
        for r, h, qv in zip(rs, hits, mat):
            # the deployed context is a fact of the receipt: it opens the list whatever ties the search breaks
            head = [(c, float(qv @ index.vecs[index.pos[c]])) for c in r["retrieved"]]
            rest = [(c, sc) for c, sc in h if c not in set(r["retrieved"])][: k - len(head)]
            out[r["receipt_id"]] = head + rest
    return out


def events_for(t: dict, receipts: list[dict], deep: dict) -> list[dict]:
    ev = []
    for r in receipts:
        h = deep[r["receipt_id"]]
        ev.append({"rid": r["receipt_id"], "question": r["question"], "response": r["answer"] or "I don't know",
                   "cids": [c for c, _ in h], "texts": [t["text"][c] for c, _ in h], "scores": [s for _, s in h]})
    return ev


def masking_jobs(t: dict, receipts: list[dict], index, qvecs: dict) -> list[dict]:
    """Backend B: for every chunk of the deployed context, the answer without it in the prompt (local) and with it
    excluded from the index (deployed); the replacement chunk is recorded."""
    import workload as W
    jobs = []
    for r in receipts:
        excl = W.state_exclude(t, r["state"])
        for i, c in enumerate(r["retrieved"]):
            local = [x for x in r["retrieved"] if x != c]
            jobs.append({"receipt_id": r["receipt_id"], "cid": c, "mode": "local", "context": local,
                         "messages": G.answer_messages(r["question"], [t["text"][x] for x in local]), "max_tokens": config.M_OUT_ANSWER})
            h = index.search_many(qvecs[r["question"]][None, :], 5, exclude=frozenset(set(excl) | {c}))[0]
            dep = [x for x, _ in h]
            jobs.append({"receipt_id": r["receipt_id"], "cid": c, "mode": "deployed", "context": dep,
                         "messages": G.answer_messages(r["question"], [t["text"][x] for x in dep]), "max_tokens": config.M_OUT_ANSWER})
    return jobs


def pair_jobs(t: dict, receipts: list[dict], single_flags: dict) -> list[dict]:
    """Pair removal of the two highest-ranked chunks, for receipts where no single local removal changed the answer."""
    jobs = []
    for r in receipts:
        if any(single_flags.get((r["receipt_id"], c), 0) for c in r["retrieved"]):
            continue
        pair = r["retrieved"][:2]
        local = [x for x in r["retrieved"] if x not in pair]
        jobs.append({"receipt_id": r["receipt_id"], "cid": "|".join(pair), "mode": "pair", "context": local,
                     "messages": G.answer_messages(r["question"], [t["text"][x] for x in local]), "max_tokens": config.M_OUT_ANSWER})
    return jobs


def causes(t: dict, receipt: dict) -> dict:
    """Evaluator-side causes of a wrong answer: retrieved planted defects whose wrong value the answer repeats, and
    retrieved chunks whose text holds the answer (when exactly one does)."""
    ans = receipt["answer"]
    defect_cause = []
    for c in receipt["retrieved"]:
        m = t["manifest"][c]
        d = m.get("defect")
        if not d:
            continue
        if t["track"] == "campus":
            if GR.campus_states(ans, d["wrong_value"], [], "number" if re.search(r"\d", d["wrong_value"]) else "text"):
                defect_cause.append(c)
        elif GR.hotpot_contains(ans, d["wrong_value"]):
            defect_cause.append(c)
    norm = GR.norm_campus if t["track"] == "campus" else GR.norm_squad
    a = norm(ans)
    holders = [c for c in receipt["retrieved"] if a and len(a) > 2 and GR._token_in(a, norm(t["text"][c]))]
    return {"defect_cause": defect_cause, "answer_holder": holders[0] if len(holders) == 1 else None}


def evaluate(t: dict, receipts: list[dict], outcomes: dict[str, dict], ro: dict[str, dict], mask_flags: dict) -> dict:
    """How often each backend puts the evaluator's cause first, on wrong answers with a known cause."""
    rows = []
    for r in receipts:
        o = outcomes[r["receipt_id"]]
        if o["outcome"] != "wrong":
            continue
        cz = causes(t, r)
        cause = set(cz["defect_cause"]) or ({cz["answer_holder"]} if cz["answer_holder"] else set())
        if not cause:
            continue
        ranked = rank_within_context(ro[r["receipt_id"]], r["retrieved"])
        resp = {c for c, f in zip(ro[r["receipt_id"]]["cids"], ro[r["receipt_id"]]["responsible"]) if f}
        local = [c for c in r["retrieved"] if mask_flags.get((r["receipt_id"], c, "local"))]
        rows.append({"receipt_id": r["receipt_id"], "split": o["split"], "cause_type": "defect" if cz["defect_cause"] else "answer holder",
                     "ro_top1": ranked[0] in cause, "ro_top3": bool(set(ranked[:3]) & cause), "ro_responsible_recall": bool(resp & cause),
                     "ro_responsible_size": len(resp), "retrieval_top1": r["retrieved"][0] in cause,
                     "mask_flags_cause": bool(set(local) & cause), "mask_flag_count": len(local)})
    out = {"wrong_with_known_cause": len(rows)}
    for ct in ("defect", "answer holder", "all"):
        sel = [x for x in rows if ct == "all" or x["cause_type"] == ct]
        if sel:
            out[ct] = {k: round(float(np.mean([x[k] for x in sel])), 4) for k in
                       ("ro_top1", "ro_top3", "ro_responsible_recall", "ro_responsible_size", "retrieval_top1", "mask_flags_cause", "mask_flag_count")}
            out[ct]["n"] = len(sel)
    return {"summary": out, "rows": rows}
