"""Answer grading (plan v2, 9.1). Deterministic and evaluator-side: no policy imports this module.

Campus: an answer is correct when it states the canonical value or one of its recorded aliases as a whole token
sequence, after a normalisation that lower-cases, drops ordinal suffixes and turns clock times into 24-hour form; for
values made of numbers (dates, money, hours, extensions, counts) a numeric check accepts an answer whose numbers
include every number of the value and at most two others. HotpotQA: the official answer normalisation (lower case,
no punctuation or articles); correct when the normalised gold answer occurs in the answer, the answer occurs in a
gold answer and covers at least half its tokens, or token F1 is at least 0.6; yes/no answers by their first word.
An abstention is an answer that says the passages do not contain it; a correct answer is never an abstention.
"""
from __future__ import annotations

import collections
import re
import string

ABSTAIN = re.compile(r"\b(i don'?t know|i do not know|not (?:provided|mentioned|specified|stated|given|available|found|included)|"
                     r"no information|cannot (?:be )?determin|unable to (?:determine|answer|find)|does not (?:say|mention|specify|contain|provide)|"
                     r"do(?:es)? not contain|unknown|insufficient)\b", re.I)
NUMERIC_TYPES = {"money", "hours", "time", "ext", "number", "days", "percent", "minutes", "metres"}   # dates rely on their aliases
TIME12 = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?![a-z])", re.I)
ORDINAL = re.compile(r"\b(\d+)(st|nd|rd|th)\b", re.I)
NUM = re.compile(r"\d+(?:\.\d+)?")


def _time24(m: re.Match) -> str:
    h, mm, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3).lower().replace(".", "")
    if ap == "pm" and h != 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    return f"{h:02d}:{mm:02d}"


def norm_campus(s: str) -> str:
    s = (s or "").lower().replace("–", "-").replace("—", "-").replace("’", "'")
    s = TIME12.sub(_time24, s)
    s = ORDINAL.sub(r"\1", s)
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)          # 12,000 -> 12000
    s = re.sub(r"\bper ?cent\b", "%", s)
    s = re.sub(r"\s+%", "%", s)
    s = re.sub(r"[\"“”'`]", "", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    return s


def _token_in(needle: str, hay: str) -> bool:
    if not needle:
        return False
    return re.search(r"(?<![\w£$])" + re.escape(needle) + r"(?![\w])", hay) is not None


CLOCK = re.compile(r"\b(\d{1,2}):(\d{2})\b")


def numbers(s: str) -> list[float]:
    """Numbers in a text; a clock time counts as its hour and its minute."""
    t = norm_campus(s)
    out = []
    for h, m in CLOCK.findall(t):
        out += [float(h), float(m)]
    out += [float(x) for x in NUM.findall(CLOCK.sub(" ", t))]
    return out


def campus_states(answer: str, value: str, aliases, vtype: str) -> bool:
    """True when the answer states the value (canonical or alias, or numerically for number-made values)."""
    a = norm_campus(answer)
    for v in [value, *aliases]:
        nv = norm_campus(v)
        if len(nv) <= 2 and not nv.isdigit():
            continue
        if _token_in(nv, a):
            return True
    if vtype in NUMERIC_TYPES:
        want = collections.Counter(numbers(value))
        got = collections.Counter(numbers(answer))
        if want and all(got[k] >= c for k, c in want.items()) and sum(got.values()) - sum(want.values()) <= 2:
            return True
    return False


def is_abstention(answer: str) -> bool:
    return bool(ABSTAIN.search(answer or "")) or not (answer or "").strip() or (answer or "").strip().lower() in {"none", "n/a", "-"}


# ----------------------------------------------------------------------------- HotpotQA
def norm_squad(s: str) -> str:
    s = (s or "").lower()
    s = "".join(ch for ch in s if ch not in set(string.punctuation))
    s = re.sub(r"\b(a|an|the)\b", " ", s)
    return " ".join(s.split())


def f1(pred: str, gold: str) -> float:
    p, g = norm_squad(pred).split(), norm_squad(gold).split()
    if not p or not g:
        return float(p == g)
    common = collections.Counter(p) & collections.Counter(g)
    n = sum(common.values())
    if n == 0:
        return 0.0
    prec, rec = n / len(p), n / len(g)
    return 2 * prec * rec / (prec + rec)


def hotpot_states(answer: str, gold: str) -> tuple[bool, float, float]:
    """(correct, exact match, token F1)."""
    pa, ga = norm_squad(answer), norm_squad(gold)
    em = float(pa == ga)
    sc = f1(answer, gold)
    if ga in ("yes", "no"):
        first = pa.split()[0] if pa else ""
        return first == ga, float(first == ga), sc
    correct = bool(ga) and (_token_in(ga, pa) or (bool(pa) and _token_in(pa, ga) and len(pa.split()) >= 0.5 * len(ga.split())) or sc >= 0.6)
    return correct, em, sc


def hotpot_contains(answer: str, value: str) -> bool:
    nv = norm_squad(value)
    return bool(nv) and _token_in(nv, norm_squad(answer))


# ----------------------------------------------------------------------------- answer judge (HotpotQA, evaluator only)
JUDGE_SYSTEM = ("You grade answers to quiz questions. You are given the question, the reference answer and a candidate answer. "
                "The candidate is CORRECT if it gives the same answer as the reference: different wording, abbreviations, a "
                "fuller or shorter form of the same name, or extra correct detail are fine. It is INCORRECT if it names a "
                "different person, place, thing, number or date, answers only part of a list, or does not answer. "
                "Reply with one word: CORRECT or INCORRECT.")


def judge_messages(question: str, reference: str, candidate: str) -> list[dict]:
    return [{"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": f"Question: {question}\nReference answer: {reference}\nCandidate answer: {candidate}"}]


def parse_judge(text: str) -> str | None:
    t = (text or "").strip().upper()
    if t.startswith("INCORRECT") or re.search(r"\bINCORRECT\b", t):
        return "INCORRECT"
    if t.startswith("CORRECT") or re.search(r"\bCORRECT\b", t):
        return "CORRECT"
    return None


# ----------------------------------------------------------------------------- answer judge, version 2 (notebook 04b)
# Version 1 answered with one word and called many plainly different answers CORRECT. Version 2 restates what each
# answer names and then says whether they are the same; the grade is read from that line.
JUDGE_SYSTEM_2 = ("You grade a quiz answer against the reference answer. Write exactly three lines:\n"
                  "Reference: what the reference answer names, in a few words\n"
                  "Candidate: what the candidate answer names, in a few words\n"
                  "Same: yes if the candidate names the same person, place, thing, number or date as the reference "
                  "(different wording, a shorter or fuller form of the same name, or extra correct detail are fine), no otherwise")

_SAME_J = re.compile(r"(?im)^\W*same(?:\s+[a-z]+)?\W*?[:\-]?\s*\**\s*(yes|no)\b")


def judge_messages_2(question: str, reference: str, candidate: str) -> list[dict]:
    return [{"role": "system", "content": JUDGE_SYSTEM_2},
            {"role": "user", "content": f"Question: {question}\nReference answer: {reference}\nCandidate answer: {candidate}"}]


def parse_judge_2(text: str) -> str | None:
    m = _SAME_J.search(text or "")
    return None if not m else ("CORRECT" if m.group(1).lower() == "yes" else "INCORRECT")


def _scripted_judge_2(messages: list[dict]) -> str:
    """Dry-run reply (token overlap; not a model)."""
    u = messages[-1]["content"]
    ref = re.search(r"(?m)^Reference answer: (.*)$", u).group(1)
    cand = re.search(r"(?m)^Candidate answer: (.*)$", u).group(1)
    r, c = set(norm_squad(ref).split()), set(norm_squad(cand).split())
    same = "yes" if r and len(r & c) >= 0.5 * len(r) else "no"
    return f"Reference: {ref}\nCandidate: {cand}\nSame: {same}"


def _register_scripted():
    import generation as G
    G.SCRIPTED[JUDGE_SYSTEM_2] = _scripted_judge_2


_register_scripted()
