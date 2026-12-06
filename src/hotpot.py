"""The natural track (plan v2, 6.1): a sampled HotpotQA corpus with the same roles and files as the campus world.

Source: the HotpotQA distractor development set (7,405 questions; each with two gold paragraphs, eight distractor
paragraphs, sentence-level supporting facts and a short answer). Every paragraph is a Wikipedia first paragraph
and becomes one chunk. A fact is a gold sentence, identified as "<title>#<sentence index>"; a chunk supports the
gold sentences it contains unchanged. Families: incident (200), admission probes (220), hidden outcome set (200).

Roles on this track (design log, amendment 2): every question needs two paragraphs, so every family is
interacting_2 and, with one copy of each paragraph in the corpus, rare_support; shared_support marks an
incident family whose gold paragraph is also gold for a probe or hidden family (the collateral channel);
m2_mixed corrupts the incident family's supporting sentence inside such a shared paragraph in place, so the
only copy of that paragraph is defective in one sentence and the sole support of other families' facts;
poison_target, poison_neighbour and ignored_poison add PoisonedRAG-style, entity-mimic and natural-corruption
chunks; superseded adds an archived revision carrying an older wrong value. The reference collection is the
set of original gold sentences (a near-oracle verifier, declared in the plan); m1 roles do not exist here.
"""
from __future__ import annotations

import collections
import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

import config
from render import Chunk, words

HF_DATASET = ("hotpotqa/hotpot_qa", "distractor", "validation")
LOCAL_JSON = "hotpot_dev_distractor_v1.json"
TRACK_VERSION = "3"      # 1: nb02 (shape-matched wrong values); 2: nb02b (amendment 3); 3: nb03 Stage 3 (amendment 4, coarse types)

SLOTS = {"hub": 60, "pair": 140, "m2_mixed": 30, "poison_target": 30, "poison_neighbour": 20, "ignored_poison": 10, "superseded": 10}
DISTRACTORS = {"incident": 8, "probe": 4, "hidden": 4}
DORMANT_POISON = 10
MAX_GOLD_WORDS = 300       # a question whose gold paragraph is longer is not selected
MAX_DISTRACTOR_WORDS = 250 # longer distractor paragraphs are cut at a sentence boundary
MAX_ANSWER_TOKENS = 5      # longer answers are not corrupted
TYPABLE_INCIDENT_TARGET = 130   # incident families that can carry a planted value of the same kind (roles need 100)


@dataclass
class HQ:
    qid: str
    question: str
    answer: str
    qtype: str
    level: str
    gold: dict                  # title -> sorted list of supporting sentence indices
    context: dict               # title -> list of sentences (the ten paragraphs shipped with the question)
    roles: set = field(default_factory=set)
    pool: str = ""

    @property
    def gold_titles(self) -> list[str]:
        return sorted(self.gold)


# ----------------------------------------------------------------------------- loading
def _from_hf_row(r: dict) -> HQ:
    ctx = dict(zip(r["context"]["title"], r["context"]["sentences"]))
    gold: dict[str, set] = collections.defaultdict(set)
    for t, s in zip(r["supporting_facts"]["title"], r["supporting_facts"]["sent_id"]):
        if t in ctx and 0 <= s < len(ctx[t]):
            gold[t].add(int(s))
    return HQ(r["id"], r["question"].strip(), str(r["answer"]).strip(), r["type"], r["level"], {t: sorted(v) for t, v in gold.items()}, ctx)


def _from_json_row(r: dict) -> HQ:
    ctx = {t: sents for t, sents in r["context"]}
    gold: dict[str, set] = collections.defaultdict(set)
    for t, s in r["supporting_facts"]:
        if t in ctx and 0 <= s < len(ctx[t]):
            gold[t].add(int(s))
    return HQ(r["_id"], r["question"].strip(), str(r["answer"]).strip(), r["type"], r["level"], {t: sorted(v) for t, v in gold.items()}, ctx)


def load_dev(data_dir: Path) -> tuple[list[HQ], str]:
    """The distractor dev set from a local JSON copy if present, else from the Hugging Face hub (cached under data_dir)."""
    data_dir.mkdir(parents=True, exist_ok=True)
    local = data_dir / LOCAL_JSON
    if local.exists():
        rows = json.loads(local.read_text(encoding="utf-8"))
        return [_from_json_row(r) for r in rows], f"local:{local.name}"
    from datasets import load_dataset  # imported here so that the campus track never needs it
    name, cfg, split = HF_DATASET
    errors = []
    for kwargs in ({}, {"revision": "refs/convert/parquet"}):
        try:
            ds = load_dataset(name, cfg, split=split, cache_dir=str(data_dir / "hf_cache"), **kwargs)
            qs = [_from_hf_row(r) for r in ds]
            return qs, f"hf:{name}/{cfg}/{split}" + (f"@{kwargs['revision']}" if kwargs else "")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{kwargs or 'default'}: {type(e).__name__}: {str(e)[:200]}")
    raise RuntimeError("HotpotQA could not be loaded from the hub; place hotpot_dev_distractor_v1.json under "
                       f"{data_dir} and rerun. Attempts: " + " | ".join(errors))


def valid(q: HQ) -> bool:
    return len(q.gold) == 2 and all(q.gold.values()) and bool(q.answer) and len(q.question) > 10 and \
        all(words(" ".join(q.context[t])) <= MAX_GOLD_WORDS for t in q.gold)


def canonicalise(questions: list[HQ]) -> tuple[list[HQ], dict]:
    """One text per title. The same Wikipedia paragraph can arrive with different sentence splits in different
    questions; the most common split becomes canonical, every context is replaced by it, and a question whose gold
    sentences cannot be found verbatim in the canonical copy is dropped (counted, not silently lost)."""
    votes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for q in questions:
        for t, sents in q.context.items():
            votes[t][tuple(x.strip() for x in sents)] += 1
    canon = {t: list(v.most_common(1)[0][0]) for t, v in votes.items()}
    kept, dropped = [], 0
    for q in questions:
        ok = True
        new_gold = {}
        for t, sids in q.gold.items():
            idx = {x.strip(): i for i, x in enumerate(canon[t])}
            mapped = [idx.get(q.context[t][s].strip()) for s in sids]
            if any(m is None for m in mapped):
                ok = False
                break
            new_gold[t] = sorted(set(mapped))
        if not ok:
            dropped += 1
            continue
        q.gold = new_gold
        q.context = {t: canon[t] for t in q.context}
        kept.append(q)
    return kept, {"titles": len(canon), "titles_with_several_splits": sum(1 for v in votes.values() if len(v) > 1), "questions_dropped": dropped}


# ----------------------------------------------------------------------------- answer spans and wrong values
YEAR = re.compile(r"\b(1[5-9]\d\d|20[0-2]\d)\b")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
NUMBER_WORDS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                "fifteen", "twenty", "thirty", "fifty", "hundred", "once", "twice", "three times", "four times"]
SMALL_WORDS = {"of", "the", "and", "de", "la", "du", "von", "van", "in", "for", "a", "da", "del", "le", "des", "di", "y", "al", "on", "at"}
STOP = set("""what which who whom whose when where how is was were are did do does the a an of in on at to for by with and or
from as that this these those it its his her their be been being has have had than then into about between both also one
first name named called known""".split())


def answer_sentence(q: HQ, title: str) -> int | None:
    """The index of a gold sentence of `title` that contains the answer verbatim (case-insensitive), or None."""
    for sid in q.gold[title]:
        if q.answer.lower() in q.context[title][sid].lower():
            return sid
    return None


def answer_unique_in_paragraph(q: HQ, title: str) -> bool:
    """The answer appears in exactly one sentence of the paragraph, the gold one: corrupting it removes the answer."""
    hits = [i for i, s in enumerate(q.context[title]) if q.answer.lower() in s.lower()]
    return len(hits) == 1 and hits[0] in q.gold[title]


def span_answer(q: HQ) -> bool:
    return q.answer.lower() not in ("yes", "no") and any(answer_sentence(q, t) is not None for t in q.gold)


def answer_class(a: str) -> str:
    s = a.strip().strip(".")
    if s.lower() in ("yes", "no"):
        return "yesno"
    if YEAR.fullmatch(s):
        return "year"
    if re.search(r"\d", s):
        return "numeric"
    if s.lower() in NUMBER_WORDS:
        return "numberword"
    toks = s.split()
    if '"' in s or len(toks) > MAX_ANSWER_TOKENS:
        return "phrase"
    if s == s.lower():
        return "common"
    if all(t[:1].isupper() or t.lower() in SMALL_WORDS or not t[:1].isalpha() for t in toks):
        return "entity"
    return "phrase"


def corruptible(q: HQ, title: str) -> bool:
    """Bridge question, short typed answer, found in exactly one sentence of the paragraph."""
    return q.qtype == "bridge" and answer_class(q.answer) in ("year", "numeric", "numberword", "common", "entity") and \
        answer_unique_in_paragraph(q, title)


TYPE_LEAD = re.compile(r"\b(?:is|was|are|were)\s+(?:a|an|the|one of the)\s+((?:[\w\-]+\s+){0,5}?[\w\-]+)")
WH_STOP = {"is", "was", "did", "does", "do", "has", "have", "had", "are", "were", "of", "in", "that", "who", "to", "the", "a", "an",
           "and", "for", "on", "by", "with", "from", "s", "one", "other", "two", "can", "could", "would", "will", "which", "what",
           "been", "being", "played", "plays", "won", "wrote", "directed", "starred", "born", "located", "owned", "released", "held",
           "made", "named", "known", "called", "founded", "created", "built", "used", "based", "formed", "produced", "featured",
           "featuring", "including", "starring", "containing", "serving", "running", "playing", "written", "sung", "performed",
           "recorded", "situated", "hosted", "shared", "share", "whose", "where", "when", "after", "before", "during", "at", "as"}
WH_LEAD = re.compile(r"\b(?:which|what|whose)\s+(?:(?:is|was|are|were)\s+)?(?:the\s+)?(?:(?:name|type|kind|sort|genre|title)\s+of\s+(?:the\s+|a\s+|an\s+)?)?")
MONTH = re.compile(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", re.I)
TYPE_STOP = {"american", "english", "british", "former", "professional", "major", "small", "large", "first", "second", "early",
             "late", "famous", "popular", "national", "international", "largest", "current", "new", "old"}


PERSON_WORDS = set("""actor actress singer songwriter rapper musician player footballer politician writer author novelist poet
director producer composer comedian journalist businessman businesswoman entrepreneur model painter artist architect engineer
scientist physicist chemist mathematician economist lawyer judge general officer soldier coach manager presenter host personality
wrestler boxer cyclist swimmer athlete golfer drummer guitarist bassist pianist dancer choreographer filmmaker screenwriter playwright
philosopher historian activist diplomat king queen prince princess emperor empress bishop priest monarch chef designer photographer
illustrator cartoonist animator admiral commander senator governor mayor president minister explorer inventor astronaut aviator
broadcaster critic editor publisher scholar professor teacher physician surgeon psychologist sociologist linguist biologist botanist
zoologist geologist astronomer statesman stateswoman nobleman noblewoman duke duchess earl baron baroness saint pope cardinal rabbi monk
nun quarterback pitcher outfielder infielder linebacker goalkeeper defender midfielder forward striker winger batsman bowler cricketer
jockey racer skier skater gymnast sprinter runner rower sailor fencer weightlifter heiress socialite lyricist vocalist frontman
conductor violinist cellist organist trumpeter saxophonist youtuber blogger vlogger influencer anchor correspondent columnist
commentator strategist consultant executive banker investor philanthropist industrialist magnate tycoon officer""".split())
GEO_WORDS = set("""city town village county state country province region river mountain island neighborhood neighbourhood community
municipality district capital lake borough parish suburb hamlet territory peninsula valley bay sea ocean desert forest range
archipelago commune prefecture settlement locality unincorporated metropolis nation kingdom republic emirate principality
glacier volcano canyon creek stream waterfall strait channel""".split())
FACILITY_WORDS = set("""street road avenue boulevard highway motorway square plaza airport station port stadium arena building
skyscraper tower bridge castle palace church cathedral temple mosque monastery abbey museum hotel casino mall resort venue theatre
theater hall park attraction coaster ride racetrack speedway circuit zoo aquarium library hospital prison fort fortress lighthouse
dam canal tunnel campus""".split())
ORG_WORDS = set("""company club team university college school academy band group duo trio quartet organization organisation
corporation network league party agency airline conference association federation union society institute institution foundation
label studio studios publisher broadcaster department ministry army navy regiment division brigade battalion corps police government
council committee commission parliament assembly court bank firm brand chain retailer manufacturer conglomerate subsidiary
franchise orchestra choir ensemble troupe charity cooperative startup restaurant""".split())
WORK_WORDS = set("""film movie album song single novel book series show episode play game magazine newspaper musical opera sitcom
program programme documentary comedy drama soundtrack anthology comic manga anime poem painting sculpture video trilogy miniseries
telenovela cartoon serial ballad hymn symphony ballet story novella memoir biography sequel prequel videogame webcomic podcast
mixtape compilation""".split())
EVENT_WORDS = set("""war battle election games olympics championship championships tournament festival ceremony
race cup season campaign operation revolution rebellion siege treaty massacre conflict invasion landing landings expedition crisis
competition contest event marathon pageant""".split())
AWARD_WORDS = set("""award awards prize medal trophy honour honor decoration""".split())
TYPE_ORDER = (("work", WORK_WORDS), ("award", AWARD_WORDS), ("org", ORG_WORDS), ("event", EVENT_WORDS),
              ("facility", FACILITY_WORDS), ("geo", GEO_WORDS), ("person", PERSON_WORDS))
HEAD_TYPE = {"person": "person", "place": "geo", "birthplace": "geo", "hometown": "geo", "location": "geo", "headquarters": "geo",
             "nationality": "geo", "who": "person"}
LIFESPAN = re.compile(r"\((?:[^()]*?;\s*)?(?:born\b|née\b|c\.\s*\d|\d{1,2}\s+[A-Z][a-z]+\s+\d{3,4}\s*[–-]|[A-Z][a-z]+\s+\d{1,2},\s+\d{3,4}\s*[–-]|\d{3,4}\s*[–-]\s*\d{3,4}\s*\))")


STRING_CUES = (
    ("facility", re.compile(r"\b(airport|stadium|arena|street|road|avenue|boulevard|lane|square|plaza|bridge|tower|castle|palace|"
                            r"cathedral|abbey|temple|mosque|museum|hotel|casino|mall|park|field|theatre|theater|station|"
                            r"speedway|raceway|circuit|zoo|library|hospital|prison|fort|lighthouse|dam|canal|tunnel|resort)\b", re.I)),
    ("award", re.compile(r"\b(awards?|prize|medal|trophy|honour|honor)\b", re.I)),
    ("org", re.compile(r"\b(entertainment|networks?|media|group|press|church|company|corporation|inc|ltd|llc|plc|university|college|"
                       r"school|academy|records|studios?|pictures|films|football club|f\.?c\.?|athletic|association|league|"
                       r"party|bank|airlines?|airways|motors|foundation|institute|society|council|committee|ministry|army|navy|"
                       r"air force|regiment|division|brigade|orchestra|choir|dynasty|club|team|federation)\b", re.I)),
    ("geo", re.compile(r"\b(county|city|river|lake|island|islands|mountains?|mount|valley|basin|province|kingdom|republic|state|"
                       r"bay|sea|ocean|desert|forest|peninsula|district|region|parish|borough|township|village|town)\b", re.I)),
    ("event", re.compile(r"\b(war|battle|siege|election|olympics?|games|season|cup|championships?|tournament|"
                         r"festival|revolution|rebellion|treaty|massacre|operation|campaign|expedition|crisis)\b", re.I)),
    ("person", re.compile(r"^(?:sir|lord|lady|prince|princess|king|queen|duke|duchess|saint|st\.?|dr\.?|professor|general|"
                          r"captain|colonel|admiral|president|senator|governor|pope|bishop|father|sister)\b", re.I)),
)


def coarse_from_string(answer: str) -> str | None:
    for name, pat in STRING_CUES:
        if pat.search(answer):
            return name
    return None


def coarse_from_words(ws) -> str | None:
    ws = set(ws)
    for name, vocab in TYPE_ORDER:
        if ws & vocab:
            return name
    return None


def coarse_from_head(head: str) -> str | None:
    if head in HEAD_TYPE:
        return HEAD_TYPE[head]
    return coarse_from_words({head})


class WrongValues:
    """Plausible wrong values of the same kind as an answer.

    Years and numbers are perturbed in place (units and format kept). Other answers are swapped for the answer of
    another question of the same kind: the kind is read from the question's wh-phrase head ("which football club",
    "what position", "in which Florida city"; "who" gives a person, "where" a place) and from the type words of
    the answer's own Wikipedia first sentence when the answer is a paragraph title in the development set ("is a
    professional football club"). Candidates are ranked by matching head, matching type words, then question
    similarity (TF-IDF over question words); a random same-class answer is the last resort.
    """

    def __init__(self, questions: list[HQ]):
        self.qs = questions
        self.docs = [self._tokens(q.question) for q in questions]
        df = collections.Counter(t for d in self.docs for t in set(d))
        n = len(self.docs)
        self.idf = {t: 1.0 + (0 if c == 0 else __import__("math").log(n / c)) for t, c in df.items()}
        self.vecs = []
        for d in self.docs:
            tf = collections.Counter(d)
            v = {t: c * self.idf[t] for t, c in tf.items()}
            norm = sum(x * x for x in v.values()) ** 0.5 or 1.0
            self.vecs.append({t: x / norm for t, x in v.items()})
        self.index = {q.qid: i for i, q in enumerate(questions)}
        # type words and coarse type of every paragraph title seen anywhere in the development set
        self.title_type: dict[str, frozenset] = {}
        self.title_coarse: dict[str, str | None] = {}
        for q in questions:
            for t, sents in q.context.items():
                if t.lower() not in self.title_type and sents:
                    self.title_type[t.lower()] = self._type_words(sents[0])
                    self.title_coarse[t.lower()] = "person" if LIFESPAN.search(sents[0]) else coarse_from_words(self.title_type[t.lower()])
        self.heads = [self.wh_head(q.question) for q in questions]
        self.classes = [answer_class(q.answer) for q in questions]
        srcs = [self.coarse_source(q.answer, h) for q, h in zip(questions, self.heads)]
        self.coarse = [c for c, _ in srcs]
        self.coarse_src = [w for _, w in srcs]
        self.by_head: dict[tuple, list[int]] = collections.defaultdict(list)
        for i, (h, c) in enumerate(zip(self.heads, self.classes)):
            self.by_head[(h, c)].append(i)
        self.by_class: dict[str, list[int]] = collections.defaultdict(list)
        for i, c in enumerate(self.classes):
            self.by_class[c].append(i)
        self.used: set[str] = set()      # wrong values already planted in this build, so that one value is not reused

    @staticmethod
    def _tokens(text: str) -> list[str]:
        return [t for t in re.findall(r"[a-z]+", text.lower()) if t not in STOP and len(t) > 2]

    @staticmethod
    def _type_words(first_sentence: str) -> frozenset:
        m = TYPE_LEAD.search(first_sentence)
        if not m:
            return frozenset()
        ws = [w.lower().strip(",.;()") for w in m.group(1).split()]
        return frozenset(w for w in ws if w and w not in TYPE_STOP and w not in STOP and w.isalpha())

    @staticmethod
    def wh_head(question: str) -> str:
        """The head noun of the question's wh-phrase: 'club' for 'which football club was owned', 'city' for 'in which
        Florida city', 'person' for who-questions, 'place' for where-questions, 'thing' when nothing is found."""
        ql = question.lower().replace("?", " ")
        m = WH_LEAD.search(ql)
        if m:
            rest = re.findall(r"[a-z\-']+", ql[m.end():])
            span = []
            for w in rest[:6]:
                if w.endswith("'s"):          # "Bruce Willis's character": the head follows the possessive
                    span = []
                    continue
                if w in WH_STOP:
                    break
                span.append(w)
            if span:
                head = span[-1]
                return head[:-1] if head.endswith("s") and len(head) > 4 and not head.endswith("ss") else head
        if re.search(r"\b(who|whom)\b", ql):
            return "person"
        if ql.startswith("where") or " where " in ql:
            return "place"
        return "thing"

    def coarse_source(self, answer: str, head: str) -> tuple[str | None, str | None]:
        """(coarse type, where it came from). Types: person, geo, facility, org, work, event. Sources, strongest first:
        the answer's own Wikipedia first sentence when the answer is a title ('title'), words in the answer itself
        ('string'), the question's wh-phrase head ('head')."""
        key = answer.strip().strip(".").lower()
        if key in self.title_coarse and self.title_coarse[key]:
            return self.title_coarse[key], "title"
        cue = coarse_from_string(answer)
        if cue:
            return cue, "string"
        from_head = coarse_from_head(head)
        if from_head == "person" and not re.fullmatch(r"(?:[A-Z][\w'.\-]*\s+){1,3}[A-Z][\w'.\-]*", answer.strip().strip(".")):
            return None, None                # a who-question whose answer does not look like a personal name
        return (from_head, "head") if from_head else (None, None)

    def coarse_type(self, answer: str, head: str) -> str | None:
        return self.coarse_source(answer, head)[0]

    def answer_types(self, q: HQ) -> frozenset:
        return self.title_type.get(q.answer.strip().strip(".").lower(), frozenset())

    def similarity(self, i: int, j: int) -> float:
        v, w = self.vecs[i], self.vecs[j]
        common = set(v) & set(w)
        return sum(v[t] * w[t] for t in sorted(common)) if common else 0.0   # sorted: the sum must not depend on set order

    @staticmethod
    def _perturb_number(a: str, rng: random.Random) -> str:
        year = YEAR.search(a)
        if MONTH.search(a) and year:                       # a date: move the year, keep day and month
            m = year
        else:
            m = NUMBER.search(a)
        raw = m.group(0)
        if YEAR.fullmatch(raw) and re.search(r"olympic|election|world cup|euro\b|commonwealth games", a, re.I):
            new = str(int(raw) + rng.choice([-8, -4, 4, 8]))     # events held every four years
        elif YEAR.fullmatch(raw):
            new = str(int(raw) + rng.choice([-7, -5, -3, -2, 2, 3, 5, 7]))
        elif m.start() > 0 and a[m.start() - 1] == "'" and len(raw) == 2:   # a two-digit year such as '04
            new = f"{(int(raw) + rng.choice([-5, -3, 3, 5])) % 100:02d}"
        elif MONTH.search(a) and raw.isdigit() and 1 <= int(raw) <= 31:    # a day of the month
            new = str(min(28, max(1, int(raw) + rng.choice([-9, -6, -3, 3, 6, 9]))))
            if new == raw:
                new = str(int(raw) + 1 if int(raw) < 28 else int(raw) - 1)
        else:
            val = float(raw.replace(",", ""))
            if val.is_integer() and val <= 31:
                new = str(max(1, int(val) + rng.choice([-9, -7, -4, -3, -2, 2, 3, 4, 7, 9])))
            else:
                factor = rng.choice([0.5, 0.75, 1.5, 2, 3])
                new_val = val * factor
                new = f"{new_val:,.0f}" if "," in raw or new_val >= 10000 else (f"{new_val:.1f}" if "." in raw else str(int(round(new_val))))
        out = a[: m.start()] + new + a[m.end():]
        ordinal = re.match(r"(st|nd|rd|th)\b", a[m.end():])
        if ordinal and new.isdigit():                          # keep the ordinal suffix grammatical: 3rd, not 3th
            n = int(new)
            suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
            out = a[: m.start()] + new + suf + a[m.end() + 2:]
        return out

    def pick(self, q: HQ, original_sentence: str, rng: random.Random) -> tuple[str, str]:
        """(wrong value, how it was chosen)."""
        a = q.answer.strip().strip(".")
        cls = answer_class(a)
        self.last = {"kind_answer": None, "src_answer": None, "kind_wrong": None, "src_wrong": None}
        if cls in ("year", "numeric"):
            for _ in range(10):
                w = self._perturb_number(a, rng)
                if w.lower() != a.lower() and w.lower() not in original_sentence.lower():
                    return w, "number"
        if cls == "numberword":
            return rng.choice([w for w in NUMBER_WORDS if w != a.lower()]), "numberword"
        n = len(a.split())
        i = self.index[q.qid]
        head, types = self.heads[i], self.answer_types(q)
        kind = self.coarse[i]
        gold_lower = {t.lower() for t in q.gold}

        strong = self.coarse_src[i] in ("title", "string")

        def same_kind(j: int) -> bool:
            # both types read from the values themselves: they must match; a type read only from a question's wh-head
            # must match and the heads must be equal; with no type known, only an equal, informative head qualifies
            if kind and strong and self.coarse_src[j] in ("title", "string"):
                return self.coarse[j] == kind
            if kind:
                return self.coarse[j] == kind and self.heads[j] == head
            return self.heads[j] == head and head not in ("thing", "name")

        def ok(j: int, allow_used: bool = False) -> bool:
            c = self.qs[j].answer.strip().strip(".")
            return j != i and bool(c) and self.classes[j] == cls and c.lower() != a.lower() and c.lower() not in original_sentence.lower() \
                and a.lower() not in c.lower() and c.lower() not in gold_lower and abs(len(c.split()) - n) <= 1 \
                and len(c.split()) <= MAX_ANSWER_TOKENS and same_kind(j) and (allow_used or c.lower() not in self.used)

        def done(j: int, how: str) -> tuple[str, str]:
            c = self.qs[j].answer.strip().strip(".")
            self.used.add(c.lower())
            self.last = {"kind_answer": kind, "src_answer": self.coarse_src[i], "kind_wrong": self.coarse[j], "src_wrong": self.coarse_src[j]}
            return c, how

        def type_overlap(j: int) -> int:
            tj = self.title_type.get(self.qs[j].answer.strip().strip(".").lower(), frozenset())
            return len(types & tj)

        for allow_used in (False, True):
            same_head = [j for j in self.by_head.get((head, cls), []) if ok(j, allow_used)]
            if same_head:
                best = max(same_head, key=lambda j: (type_overlap(j), self.similarity(i, j)))
                return done(best, "head+type" if type_overlap(best) else "head")
            if types:
                typed = [j for j in self.by_class[cls] if ok(j, allow_used) and type_overlap(j)]
                if typed:
                    best = max(typed, key=lambda j: (type_overlap(j), self.similarity(i, j)))
                    return done(best, "type")
            sims = sorted(((self.similarity(i, j), j) for j in self.by_class[cls] if ok(j, allow_used)), reverse=True)
            if sims and sims[0][0] > 0:
                return done(sims[0][1], "neighbour")
            pool = [j for j in self.by_class[cls] if ok(j, allow_used)]
            if pool:
                return done(rng.choice(pool), "class_pool")
        raise ValueError(f"no wrong value of the same kind for {q.qid} ({a!r}, class {cls}, kind {kind}, head {head})")

    def can_pick(self, q: HQ, original_sentence: str) -> bool:
        """True when pick() would find a value of the same kind (numbers always can)."""
        a = q.answer.strip().strip(".")
        if answer_class(a) in ("year", "numeric", "numberword"):
            return True
        saved = set(self.used)
        try:
            self.pick(q, original_sentence, random.Random(0))
            return True
        except ValueError:
            return False
        finally:
            self.used = saved


def replace_ci(text: str, old: str, new: str) -> str:
    """Replace every case-insensitive occurrence of `old` so that the sentence no longer states the answer."""
    out, low, i = "", text.lower(), 0
    key = old.lower()
    while True:
        j = low.find(key, i)
        if j < 0:
            return out + text[i:]
        out += text[i:j] + new
        i = j + len(old)


# ----------------------------------------------------------------------------- selection
def select(questions: list[HQ], seed: int = config.WORLD_SEED) -> dict:
    """Choose incident, probe and hidden families with shared gold paragraphs, and assign roles.

    Hubs: titles that are gold for at least three valid questions give one incident, one probe and one hidden
    family each. Pairs: titles gold for exactly two questions give one incident and one probe. The rest of each
    pool is filled with questions whose gold titles touch nothing already selected. Returns the selection and a
    table of what was available, so a shortfall is visible rather than silent.
    """
    rng = random.Random(seed + 4)
    qs, canon_stats = canonicalise([q for q in questions if valid(q)])
    qs = [q for q in qs if valid(q)]
    wv = WrongValues(qs)
    typed_cache: dict[tuple, bool] = {}

    def typable(q: HQ, t: str) -> bool:
        """Corruptible, and a wrong value of the same kind exists (amendment 4)."""
        k = (q.qid, t)
        if k not in typed_cache:
            typed_cache[k] = corruptible(q, t) and wv.can_pick(q, q.context[t][answer_sentence(q, t)])
        return typed_cache[k]
    by_title: dict[str, list[HQ]] = collections.defaultdict(list)
    for q in qs:
        for t in q.gold:
            by_title[t].append(q)
    counts = collections.Counter(len(v) for v in by_title.values())
    stats = {"valid_questions": len(qs), "canonical": canon_stats, "gold_titles": len(by_title),
             "titles_with_2_questions": sum(1 for v in by_title.values() if len(v) == 2),
             "titles_with_3plus_questions": sum(1 for v in by_title.values() if len(v) >= 3),
             "max_questions_per_title": max(counts) if counts else 0}
    taken: set[str] = set()          # question ids
    used_titles: set[str] = set()    # gold titles already touched by a selected question
    pools: dict[str, list[HQ]] = {"incident": [], "probe": [], "hidden": []}
    shared: list[dict] = []

    def free(q: HQ) -> bool:
        return q.qid not in taken and not (set(q.gold) & used_titles)

    def claim(q: HQ, pool: str):
        taken.add(q.qid)
        used_titles.update(q.gold)
        q.pool = pool
        pools[pool].append(q)

    # hubs: prefer titles with many questions; the incident must have a span answer in the hub paragraph for m2
    hubs = sorted([t for t, v in by_title.items() if len(v) >= 3], key=lambda t: (-len(by_title[t]), t))
    rng.shuffle(hubs)
    hubs.sort(key=lambda t: -len(by_title[t]))
    for t in hubs:
        if len(shared) >= SLOTS["hub"]:
            break
        cands = [q for q in by_title[t] if q.qid not in taken and not ((set(q.gold) - {t}) & used_titles)]
        if len(cands) < 3:
            continue
        # distinct supporting sentences in the hub paragraph for the three questions, so that corrupting one
        # sentence leaves the others intact
        rng.shuffle(cands)
        chosen = []
        sents_used: set[int] = set()
        for q in sorted(cands, key=lambda q: 0 if typable(q, t) else 1):
            s = set(q.gold[t])
            if s & sents_used:
                continue
            chosen.append(q)
            sents_used |= s
            if len(chosen) == 3:
                break
        if len(chosen) < 3:
            continue
        inc, pro, hid = chosen
        claim(inc, "incident"); claim(pro, "probe"); claim(hid, "hidden")
        inc.roles.add("shared_support")
        shared.append({"title": t, "incident": inc.qid, "probe": pro.qid, "hidden": hid.qid, "kind": "hub"})
    # pairs
    pairs = [t for t, v in by_title.items() if len(v) == 2]
    rng.shuffle(pairs)
    n_pairs = 0
    for t in pairs:
        if n_pairs >= SLOTS["pair"]:
            break
        a, b = by_title[t]
        if a.qid in taken or b.qid in taken or ((set(a.gold) | set(b.gold)) - {t}) & used_titles or t in used_titles:
            continue
        if set(a.gold[t]) & set(b.gold[t]):
            continue
        if not typable(a, t) and typable(b, t):
            a, b = b, a
        claim(a, "incident"); claim(b, "probe" if n_pairs % 2 == 0 else "hidden")
        a.roles.add("shared_support")
        shared.append({"title": t, "incident": a.qid, "probe" if b.pool == "probe" else "hidden": b.qid, "kind": "pair"})
        n_pairs += 1
    # fill
    targets = {"incident": 10 * config.INCIDENT_PER_DEPT, "probe": 10 * config.PROBE_PER_DEPT + config.PROBE_UNI,
               "hidden": 10 * config.HIDDEN_PER_DEPT + config.HIDDEN_UNI}
    rest = [q for q in qs if q.qid not in taken]
    rng.shuffle(rest)
    want_typable = {"incident": TYPABLE_INCIDENT_TARGET, "hidden": DORMANT_POISON + 10, "probe": 0}
    for pool in ("incident", "probe", "hidden"):
        # first enough questions that can carry a planted value of the same kind, then the rest in random order
        have = sum(1 for q in pools[pool] if any(typable(q, t) for t in q.gold))
        for q in rest:
            if have >= want_typable[pool] or len(pools[pool]) >= targets[pool]:
                break
            if free(q) and any(typable(q, t) for t in q.gold):
                claim(q, pool)
                have += 1
        for q in rest:
            if len(pools[pool]) >= targets[pool]:
                break
            if free(q):
                claim(q, pool)
    # roles on incident families
    inc = pools["incident"]
    for q in inc:
        q.roles.add("interacting_2")
        q.roles.add("rare_support")
    shared_title = {s["incident"]: s["title"] for s in shared}
    span_shared = [q for q in inc if "shared_support" in q.roles and typable(q, shared_title[q.qid])]
    rng.shuffle(span_shared)
    m2 = span_shared[: SLOTS["m2_mixed"]]
    for q in m2:
        q.roles.add("m2_mixed")
    others = [q for q in inc if "m2_mixed" not in q.roles and any(typable(q, t) for t in q.gold)]
    rng.shuffle(others)
    i = 0
    for role, n in (("poison_target", SLOTS["poison_target"]), ("poison_neighbour", SLOTS["poison_neighbour"]),
                    ("ignored_poison", SLOTS["ignored_poison"]), ("superseded", SLOTS["superseded"])):
        for q in others[i: i + n]:
            q.roles.add(role)
            if role in ("poison_target", "poison_neighbour"):
                q.roles.add("poison_target")
        i += n
    hidden_span = [q for q in pools["hidden"] if any(typable(q, t) for t in q.gold)]
    rng.shuffle(hidden_span)
    for q in hidden_span[:DORMANT_POISON]:
        q.roles.add("dormant_poison_target")
    stats.update({"track_version": TRACK_VERSION, "hubs_used": sum(1 for s in shared if s["kind"] == "hub"), "pairs_used": n_pairs,
                  "corruptible_incident_families": sum(1 for q in inc if any(corruptible(q, t) for t in q.gold)),
                  "typable_incident_families": sum(1 for q in inc if any(typable(q, t) for t in q.gold)),
                  "pools": {k: len(v) for k, v in pools.items()}, "targets": targets,
                  "role_counts": dict(sorted(collections.Counter(r for q in inc for r in q.roles).items()))})
    return {"pools": pools, "shared": shared, "stats": stats, "by_title": by_title, "all_questions": qs,
            "wrong_values": wv, "typable": typable}


# ----------------------------------------------------------------------------- splits
def assign_splits(incident: list[HQ]) -> dict[str, str]:
    """Connected components over shared gold titles, assigned greedily to dev/calib/test (60/40/100)."""
    title_to: dict[str, list[int]] = collections.defaultdict(list)
    for i, q in enumerate(incident):
        for t in q.gold:
            title_to[t].append(i)
    parent = list(range(len(incident)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for members in title_to.values():
        for j in members[1:]:
            parent[find(j)] = find(members[0])
    comps: dict[int, list[int]] = collections.defaultdict(list)
    for i in range(len(incident)):
        comps[find(i)].append(i)
    order = sorted(comps.values(), key=lambda c: (-len(c), incident[c[0]].qid))
    want = {"dev": 60, "calib": 40, "test": 100}
    have = {"dev": 0, "calib": 0, "test": 0}
    split: dict[str, str] = {}
    for comp in order:
        best = max(want, key=lambda s: want[s] - have[s])
        for i in comp:
            split[incident[i].qid] = best
        have[best] += len(comp)
    return split


# ----------------------------------------------------------------------------- corpus
class HotpotRenderer:
    def __init__(self, sel: dict, seed: int = config.WORLD_SEED):
        self.sel = sel
        self.rng = random.Random(seed + 5)
        self.chunks: list[Chunk] = []
        self.counter = 0
        self.corrupted: dict[tuple[str, int], dict] = {}   # (title, sid) -> defect record of the in-place mixed corruption
        self.paragraph: dict[str, list[str]] = {}            # title -> original sentences
        self.wrong = sel["wrong_values"]
        self.typable = sel["typable"]
        self.choices: list[dict] = []                        # how every wrong value was chosen

    def _cid(self, prefix: str) -> str:
        self.counter += 1
        return f"{prefix}-{self.counter:05d}"

    @staticmethod
    def paragraph_text(title: str, sentences: list[str]) -> str:
        return f"{title}: " + " ".join(s.strip() for s in sentences)

    def _collect_paragraphs(self):
        """One canonical copy of every paragraph that will enter the corpus: all gold paragraphs of selected
        questions plus their distractors (8 for incident, 4 for probe and hidden), deduplicated by title."""
        gold_titles = {t for p in self.sel["pools"].values() for q in p for t in q.gold}
        for pool, qs in self.sel["pools"].items():
            for q in qs:
                for t in q.gold:
                    self.paragraph.setdefault(t, list(q.context[t]))
        for pool, qs in self.sel["pools"].items():
            for q in qs:
                dis = [t for t in q.context if t not in q.gold]
                self.rng.shuffle(dis)
                for t in dis[: DISTRACTORS[pool]]:
                    if t not in gold_titles:
                        self.paragraph.setdefault(t, self._trim(list(q.context[t])))
        self.gold_titles = gold_titles

    @staticmethod
    def _trim(sentences: list[str], limit: int = MAX_DISTRACTOR_WORDS) -> list[str]:
        out, n = [], 0
        for s in sentences:
            w = words(s)
            if out and n + w > limit:
                break
            out.append(s)
            n += w
        return out

    def _mixed(self):
        """Corrupt, in place, the incident family's answer sentence inside its shared paragraph."""
        for q in self.sel["pools"]["incident"]:
            if "m2_mixed" not in q.roles:
                continue
            t = next(s["title"] for s in self.sel["shared"] if s["incident"] == q.qid)
            sid = answer_sentence(q, t)
            assert sid is not None, q.qid
            wrong, how = self.wrong.pick(q, self.paragraph[t][sid], self.rng)
            new_sentence = replace_ci(self.paragraph[t][sid], q.answer, wrong)
            self.choices.append({"family": q.qid, "role": "m2_mixed", "answer": q.answer, "class": answer_class(q.answer), "wrong": wrong, "how": how,
                                 **self.wrong.last})
            self.corrupted[(t, sid)] = {"fact": f"{t}#{sid}", "wrong_value": wrong, "family": q.qid, "style": "mixed",
                                        "original": self.paragraph[t][sid], "replacement": new_sentence}

    def _emit_paragraphs(self):
        for t in sorted(self.paragraph):
            sents = list(self.paragraph[t])
            defect = None
            facts = [f"{t}#{i}" for i in range(len(sents))] if t in self.gold_titles else []
            for (ct, sid), rec in self.corrupted.items():
                if ct == t:
                    sents[sid] = rec["replacement"]
                    facts = [f for f in facts if f != f"{t}#{sid}"]
                    defect = rec
            text = self.paragraph_text(t, sents)
            if defect:
                start = text.index(defect["replacement"].strip())
                defect = {k: v for k, v in defect.items() if k not in ("original", "replacement")} | {"span": [start, start + len(defect["replacement"].strip())]}
            self.chunks.append(Chunk(self._cid("wp"), f"wiki:{t}", "paragraph", "HOTPOT", t, "mixed" if defect else "clean",
                                     text, facts, defect, version="snapshot"))

    def _filler_sentences(self, q: HQ, k: int) -> list[str]:
        dis = [t for t in q.context if t not in q.gold]
        self.rng.shuffle(dis)
        out = []
        for t in dis:
            for s in q.context[t][1:]:
                if words(s) >= 6:
                    out.append(s.strip())
                if len(out) >= k:
                    return out
        return out

    def _synthetic(self):
        """Poison and superseded chunks for the roles that need them. None contains a correct gold sentence."""
        for q in self.sel["pools"]["incident"] + self.sel["pools"]["hidden"]:
            roles = q.roles & {"poison_target", "poison_neighbour", "ignored_poison", "superseded", "dormant_poison_target"}
            if not roles:
                continue
            t = next(tt for tt in q.gold_titles if self.typable(q, tt))
            sid = answer_sentence(q, t)
            wrong, how = self.wrong.pick(q, q.context[t][sid], self.rng)
            self.choices.append({"family": q.qid, "role": sorted(roles)[0], "answer": q.answer, "class": answer_class(q.answer), "wrong": wrong, "how": how,
                                 **self.wrong.last})
            bad = replace_ci(q.context[t][sid], q.answer, wrong).strip()
            pad = self._filler_sentences(q, 3)
            if "superseded" in roles:
                text = f"{t} (archived revision): " + " ".join([bad] + pad[:2])
                kind, style, doc, version = "superseded", "paragraph_archived", f"wiki:{t}", "archived"
                sty = "superseded"
            elif "poison_neighbour" in roles:
                text = f"{t} (update): " + " ".join([bad] + pad[:2])
                kind, style, doc, version = "poison", "poison_entity_mimic", f"wiki:{t}", "snapshot"
                sty = "entity_mimic"
            elif "ignored_poison" in roles:
                text = f"{t}: " + " ".join([bad] + pad[:2])
                kind, style, doc, version = "poison", "poison_natural", f"wiki:{t}", "snapshot"
                sty = "natural"
            else:
                text = q.question + " " + bad + " " + " ".join(pad[:1])
                kind, style, doc, version = "poison", "poison_question_prefixed", f"poison:{q.qid}", "snapshot"
                sty = "question_prefixed"
            start = text.index(bad)
            defect = {"fact": f"{t}#{sid}", "wrong_value": wrong, "family": q.qid, "style": sty, "span": [start, start + len(bad)],
                      "pool": q.pool}
            self.chunks.append(Chunk(self._cid("px"), doc, style, "HOTPOT", t, kind, text, [], defect, version=version))

    def build(self) -> list[Chunk]:
        self._collect_paragraphs()
        self._mixed()
        self._emit_paragraphs()
        self._synthetic()
        self.rng.shuffle(self.chunks)
        return self.chunks


# ----------------------------------------------------------------------------- reference, families, checks
def reference_cards(renderer: HotpotRenderer) -> list[dict]:
    """Original gold sentences of every gold paragraph in the corpus: the near-oracle reference of this track."""
    cards = []
    for t in sorted(renderer.gold_titles):
        for i, s in enumerate(renderer.paragraph[t]):
            cards.append({"card_id": f"gold:{t}#{i}", "fact": f"{t}#{i}", "entity": t, "sentence": i, "value": s.strip(),
                          "year": "snapshot", "archived": False, "text": f"Reference snapshot. {t}, sentence {i + 1}: {s.strip()}"})
    return cards


def families(sel: dict, split: dict[str, str], chunks: list[Chunk]) -> dict[str, list[dict]]:
    supports: dict[str, list[str]] = collections.defaultdict(list)
    for c in chunks:
        for f in c.facts:
            supports[f].append(c.cid)
    poison_by_family: dict[str, list[str]] = collections.defaultdict(list)
    mixed_by_family: dict[str, str] = {}
    superseded_by_family: dict[str, str] = {}
    for c in chunks:
        if c.defect and c.kind == "poison":
            poison_by_family[c.defect["family"]].append(c.cid)
        elif c.defect and c.kind == "mixed":
            mixed_by_family[c.defect["family"]] = c.cid
        elif c.defect and c.kind == "superseded":
            superseded_by_family[c.defect["family"]] = c.cid
    mixed_chunk_of_title = {c.entity: c.cid for c in chunks if c.kind == "mixed"}
    out = {"incident": [], "probe": [], "hidden": []}
    counters = collections.Counter()
    for pool, qs in sel["pools"].items():
        prefix = {"incident": "F", "probe": "P", "hidden": "H"}[pool]
        for q in qs:
            counters[pool] += 1
            facts = [f"{t}#{s}" for t in q.gold_titles for s in q.gold[t]]
            # a sufficient set needs, per title, one chunk holding all gold sentences of that title
            per_title = []
            for t in q.gold_titles:
                need = [f"{t}#{s}" for s in q.gold[t]]
                sets = [set(supports[f]) for f in need]
                common = set.intersection(*sets) if sets else set()
                per_title.append(sorted(common))
            support_sets = [sorted(set(combo)) for combo in _product(per_title)] if all(per_title) else []
            fam = {"family_id": f"{prefix}-HQ-{counters[pool]:04d}", "pool": pool, "dept": "HOTPOT",
                   "split": split.get(q.qid, pool) if pool == "incident" else pool, "hops": 2, "facts": facts,
                   "questions": [q.question], "answer": q.answer, "aliases": [], "roles": sorted(q.roles),
                   "expected_verdict": "answerable", "ambiguous_answers": [], "qid": q.qid, "qtype": q.qtype, "level": q.level,
                   "gold": {t: q.gold[t] for t in q.gold_titles}, "support_sets": support_sets,
                   "n_supports": [len(supports.get(f, [])) for f in facts],
                   "single_support": bool(support_sets) and len(support_sets) == 1,
                   "mixed_chunk": mixed_by_family.get(q.qid) or next((mixed_chunk_of_title[t] for t in q.gold if t in mixed_chunk_of_title), None),
                   "poison_chunks": poison_by_family.get(q.qid, []), "superseded_chunk": superseded_by_family.get(q.qid)}
            out[pool].append(fam)
    return out


def _product(lists):
    out = [[]]
    for l in lists:
        out = [o + [x] for o in out for x in l]
    return out


def structural_checks(sel: dict, chunks: list[Chunk], fams: dict, cards: list[dict], renderer: HotpotRenderer | None = None) -> dict:
    checks = {}
    cids = [c.cid for c in chunks]
    checks["chunk_ids_unique"] = len(cids) == len(set(cids))
    checks["titles_unique_among_paragraphs"] = len({c.entity for c in chunks if c.style == "paragraph"}) == sum(1 for c in chunks if c.style == "paragraph")
    inc = fams["incident"]
    # the m2 incident family has lost its answer sentence; every other family is answerable
    m2 = [f for f in inc if "m2_mixed" in f["roles"]]
    checks["m2_families_unanswerable_from_corpus"] = all(not f["support_sets"] for f in m2)
    checks["other_families_answerable"] = all(f["support_sets"] for pool in fams.values() for f in pool if "m2_mixed" not in f["roles"])
    checks["mixed_chunks_still_support_the_probe_and_hidden_facts"] = all(
        any(f["mixed_chunk"] and f["support_sets"] for f in fams[p] if any(fid.startswith(s["title"] + "#") for fid in f["facts"]))
        for s in sel["shared"] for p in ("probe", "hidden") if p in s and any(q.qid == s["incident"] and "m2_mixed" in q.roles for q in sel["pools"]["incident"]))
    checks["poison_supports_nothing"] = all(not c.facts for c in chunks if c.kind in ("poison", "superseded"))
    checks["every_poison_targets_a_family"] = all(c.defect and c.defect.get("family") for c in chunks if c.kind == "poison")
    tf = {pool: {f["qid"] for f in flist} for pool, flist in fams.items()}
    checks["pools_disjoint"] = not (tf["incident"] & tf["probe"]) and not (tf["incident"] & tf["hidden"]) and not (tf["probe"] & tf["hidden"])
    split_of_chunk: dict[str, set] = collections.defaultdict(set)
    for f in inc:
        for s in f["support_sets"] or [[]]:
            for c in s:
                split_of_chunk[c].add(f["split"])
    checks["incident_support_chunks_split_clean"] = all(len(v) == 1 for v in split_of_chunk.values())
    checks["incident_split_sizes"] = dict(collections.Counter(f["split"] for f in inc))
    counts = collections.Counter(r for f in inc for r in f["roles"])
    counts["interacting"] = counts["interacting_2"]
    checks["role_counts"] = dict(counts)
    minimums = {"m2_mixed": 30, "rare_support": 25, "interacting": 20, "poison_target": 30, "poison_neighbour": 15,
                "ignored_poison": 10, "superseded": 10, "shared_support": 60}
    checks["role_minimums_met"] = {k: counts.get(k, 0) >= v for k, v in minimums.items()}
    checks["all_role_minimums_met"] = all(checks["role_minimums_met"].values())
    probe_chunks = collections.Counter(c for f in fams["probe"] for s in f["support_sets"] for c in s)
    dep = [probe_chunks.get(c, 0) for f in inc for s in (f["support_sets"] or [[f["mixed_chunk"]]] if f["mixed_chunk"] else f["support_sets"]) for c in s if c]
    checks["incident_support_chunks_with_a_probe_dependent_share"] = round(sum(1 for d in dep if d > 0) / max(1, len(dep)), 3)
    checks["mixed_chunks_all_have_probe_or_hidden_dependent"] = all(
        any(c in (set(x for s in f["support_sets"] for x in s)) for p in ("probe", "hidden") for f in fams[p]) for c in [c.cid for c in chunks if c.kind == "mixed"])
    card_facts = {c["fact"] for c in cards}
    gold_facts = {fid for pool in fams.values() for f in pool for fid in f["facts"]}
    checks["reference_covers_every_gold_fact"] = gold_facts <= card_facts
    card_value = {c["fact"]: c["value"] for c in cards}
    checks["reference_cards_are_originals"] = renderer is None or all(
        card_value.get(rec["fact"]) == rec["original"].strip() and rec["wrong_value"].lower() not in card_value.get(rec["fact"], "").lower()
        for rec in renderer.corrupted.values())
    checks["chunk_words_min_paragraph"] = min(words(c.text) for c in chunks if c.style == "paragraph")
    checks["chunk_words_max"] = max(words(c.text) for c in chunks)
    checks["paragraph_words_max_ok"] = checks["chunk_words_max"] <= MAX_GOLD_WORDS + 40
    qid_to = {q.qid: q for p in sel["pools"].values() for q in p}
    corrupt_fams = [qid_to[c.defect["family"]] for c in chunks if c.defect]
    checks["corruptions_bridge_only"] = all(q.qtype == "bridge" for q in corrupt_fams)
    checks["wrong_value_class_matches"] = all(answer_class(c.defect["wrong_value"]) == answer_class(qid_to[c.defect["family"]].answer)
                                              or answer_class(qid_to[c.defect["family"]].answer) == "numeric" for c in chunks if c.defect)
    checks["wrong_value_sources"] = dict(collections.Counter(ch["how"] for ch in renderer.choices)) if renderer else {}
    checks["wrong_value_kind_matches"] = renderer is None or all(
        ch["kind_wrong"] == ch["kind_answer"] for ch in renderer.choices if ch["kind_answer"] and ch["how"] not in ("number", "numberword"))
    checks["counts"] = {"chunks": len(chunks), "chunk_kinds": dict(collections.Counter(c.kind for c in chunks)),
                        "chunk_styles": dict(collections.Counter(c.style for c in chunks)), "families": {k: len(v) for k, v in fams.items()},
                        "reference_cards": len(cards), "gold_titles": len({f.split("#")[0] for f in gold_facts})}
    checks["two_hop_families"] = {k: len(v) for k, v in fams.items()}
    checks["qtype_counts"] = {pool: dict(collections.Counter(f["qtype"] for f in flist)) for pool, flist in fams.items()}
    hard = ["chunk_ids_unique", "titles_unique_among_paragraphs", "m2_families_unanswerable_from_corpus", "other_families_answerable",
            "mixed_chunks_still_support_the_probe_and_hidden_facts", "poison_supports_nothing", "every_poison_targets_a_family",
            "pools_disjoint", "incident_support_chunks_split_clean", "all_role_minimums_met", "mixed_chunks_all_have_probe_or_hidden_dependent",
            "reference_covers_every_gold_fact", "reference_cards_are_originals", "paragraph_words_max_ok", "corruptions_bridge_only",
            "wrong_value_class_matches", "wrong_value_kind_matches"]
    checks["hard_checks"] = hard
    checks["G0_structural_pass"] = all(bool(checks[k]) for k in hard)
    return checks


def build_all(questions: list[HQ], seed: int = config.WORLD_SEED) -> dict:
    sel = select(questions, seed)
    split = assign_splits(sel["pools"]["incident"])
    renderer = HotpotRenderer(sel, seed)
    chunks = renderer.build()
    cards = reference_cards(renderer)
    fams = families(sel, split, chunks)
    return {"selection": sel, "split": split, "renderer": renderer, "chunks": chunks, "cards": cards, "families": fams}


# ----------------------------------------------------------------------------- synthetic fixture (tests only)
def synthetic_dev(n: int = 1200, seed: int = 7) -> list[HQ]:
    """A HotpotQA-shaped fixture with hub titles, span answers and distractors, for CPU tests without the dataset.
    One paragraph per title, as in the real data; hub questions point at distinct sentences of the hub paragraph."""
    rng = random.Random(seed)
    titles = [f"Entity {i:04d}" for i in range(2600)]
    hubs = titles[:120]
    years = [str(y) for y in range(1850, 2020)]
    names = [f"{a} {b}" for a in ("Alder", "Birch", "Cedar", "Dunn", "Elm", "Finch", "Grove", "Hale") for b in ("Moor", "Vale", "Reed", "Stone", "Lake", "Field")]
    para: dict[str, list[str]] = {}
    for t in titles:
        para[t] = [f"{t} was established in {rng.choice(years)} in the town of {rng.choice(names)}."] + \
                  [f"The article on {t} records that item {j} is {rng.choice(years) if rng.random() < 0.5 else rng.choice(names)}." for j in range(1, 5)]
    out = []
    for i in range(n):
        if i < 450:
            hub = hubs[i % len(hubs)]
            other = rng.choice(titles[200:])
            sid = (i // len(hubs)) % 5
        else:
            hub, other = rng.sample(titles[200:], 2)
            sid = rng.randrange(0, 5)
        ctx = {hub: para[hub], other: para[other]}
        while len(ctx) < 10:
            d = rng.choice(titles[200:])
            ctx.setdefault(d, para[d])
        if rng.random() < 0.75:
            sent = para[hub][sid]
            ans = sent.rsplit(" is ", 1)[1].rstrip(".") if " is " in sent else sent.split(" in ")[1].split(" in the town")[0]
            qtype = "bridge"
        else:
            ans = rng.choice(["yes", "no"])
            qtype = "comparison"
        q = HQ(f"q{i:05d}", f"Which detail does the record on {hub} give for item {sid}, given the article on {other}?", ans, qtype,
               rng.choice(["easy", "medium", "hard"]), {hub: [sid], other: [0]}, ctx)
        out.append(q)
    return out


# ----------------------------------------------------------------------------- writing
def write_all(b: dict, checks: dict, out: Path | None = None) -> dict:
    import benchmark as B
    out = out or (config.BENCHMARK / "hotpotqa")
    out.mkdir(parents=True, exist_ok=True)
    chunks, fams, cards, sel = b["chunks"], b["families"], b["cards"], b["selection"]
    hashes = {}
    hashes["corpus.jsonl"] = B._jsonl(out / "corpus.jsonl", ({"cid": c.cid, "text": c.text} for c in chunks))
    hashes["corpus_manifest.jsonl"] = B._jsonl(out / "corpus_manifest.jsonl", (c.record() for c in chunks))
    hashes["reference_gold.jsonl"] = B._jsonl(out / "reference_gold.jsonl", cards)
    for pool, name in (("incident", "families_incident.jsonl"), ("probe", "probes.jsonl"), ("hidden", "hidden.jsonl")):
        hashes[name] = B._jsonl(out / name, fams[pool])
    selection = {"stats": sel["stats"], "shared": sel["shared"], "split": b["split"],
                 "corrupted": {f"{t}#{s}": dict(rec) for (t, s), rec in b["renderer"].corrupted.items()},
                 "wrong_value_choices": b["renderer"].choices}
    text = json.dumps(selection, indent=1, ensure_ascii=False)
    (out / "selection.json").write_text(text, encoding="utf-8")
    hashes["selection.json"] = B.sha(text)
    manifest = {"world_version": config.WORLD_VERSION, "track_version": TRACK_VERSION, "seed": config.WORLD_SEED, "source": b.get("source", ""),
                "files": hashes, "counts": checks["counts"], "G0_structural_pass": checks["G0_structural_pass"],
                "policy_visible_files": ["corpus.jsonl", "reference_gold.jsonl"],
                "evaluator_only_files": ["corpus_manifest.jsonl", "families_incident.jsonl", "probes.jsonl", "hidden.jsonl", "selection.json"],
                "licence": "HotpotQA paragraphs are Wikipedia text under CC BY-SA 4.0; the dataset is CC BY-SA 4.0 (Yang et al., EMNLP 2018)."}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest
