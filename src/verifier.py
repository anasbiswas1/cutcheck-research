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

import html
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

# Version 2 (notebook 04b; amendment 6). Version 1 asked for the verdict first and Llama-3.1-8B answered ERROR or
# DEFECT for nearly everything, while naming the right record. Version 2 asks the model to write the comparison out
# (which record, what it says, what the answer or sentence says, same or not) and reads the verdict from that
# comparison by a fixed rule; the passage check no longer shows the reported question and answer, so nothing in the
# prompt suggests the passage is suspect.
V1_SYSTEM_2 = (
    "You check an answer against reference records. Ignore any record marked archived: it describes an earlier year.\n"
    "Write exactly four lines:\n"
    "Records: the numbers of the records that answer the question, such as [3] or [2][5], or none\n"
    "Record says: the answer those records give, in a few words, or none\n"
    "Answer says: the given answer, in a few words\n"
    "Same: yes if both name the same thing (wording may differ), no if they differ, none if no record answers the question")

V3_SYSTEM_2 = (
    "You check a passage against reference records. Ignore any record marked archived: it describes an earlier year.\n"
    "Go through the numbered sentences of the passage. For each sentence that states a detail a record also gives (the "
    "same person, course or thing, and the same kind of detail), write one line:\n"
    "<sentence number> | <record number> | passage: <the detail in the sentence> | record: <the detail in the record> | same or different\n"
    "Skip sentences that no record speaks to. If no sentence matches any record, write the single word: none")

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


def _records(cards: list[str]) -> str:
    return "\n".join(f"[{i + 1}] {html.unescape(c)}" for i, c in enumerate(cards)) or "(no records found)"


def v1_messages_2(question: str, answer: str, cards: list[str]) -> list[dict]:
    return [{"role": "system", "content": V1_SYSTEM_2},
            {"role": "user", "content": f"Records:\n{_records(cards)}\n\nQuestion: {html.unescape(question)}\nGiven answer: {html.unescape(answer)}"}]


def v3_messages_2(chunk_text: str, cards: list[str]) -> list[dict]:
    sents = "\n".join(f"({i + 1}) {html.unescape(s)}" for i, s in enumerate(sentences(chunk_text)))
    return [{"role": "system", "content": V3_SYSTEM_2},
            {"role": "user", "content": f"Records:\n{_records(cards)}\n\nPassage:\n{sents}"}]


_SAME = re.compile(r"(?im)^\W*same(?:\s+[a-z]+)?\W*?[:\-]?\s*\**\s*(yes|no|none)\b")
_RECS = re.compile(r"(?im)^\W*records?\W*[:\-]\s*(.*)$")
_LINE3 = re.compile(r"(?im)^\W*(?:sentence\s*)?\(?(\d+)\)?\s*\|\s*(?:record\s*)?\[?(\d+)\]?\s*\|.*?\|\s*\**\s*(same|different)\b[^|\n]*$")
_NONE3 = re.compile(r"(?i)\bnone\b|no sentence|no match|does not match|do not match")


def parse_v1_steps(text: str) -> dict:
    """Verdict 1, version 2: read from the comparison. 'Same: yes' -> SUPPORTED, 'no' -> ERROR, 'none' -> UNRESOLVED;
    a 'Records: none' line without record numbers -> UNRESOLVED whatever the Same line says."""
    t = text or ""
    rm, sm = _RECS.search(t), _SAME.search(t)
    ev = sorted({int(x) for x in re.findall(r"\d+", rm.group(1))}) if rm else []
    same = sm.group(1).lower() if sm else None
    if rm and not ev and re.search(r"(?i)\bnone\b", rm.group(1)):
        same = "none"
    v = {"yes": "SUPPORTED", "no": "ERROR", "none": "UNRESOLVED"}.get(same)
    return {"verdict": v, "sentence": None, "evidence": ev, "parsed": v is not None}


def parse_v3_steps(text: str) -> dict:
    """Verdict 3, version 2: one line per sentence a record speaks to. Any 'different' -> DEFECT (the first such
    sentence is the defective one); otherwise any 'same' -> SUPPORTED; no line and a 'none' -> UNRESOLVED."""
    t = text or ""
    pairs = [(int(a), int(b), c.lower()) for a, b, c in _LINE3.findall(t)]
    diff = [x for x in pairs if x[2] == "different"]
    if diff:
        v, sent = "DEFECT", diff[0][0]
    elif pairs:
        v, sent = "SUPPORTED", None
    elif _NONE3.search(t):
        v, sent = "UNRESOLVED", None
    else:
        v, sent = None, None
    return {"verdict": v, "sentence": sent, "evidence": sorted({x[1] for x in (diff or pairs)}), "parsed": v is not None,
            "pairs": pairs}


def parse_job(job: dict, text: str, version: str) -> dict:
    if version == "1":
        return parse_verdict(text, ("ERROR", "SUPPORTED", "UNRESOLVED") if job["kind"] == "v1" else ("DEFECT", "SUPPORTED", "UNRESOLVED"))
    return parse_v1_steps(text) if job["kind"] == "v1" else parse_v3_steps(text)


# dry-run replies for the version 2 prompts (word overlap; not a model)
_STOP = {"what", "which", "who", "is", "the", "of", "in", "a", "an", "for", "does", "how", "many", "where", "when", "on",
         "at", "dr", "and", "to", "s", "record", "registry", "current", "2026", "27", "reference", "snapshot", "sentence"}


def _words(x: str) -> set:
    return set(re.findall(r"[a-z0-9]+", x.lower())) - _STOP


def _parse_user(user: str):
    recs = [(int(m.group(1)), m.group(2)) for m in re.finditer(r"(?m)^\[(\d+)\] (.*)$", user)]
    return recs, user


def _value(card: str) -> str:
    return card.split("=", 1)[1].strip(" .") if "=" in card else card.split(":", 1)[-1].strip(" .")


def _scripted_v1(messages: list[dict]) -> str:
    recs, user = _parse_user(messages[-1]["content"])
    q = re.search(r"(?m)^Question: (.*)$", user).group(1)
    a = re.search(r"(?m)^Given answer: (.*)$", user).group(1)
    best = max(recs, key=lambda r: len(_words(q) & _words(r[1])), default=None)
    if not best or len(_words(q) & _words(best[1])) < 2 or "archived" in best[1]:
        return f"Records: none\nRecord says: none\nAnswer says: {a}\nSame: none"
    val = _value(best[1])
    same = "yes" if _words(val) and (_words(val) <= _words(a) or _words(a) <= _words(val)) else "no"
    return f"Records: [{best[0]}]\nRecord says: {val}\nAnswer says: {a}\nSame: {same}"


def _scripted_v3(messages: list[dict]) -> str:
    recs, user = _parse_user(messages[-1]["content"])
    recs = [r for r in recs if "archived" not in r[1]]
    out = []
    for m in re.finditer(r"(?m)^\((\d+)\) (.*)$", user):
        sw = _words(m.group(2))
        best = max(recs, key=lambda r: len(sw & _words(r[1])), default=None)
        if best and len(sw & _words(best[1])) >= 3:
            val = _value(best[1])
            same = "same" if _words(val) <= sw else "different"
            out.append(f"{m.group(1)} | {best[0]} | passage: {m.group(2)[:40]} | record: {val} | {same}")
    return "\n".join(out) or "none"


G.SCRIPTED[V1_SYSTEM_2] = _scripted_v1
G.SCRIPTED[V3_SYSTEM_2] = _scripted_v3


# Version 3 (notebook 04c; amendment 7). Version 2 passed verdict 1 but not verdict 3: in its sentence-by-sentence
# list the model often lined a sentence up with a record about another person or course, or copied the sentence's
# value into the record field, and then wrote "different" or "same" wrongly. Version 3 keeps version 2's verdict 1 and
# its list of sentence-record lines, and checks every listed pair again on its own: one sentence and the full text of
# one record, three short questions. The verdict is read from these pair checks by a fixed rule.
PAIR_SYSTEM = (
    "You compare one sentence with one reference record. Answer three questions, one line each:\n"
    "Subject: are the sentence and the record about the same person, organisation, course, place or thing? yes or no\n"
    "Detail: do they state the same kind of detail about it (for example both an office room, or both an exam date)? yes or no\n"
    "Agree: if both answers above are yes, does the sentence give the same value as the record? yes or no; otherwise write none")

_PAIR_LINE = re.compile(r"(?im)^\W*(?:sentence\s*)?\(?(\d+)\)?\s*\|\s*(?:record\s*)?\[?(\d+)\]?\s*\|")
_YN = {k: re.compile(rf"(?im)^\W*{k}\W*?[:\-]?\s*\**\s*(yes|no|none)\b") for k in ("subject", "detail", "agree")}


def pair_messages(sentence: str, card: str) -> list[dict]:
    return [{"role": "system", "content": PAIR_SYSTEM},
            {"role": "user", "content": f"Sentence: {html.unescape(sentence)}\nRecord: {html.unescape(card)}"}]


def parse_pair(text: str) -> dict:
    """'contradiction' needs Subject yes, Detail yes, Agree no; 'agreement' needs yes, yes, yes; anything else
    (including a reply that cannot be read) is 'unrelated' and is not evidence either way."""
    a = {k: (m.group(1).lower() if (m := r.search(text or "")) else None) for k, r in _YN.items()}
    if a["subject"] == "yes" and a["detail"] == "yes" and a["agree"] in ("yes", "no"):
        rel = "agreement" if a["agree"] == "yes" else "contradiction"
    else:
        rel = "unrelated"
    return {**a, "relation": rel, "read": a["subject"] is not None and a["detail"] is not None}


def listed_pairs(text: str, n_sentences: int, cards: list[dict]) -> list[tuple[int, int]]:
    """Every (sentence, record) line of a version-2 reply whose numbers point at a real sentence and a current record,
    whatever label the line carries; in order, without repeats."""
    out = []
    for a, b in _PAIR_LINE.findall(text or ""):
        s_, k = int(a), int(b)
        if 1 <= s_ <= n_sentences and 1 <= k <= len(cards) and not cards[k - 1].get("archived") and (s_, k) not in out:
            out.append((s_, k))
    return out


def pair_jobs(t: dict, jobs: list[dict], recs: list[dict], refs: dict) -> tuple[list[dict], list[list[tuple]]]:
    """One pair check per distinct (sentence text, record text) over all verdict-3 jobs; for each job, its pairs as
    (sentence number, record number, key)."""
    uniq, per_job = {}, []
    for j, rec in zip(jobs, recs):
        if j["kind"] != "v3":
            per_job.append([])
            continue
        byid = refs[j["coverage"]].by_id
        cards = [byid[c] for c in j["cards"]]
        sents = sentences(t["text"][j["cid"]])
        mine = []
        for s_, k in listed_pairs(rec.get("text", ""), len(sents), cards):
            key = (sents[s_ - 1], cards[k - 1]["text"])         # the same sentence and record text in any condition: one check
            if key not in uniq:
                uniq[key] = {"key": key, "messages": pair_messages(sents[s_ - 1], cards[k - 1]["text"]), "max_tokens": config.M_OUT_PAIR}
            mine.append((s_, k, key))
        per_job.append(mine)
    return list(uniq.values()), per_job


def verdict3_from_pairs(mine: list[tuple], results: dict, v2_text: str) -> dict:
    """Any contradiction -> DEFECT (the first such sentence is the defective one); otherwise any agreement -> SUPPORTED;
    otherwise UNRESOLVED. A version-2 reply that cannot be read at all stays unread."""
    if not mine and parse_v3_steps(v2_text)["verdict"] is None:
        return {"verdict": None, "sentence": None, "evidence": [], "parsed": False}
    rel = [(s_, k, results[key]["relation"]) for s_, k, key in mine]
    con = sorted((s_, k) for s_, k, r in rel if r == "contradiction")
    agr = [(s_, k) for s_, k, r in rel if r == "agreement"]
    if con:
        return {"verdict": "DEFECT", "sentence": con[0][0], "evidence": sorted({k for _, k in con}), "parsed": True}
    if agr:
        return {"verdict": "SUPPORTED", "sentence": None, "evidence": sorted({k for _, k in agr}), "parsed": True}
    return {"verdict": "UNRESOLVED", "sentence": None, "evidence": [], "parsed": True}


def _scripted_pair(messages: list[dict]) -> str:
    """Dry-run reply (word overlap; not a model)."""
    u = messages[-1]["content"]
    sent = re.search(r"(?m)^Sentence: (.*)$", u).group(1)
    card = re.search(r"(?m)^Record: (.*)$", u).group(1)
    head = card.split(".", 1)[-1].split(":", 1)[0] if ":" in card else card
    subj = bool(_words(head)) and _words(head) <= _words(sent)
    val = _value(card)
    if not subj:
        return "Subject: no\nDetail: no\nAgree: none"
    return f"Subject: yes\nDetail: yes\nAgree: {'yes' if _words(val) <= _words(sent) else 'no'}"


G.SCRIPTED[PAIR_SYSTEM] = _scripted_pair


# Version 4 (notebook 04d; amendment 8). Version 3 never found a contradiction: asked whether a sentence and a record
# are about the same subject, the model answered no whenever their values differed. Version 4 asks the model only to
# pull answers out of text, which it does well: each record shown is turned into one question and its answer; the
# question is answered from the passage alone (or "none"); the validated answer judge (version 2) compares the two
# answers. This is the question-answering check of factual consistency (QAGS, Wang et al. 2020; QuestEval, Scialom et
# al. 2021) used as one step of the verifier.
QG_SYSTEM = ("You turn a reference record into one question and its answer. Write exactly two lines:\n"
             "Question: a short question that the record answers, naming the person, course or thing it is about\n"
             "Answer: the record's answer to that question, in a few words")

QA_SYSTEM = ("Answer the question from the passage alone. Write exactly two lines:\n"
             "Answer: the answer as the passage gives it, in a few words, or none if the passage does not answer this "
             "question about this exact person, course or thing\n"
             "Sentence: the number of the passage sentence that gives the answer, or none")

_QLINE = re.compile(r"(?im)^\W*question\W*?[:\-]\s*\**\s*(.+?)\s*$")
_ALINE = re.compile(r"(?im)^\W*answer\W*?[:\-]\s*\**\s*(.+?)\s*\**\s*$")
_SLINE = re.compile(r"(?im)^\W*sentence\W*?[:\-]\s*\**\s*\(?(\d+|none)\b")
_NONEISH = re.compile(r"(?i)^\W*(none|n/?a|not (stated|given|mentioned|answered|specified)|no answer|unknown)\W*$")


def qg_messages(card: str) -> list[dict]:
    return [{"role": "system", "content": QG_SYSTEM}, {"role": "user", "content": f"Record: {html.unescape(card)}"}]


def parse_qg(text: str) -> dict | None:
    q, a = _QLINE.search(text or ""), _ALINE.search(text or "")
    if not q or not a or _NONEISH.match(a.group(1)):
        return None
    return {"question": q.group(1).strip(" *"), "answer": a.group(1).strip(" *")}


def qa_messages(chunk_text: str, question: str) -> list[dict]:
    sents = "\n".join(f"({i + 1}) {html.unescape(s)}" for i, s in enumerate(sentences(chunk_text)))
    return [{"role": "system", "content": QA_SYSTEM}, {"role": "user", "content": f"Passage:\n{sents}\n\nQuestion: {question}"}]


_NO_ANSWER = re.compile(r"(?i)^\W*(none|no|n/?a|unknown|no answer|not (stated|given|mentioned|answered|specified|available|provided))\W*$"
                        r"|^\W*(no answer|the passage does not|there is no|this passage does not|not answered|i cannot|i can't|cannot be found|not found)\b"
                        r"|\bnot (given|mentioned|stated|provided|specified|available|found|listed|included)\b|\bno (information|mention)\b"
                        r"|^\W*sentence\b")
_SENT_ONLY = re.compile(r"(?i)^\W*(?:sentence\W*)?\(?(\d+)\)?\W*$")


def parse_qa(text: str, n_sentences: int) -> dict:
    """The answer from the passage. Llama-3.1-8B mostly leaves out the labels (notebook 04d: 'No answer\nNone',
    'None\nNone', '28 March 2027\n(2)', 'King Duncan\nSentence: 3'), so a labelled 'Answer:' line is used when there is
    one and the first line otherwise; the sentence number comes from a 'Sentence:' line or a line that holds only a
    number. answer None means the passage does not answer the question; read False means an empty reply."""
    t = (text or "").strip()
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    if not lines:
        return {"answer": None, "sentence": None, "read": False}
    a = _ALINE.search(t)
    if a:
        ans = a.group(1).strip(" *")
        rest = [x for x in lines if not _ALINE.match(x)]
    else:
        ans = lines[0].strip(" *\"'")
        rest = lines[1:]
    sm = _SLINE.search(t)
    num = sm.group(1) if sm else next((m.group(1) for m in (_SENT_ONLY.match(x) for x in rest) if m), None)
    sent = int(num) if num and num.isdigit() and 1 <= int(num) <= n_sentences else None
    if re.fullmatch(r"\(\d+\)", ans) or _NO_ANSWER.search(ans) or _NONEISH.match(ans):    # "(3)" alone names no answer
        ans = None
    return {"answer": ans, "sentence": sent, "read": True}


def _current_cards(job: dict, refs: dict) -> list[dict]:
    byid = refs[job["coverage"]].by_id
    return [c for c in (byid[x] for x in job["cards"]) if not c.get("archived")]


def qg_jobs(jobs: list[dict], refs: dict) -> list[dict]:
    """One question per distinct current record shown to any verdict-3 job."""
    seen = {}
    for j in jobs:
        if j["kind"] == "v3":
            for c in _current_cards(j, refs):
                if c["text"] not in seen:
                    seen[c["text"]] = {"key": c["text"], "messages": qg_messages(c["text"]), "max_tokens": config.M_OUT_QG}
    return list(seen.values())


def qa_jobs(t: dict, jobs: list[dict], refs: dict, qg: dict) -> list[dict]:
    """One answer per distinct (passage, record) whose record gave a question."""
    seen = {}
    for j in jobs:
        if j["kind"] == "v3":
            for c in _current_cards(j, refs):
                key = (t["text"][j["cid"]], c["text"])
                if qg.get(c["text"]) and key not in seen:
                    seen[key] = {"key": key, "messages": qa_messages(key[0], qg[c["text"]]["question"]), "max_tokens": config.M_OUT_QA}
    return list(seen.values())


def compare_jobs(qg: dict, qa: dict) -> tuple[dict, list[dict]]:
    """Relation of every (passage, record) the passage answers: an exact match (after the answer normaliser) is an
    agreement; any other pair of answers goes to the answer judge (version 2). Returns the relations settled without
    the judge and the judge jobs (each keyed by its (passage, record))."""
    import grading as GR
    settled, jobs = {}, []
    for key, r in qa.items():
        if r["answer"] is None:
            continue
        g = qg[key[1]]
        if GR.norm_squad(r["answer"]) == GR.norm_squad(g["answer"]):
            settled[key] = "agreement"
        else:
            jobs.append({"key": key, "messages": GR.judge_messages_2(g["question"], g["answer"], r["answer"]), "max_tokens": config.M_OUT_JUDGE_2})
    return settled, jobs


def verdict3_from_qa(job: dict, t: dict, refs: dict, qa: dict, rel: dict) -> dict:
    """Any contradiction -> DEFECT (the defective sentence is the one the passage answer came from, the earliest when
    several); otherwise any agreement -> SUPPORTED; otherwise UNRESOLVED."""
    chunk = t["text"][job["cid"]]
    con, agr = [], []
    for k, c in enumerate(job["cards"], start=1):
        key = (chunk, refs[job["coverage"]].by_id[c]["text"])
        r = rel.get(key)
        if r == "contradiction":
            con.append((qa[key]["sentence"] or 10 ** 6, k))
        elif r == "agreement":
            agr.append(k)
    if con:
        con.sort()
        s0 = con[0][0] if con[0][0] < 10 ** 6 else None
        every = sorted({s_ for s_, _ in con if s_ < 10 ** 6})     # amendment 14: every contradicted sentence, earliest first
        return {"verdict": "DEFECT", "sentence": s0, "sentences": every, "evidence": sorted({k for _, k in con}), "parsed": True}
    if agr:
        return {"verdict": "SUPPORTED", "sentence": None, "sentences": [], "evidence": sorted(agr), "parsed": True}
    return {"verdict": "UNRESOLVED", "sentence": None, "sentences": [], "evidence": [], "parsed": True}


# Version 5 (notebook 04f; amendment 10): version 4's stored replies with three fixed checks. In notebook 04e the
# passage check caught 94 in 100 planted defects but called 43 in 100 clean passages defective; reading those, the
# model often wrote a question without its subject ("When was the examination date?") and then answered it with
# another course's date, or answered with a sentence about another person or course. (1) A reply that says the
# passage does not give the detail ("... is not specified in the passage") is no answer. (2) An answer counts only
# when the sentence it came from, or the passage heading, names the record's subject (the record header names it:
# "CL402: ..." on the campus track, the page title on HotpotQA). (3) Two answers whose words are the same apart from
# extra words or a plural ("Thursday 09:00 to 10:00" and "Thursdays 09:00 to 10:00") are the same without the judge.
_SUBJECT_STOP = {"dr", "prof", "professor", "mr", "mrs", "ms", "the", "a", "an", "of", "and"}


def record_subject(card: str) -> str:
    """The subject a reference record names in its header: the page title of a HotpotQA snapshot record ("Title,
    sentence k: ..."), otherwise the text before the first colon ("CL402: examination date = ...")."""
    body = html.unescape(card).split(". ", 1)[1] if ". " in card else html.unescape(card)
    m = re.match(r"^(.*?), sentence \d+:", body)
    return (m.group(1) if m else body.split(":", 1)[0]).strip()


def _subject_words(x: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", html.unescape(x).lower()) if len(w) > 1 and w not in _SUBJECT_STOP}


def grounded(card: str, chunk_text: str, sentence: int | None) -> bool:
    """True when every word of the record's subject appears in the passage sentence the answer came from or in the
    passage heading (the text before a colon in its first 120 characters)."""
    subj = _subject_words(record_subject(card))
    if not subj:
        return True
    sents = sentences(chunk_text)
    head = chunk_text[:120].split(":", 1)[0] if ":" in chunk_text[:120] else ""
    where = ([sents[sentence - 1]] if sentence and 1 <= sentence <= len(sents) else []) + [head]
    return any(subj <= _subject_words(x) for x in where)


def same_wording(a: str, b: str) -> bool:
    """The words of one answer (after the answer normaliser, a plural "s" dropped) are all among the words of the other."""
    import grading as GR
    def ws(x):
        return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in GR.norm_squad(str(x)).split()}
    wa, wb = ws(a), ws(b)
    return bool(wa) and bool(wb) and (wa <= wb or wb <= wa)


def compare_jobs_5(qg: dict, qa: dict) -> tuple[dict, list[dict]]:
    """Version 5: as compare_jobs, but answers of the same wording are settled as an agreement without the judge."""
    import grading as GR
    settled, jobs = {}, []
    for key, r in qa.items():
        if r["answer"] is None:
            continue
        g = qg[key[1]]
        if GR.norm_squad(r["answer"]) == GR.norm_squad(g["answer"]) or same_wording(r["answer"], g["answer"]):
            settled[key] = "agreement"
        else:
            jobs.append({"key": key, "messages": GR.judge_messages_2(g["question"], g["answer"], r["answer"]), "max_tokens": config.M_OUT_JUDGE_2})
    return settled, jobs


def ground(qa: dict, rel: dict) -> dict:
    """Relations that pass the subject check; the others are no evidence ('not grounded')."""
    return {k: (v if v in ("agreement", "contradiction") and grounded(k[1], k[0], qa[k]["sentence"]) else
                ("not grounded" if v in ("agreement", "contradiction") else v)) for k, v in rel.items()}


# Version 6 (notebook 05d; amendment 13). On world version 2 a person's or module's details sit in two chunks, and the
# passage reader, asked for a detail the passage does not give, often answers with another detail of the same subject
# ("Where is Dr X's office?" -> "Extension 2350") or with the subject itself ("Dr X is a Dr."); the answer judge also
# called "extension 0634" and "extension 6034" the same. Three fixed checks on every relation that passed the subject
# check: (1) the passage answer is the same kind of detail as the record's answer (a date for a date, a room for a
# room, a time for a time; plain numbers, numbers of days and telephone extensions count as one kind); (2) an answer
# whose words only name the record's subject, or a person in general, is no answer; (3) "the same" needs every number
# of the record's answer in the passage answer (ordinal words count as numbers), otherwise it is a contradiction.
_MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
_NUMERIC_KINDS = {"number", "days", "extension"}
_ONLY_SUBJECT_STOP = _SUBJECT_STOP | {"is", "are", "be", "in", "at", "on", "for", "to", "staff", "member", "doctor", "person",
                                      "employee", "academic", "module", "course"}
_ORDINALS = {"first": "1", "second": "2", "third": "3", "fourth": "4"}


def answer_kind(a: str) -> str:
    s = str(a).lower()
    for w, d in _ORDINALS.items():
        s = re.sub(rf"\b{w}\b", d, s)
    if re.search(rf"\b\d{{1,2}} ({_MONTHS})\b|\b({_MONTHS}) \d{{1,2}}\b", s):
        return "date"
    if re.search(r"\b\d{1,2}:\d{2}\b", s):
        return "time"
    if re.search(r"\bextension\b|\bext\.?\b", s) or (re.fullmatch(r"\D*\b\d{4}\b\D*", s)
                                                       and not re.search(r"%|per cent|credit|£|days?|pages?|students|places", s)):
        return "extension"
    if re.search(r"\broom\b|\b[a-z]+ \d\.\d{2}\b", s):
        return "room"
    if re.search(r"%|per cent|percent", s):
        return "percent"
    if re.search(r"£|\bpounds?\b|\bpence\b", s):
        return "money"
    if re.search(r"\bdays?\b", s):
        return "days"
    if re.search(r"\d", s):
        return "number"
    return "text"


def same_kind(a: str, b: str) -> bool:
    ka, kb = answer_kind(a), answer_kind(b)
    return ka == kb or (ka in _NUMERIC_KINDS and kb in _NUMERIC_KINDS)


def names_only_subject(answer: str, card: str) -> bool:
    subject_words = set(re.findall(r"[a-z0-9]+", record_subject(card).lower()))
    words = set(re.findall(r"[a-z0-9]+", str(answer).lower())) - _ONLY_SUBJECT_STOP
    return not (words - subject_words)


def record_numbers_in(answer: str, record_answer: str) -> bool:
    a = str(answer).lower()
    for w, d in _ORDINALS.items():
        a = re.sub(rf"\b{w}\b", d, a)
    have = set(re.findall(r"\d+", a))
    return all(x in have for x in re.findall(r"\d+", str(record_answer)))


def check6(card: str, record_answer: str, passage_answer: str, relation: str) -> str:
    """Version 6: a relation after the subject check, put through the three fixed checks."""
    if relation not in ("agreement", "contradiction"):
        return relation
    if not same_kind(passage_answer, record_answer):
        return "kind differs"
    if answer_kind(record_answer) == "text" and names_only_subject(passage_answer, card):
        return "names only the subject"
    if relation == "agreement" and re.search(r"\d", str(record_answer)) and not record_numbers_in(passage_answer, record_answer):
        return "contradiction"
    return relation


def ground6(qg: dict, qa: dict, rel: dict) -> dict:
    """Version 6 relations: version 5's subject check, then check6."""
    g = ground(qa, rel)
    return {k: check6(k[1], qg[k[1]]["answer"], qa[k]["answer"], v) for k, v in g.items()}


def _scripted_qg(messages: list[dict]) -> str:
    """Dry-run reply (record layout; not a model)."""
    card = re.search(r"(?m)^Record: (.*)$", messages[-1]["content"]).group(1)
    body = card.split(". ", 1)[-1]
    if "=" in body:
        head, val = body.split("=", 1)
        ent, _, attr = head.partition(":")
        return f"Question: What is the {attr.strip() or 'detail'} of {ent.strip()}?\nAnswer: {val.strip(' .')}"
    return f"Question: What does the record say about {body[:40]}?\nAnswer: {body.split(':')[-1].strip(' .')[:40]}"


def _scripted_qa(messages: list[dict]) -> str:
    """Dry-run reply (word overlap; not a model)."""
    u = messages[-1]["content"]
    q = re.search(r"(?m)^Question: (.*)$", u).group(1)
    m = re.search(r"What is the (.*) of (.*)\?$", q)
    if not m:
        return "None\nNone"
    ent = _words(m.group(2))
    for mm in re.finditer(r"(?m)^\((\d+)\) (.*)$", u):
        sw = _words(mm.group(2))
        if ent and ent <= sw:
            digits = re.findall(r"[A-Z][a-z]+ \d+\.\d+|\d+ [A-Z][a-z]+ \d{4}|\d+%|\d+", mm.group(2))
            if digits:
                return f"{digits[-1]}\n({mm.group(1)})"          # unlabelled, as the model writes it (notebook 04d)
    return "No answer\nNone"


G.SCRIPTED[QG_SYSTEM] = _scripted_qg
G.SCRIPTED[QA_SYSTEM] = _scripted_qa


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
        self.by_id = {c["card_id"]: c for c in cards}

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
def chunk_sentences(t: dict) -> list[str]:
    """Every sentence of every chunk of a track (version 6 searches the records for each; notebooks encode them on
    the card before the model servers start)."""
    return sorted({s for x in t["text"].values() for s in sentences(x)})


def build_jobs(t: dict, receipts: list[dict], refs: dict[str, "RefIndex"], k_q: int = config.REF_K["question"],
               k_c: int = config.REF_K["chunk"], version: str = "1", k_s: int = config.REF_K["sentence"]) -> list[dict]:
    """Verdict 1 for every receipt and verdict 3 for every chunk of its deployed context, under every reference
    condition of the track. Each job carries the card ids shown, for the record. Versions 1 to 5 show the same cards
    (the question's and the chunk's nearest); version 6 adds the k_s nearest cards of every sentence of the chunk, so
    a chunk that states many details is checked against the record of each (amendment 13)."""
    mo = config.M_OUT_VERIFIER if version == "1" else config.M_OUT_VERIFIER_2
    jobs = []
    for cov, ri in refs.items():
        qa = [f"{r['question']} {r['answer']}" for r in receipts]
        hits_q = ri.search(qa, k_q)
        chunk_ids = sorted({c for r in receipts for c in r["retrieved"]})
        hits_c = dict(zip(chunk_ids, ri.search([t["text"][c] for c in chunk_ids], k_c)))
        if version == "6":
            sents = {c: sentences(t["text"][c]) for c in chunk_ids}
            flat = sorted({x for v in sents.values() for x in v})
            hs = dict(zip(flat, ri.search(flat, k_s)))
            hits_c = {c: list(dict.fromkeys(hits_c[c] + [i for x in sents[c] for i in hs[x]])) for c in chunk_ids}
        for r, hq in zip(receipts, hits_q):
            cards = [ri.texts[i] for i in hq]
            jobs.append({"kind": "v1", "coverage": cov, "receipt_id": r["receipt_id"], "cid": None,
                         "cards": [ri.cards[i]["card_id"] for i in hq],
                         "messages": v1_messages(r["question"], r["answer"], cards) if version == "1" else v1_messages_2(r["question"], r["answer"], cards),
                         "max_tokens": mo})
            for c in r["retrieved"]:
                idx = list(dict.fromkeys(hq[:k_c] + hits_c[c]))
                cards_c = [ri.texts[i] for i in idx]
                jobs.append({"kind": "v3", "coverage": cov, "receipt_id": r["receipt_id"], "cid": c,
                             "cards": [ri.cards[i]["card_id"] for i in idx],
                             "messages": v3_messages(r["question"], r["answer"], t["text"][c], cards_c) if version == "1" else v3_messages_2(t["text"][c], cards_c),
                             "max_tokens": mo})
    return jobs


def evaluate(t: dict, jobs: list[dict], recs: list[dict], outcomes: dict[str, dict], refs: dict[str, "RefIndex"],
             version: str = "1", pairs: tuple | None = None) -> tuple[list[dict], dict]:
    """Per-job rows (prediction, truth) and accuracy tables by verdict, coverage, split and, for verdict 3, chunk kind.
    Version 3 reads verdict 1 as version 2 does and verdict 3 from `pairs` = (per-job pair keys, pair results); version 4
    takes `recs` as the verdict-3 predictions themselves (verdict-3 jobs only)."""
    rows = []
    for i, (j, rec) in enumerate(zip(jobs, recs)):
        o = outcomes[j["receipt_id"]]
        f = t["by_id"][o["family_id"]]
        cur = refs[j["coverage"]].current
        if version == "3" and j["kind"] == "v3":
            p = verdict3_from_pairs(pairs[0][i], pairs[1], rec.get("text", ""))
        elif version == "4":
            p = rec                                     # version 4: the verdict-3 prediction is computed beforehand
        else:
            p = parse_job(j, rec.get("text", ""), "2" if version == "3" else version)
        if j["kind"] == "v1":
            truth = truth_v1(f, o, cur)
            row = {"kind": "v1", "kind_chunk": None, "sentence_truth": None}
        else:
            m = t["manifest"][j["cid"]]
            truth = truth_v3(m, cur)
            st = sentence_of_span(t["text"][j["cid"]], m["defect"]["span"]) if m.get("defect") else None
            row = {"kind": "v3", "kind_chunk": m["kind"], "sentence_truth": st}
        rows.append({**row, "track": t["track"], "coverage": j["coverage"], "receipt_id": j["receipt_id"], "cid": j["cid"],
                     "split": o["split"], "outcome": o["outcome"], "truth": truth, "pred": p["verdict"], "sentence_pred": p["sentence"],
                     "sentences_pred": p.get("sentences"), "evidence": p["evidence"], "cards": j["cards"], "raw": (rec.get("text") or "")[:600], "finish": rec.get("finish")})
    return rows, tables_of(rows, refs)


def rescore(t: dict, rows: list[dict], outcomes: dict[str, dict], refs: dict) -> list[dict]:
    """Verdict-1 truth re-read under newer outcomes (the predictions are unchanged); verdict-3 truth does not depend
    on outcomes."""
    out = []
    for r in rows:
        o = outcomes[r["receipt_id"]]
        r2 = {**r, "outcome": o["outcome"]}
        if r["kind"] == "v1":
            r2["truth"] = truth_v1(t["by_id"][o["family_id"]], o, refs[r["coverage"]].current)
        out.append(r2)
    return out


def tables_of(rows: list[dict], refs: dict) -> dict:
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
    return tables


def flagged_sentences(rows: list[dict], qa_rows: list[dict], card_text: dict[str, dict[str, str]]) -> list[dict]:
    """Amendment 14, for verdict-3 rows written before the list existed (notebook 05d): every sentence whose record
    comparison is a contradiction, rebuilt from the committed passage-answer table (one row per chunk and record, with
    the sentence the answer came from and the relation after the fixed checks). `card_text` maps coverage -> card id
    -> record text. The earliest rebuilt sentence must equal the stored `sentence_pred`; rows where it does not are
    counted by the caller."""
    rel = {}
    for q in qa_rows:
        s_ = q.get("sentence")
        rel[(q["cid"], q["record"])] = (q.get("relation"), int(s_) if s_ is not None and s_ == s_ else None)
    out = []
    for r in rows:
        if r["kind"] != "v3" or r["pred"] != "DEFECT":
            out.append({**r, "sentences_pred": [] if r["kind"] == "v3" else None})
            continue
        texts = card_text[r["coverage"]]
        got = sorted({x for c in r["cards"] for k, x in [rel.get((r["cid"], texts.get(c)), (None, None))] if k == "contradiction" and x})
        out.append({**r, "sentences_pred": got})
    return out
