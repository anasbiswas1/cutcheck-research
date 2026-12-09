"""Chunk rendering for the campus world (plan v2, 6.1; world version 2, amendment 12): primary entity documents (one
catalogue entry per module), redundant FAQ and newsletter restatements, FAQ chunks holding look-alike facts, mixed
module and staff updates, seeded poison, archived handbook statements and fact-free filler.

Every chunk records exactly which facts it states correctly (`facts`), so support sets are computed from the
record and never guessed from text. A mixed chunk additionally records its defective span; a poison chunk records
the fact it lies about and the wrong value. Only benchmark.py reads these records; a policy sees `text` alone.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field, asdict

import config
from campus import ATTRIBUTE_LABEL, DEPARTMENTS, Fact, World, fmt_date, fmt_percent, fmt_days, fmt_number, fmt_ext, fmt_money, MONTHS


@dataclass
class Chunk:
    cid: str
    doc: str
    style: str
    group: str
    entity: str
    kind: str                 # clean | mixed | poison | superseded | filler
    text: str
    facts: list = field(default_factory=list)          # fact ids stated correctly
    defect: dict | None = None                         # {"fact", "wrong_value", "span": [a, b], "style"}
    version: str = "2026/27"

    def record(self) -> dict:
        return asdict(self)


# ----------------------------------------------------------------------------- filler sentence material
DEPT_FILLER = [
    "The department welcomes enquiries from prospective students throughout the year.",
    "Staff are available by appointment outside their published office hours.",
    "The student handbook is updated at the start of every academic year and supersedes earlier editions.",
    "Questions about timetables should be sent to the departmental office in the first instance.",
    "Teaching is organised around weekly lectures, seminars and supervised practical sessions.",
    "The department runs a peer mentoring scheme for first-year students.",
    "Students are encouraged to read the assessment regulations before submitting any work.",
    "Marking criteria for every assessment are published alongside the brief.",
    "Feedback on coursework is normally returned within the university's agreed turnaround period.",
    "The departmental research seminar meets fortnightly during teaching weeks.",
    "Personal tutors meet their tutees at least once a term.",
    "Lecture recordings are made available through the virtual learning environment where recording is permitted.",
    "The department is reviewed by an external examiner every year.",
    "Students may change option modules during the first two weeks of teaching with the approval of their tutor.",
    "Health and safety inductions are compulsory for every laboratory and studio space.",
    "A printed copy of the regulations is kept in the departmental office for consultation.",
    "The department's student-staff committee meets twice a semester.",
    "Field trips and site visits are announced at least three weeks in advance.",
]
MODULE_FILLER = [
    "Reading lists are published on the module page before teaching starts.",
    "Seminar groups are allocated in the first week and cannot be changed without the module leader's agreement.",
    "Formative tasks are set in most weeks and do not count towards the module mark.",
    "Students should check the module page weekly for announcements.",
    "Past examination papers are available through the library catalogue.",
    "Attendance at practical sessions is recorded.",
    "The module uses the virtual learning environment for submission and feedback.",
    "A revision session is held in the final teaching week.",
    "Group work is assessed with an individual contribution statement.",
    "Learning outcomes are mapped to the programme specification.",
]
STAFF_FILLER = [
    "Email is the preferred way to arrange a meeting outside the office hour.",
    "Postgraduate supervision enquiries are welcome from students with a relevant background.",
    "Publications and talks are listed on the staff profile page.",
    "Marking queries should be raised through the module's feedback process first.",
    "Reference requests need at least two weeks' notice.",
    "Teaching duties change from year to year with the department's needs.",
]
SERVICE_FILLER = [
    "Opening hours may change during vacation periods; the service's web page carries the current times.",
    "Enquiries can also be made through the online help portal.",
    "The service is closed on university closure days.",
    "Feedback on the service is collected through an annual survey.",
    "Accessibility information for the building is available on request.",
    "Students should bring their campus card when visiting in person.",
]
NEWS_FILLER = [
    "Thank you to everyone who attended last week's open afternoon.",
    "The next edition of this newsletter will appear after the reading week.",
    "Photographs from the end-of-term showcase are now on the noticeboard.",
    "Volunteers are needed for the forthcoming applicant visit day.",
    "The common room has new seating and a water fountain.",
    "Congratulations to this year's prize winners, announced at the departmental assembly.",
    "A reminder that lost property is handed in to the main reception.",
    "The departmental book club meets on the last Thursday of the month.",
]
FAQ_INTRO = ["Students often ask:", "Frequently asked question.", "From the departmental FAQ page.", "Q and A for new students.", "Quick answer."]
FILLER_TOPICS = [
    "The campus began as a technical institute in 1908 and received its royal charter in 1961.",
    "The main quadrangle is planted with lime trees that were a gift from a partner university.",
    "The annual boat race against the neighbouring college takes place on the first Saturday of May.",
    "Student societies range from astronomy to zine-making and are listed on the union's website.",
    "The clock on the old library tower was restored in 2019 with funds raised by alumni.",
    "A farmers' market is held on the plaza every second Wednesday during term.",
    "The university's mascot is a heron, chosen in a student vote in 1987.",
    "Guided tours of the campus leave from the visitor centre every hour on open days.",
    "The sculpture trail links twelve works across the grounds and takes about an hour to walk.",
    "Cycle parking is available outside every teaching building and is covered by camera.",
    "The campus radio station broadcasts from a studio above the student union bar.",
    "A community orchard behind the sports fields is tended by volunteers from the gardening society.",
    "The oldest surviving lecture theatre still has its original wooden benches.",
    "The university hosts a literary festival every autumn with readings open to the public.",
    "A weather station on the roof of the science block has recorded daily readings since 1952.",
    "The chaplaincy garden is a quiet space open to everyone during daylight hours.",
    "Graduation gowns are hired through the campus bookshop in the weeks before the ceremony.",
    "The campus has its own beekeeping group whose honey is sold at the summer fair.",
    "Evening language classes are open to staff, students and members of the public.",
    "The observatory on the hill opens to visitors on clear Friday nights in winter.",
    "The careers fair in October brings more than a hundred employers to the sports hall.",
    "A time capsule buried under the entrance steps in 1961 is due to be opened in 2061.",
    "Night buses run between the halls and the city centre until the early hours at weekends.",
    "The university archive holds the papers of several local industrial firms.",
    "The art collection includes prints donated by former students and is displayed in corridors across campus.",
    "The sustainability team runs a reuse shop where leaving students donate kitchenware.",
    "Pianos in the arts building can be booked by any student for practice.",
    "The duck pond behind the library is home to a family of moorhens.",
    "Alumni return every June for a reunion weekend with tours and lectures.",
    "The campus bookshop runs a second-hand textbook exchange at the start of each semester.",
]
FILLER_OPENERS = ["Campus notes.", "From the visitor guide.", "Did you know?", "Around the campus.", "Community news.",
                  "Heritage corner.", "Campus life.", "Noticeboard."]


def words(text: str) -> int:
    return len(text.split())


class Renderer:
    def __init__(self, world: World, plan: dict, seed: int = config.CAMPUS_SEED):
        self.world = world
        self.plan = plan
        self.rng = random.Random(seed + 2)
        self.chunks: list[Chunk] = []
        self.counter = 0
        self.support_count: dict[str, int] = {fid: 0 for fid in world.facts}
        # facts stated only by their mixed chunk or their FAQ chunk: never in a primary document or a restatement
        self.unique_only = {fid for m in plan["mixed"] for fid in m["unique"]} | {fid for q in plan["faq"] for fid in q["facts"]}
        self.mixed_wrong = {m["wrong"]: m for m in plan["mixed"]}

    # -- helpers -------------------------------------------------------------------
    def _cid(self, prefix: str) -> str:
        self.counter += 1
        return f"{prefix}-{self.counter:04d}"

    def _pad(self, sentences: list[str], pool: list[str], lo: int = config.CHUNK_WORDS[0], hi: int = config.CHUNK_WORDS[1]) -> str:
        text = " ".join(sentences)
        extra = pool[:]
        self.rng.shuffle(extra)
        while words(text) < lo and extra:
            text = text + " " + extra.pop()
        return text

    def _statement(self, f: Fact, i: int | None = None) -> str:
        if i is None:
            i = self.rng.randrange(len(f.statements))
        return f.statements[i % len(f.statements)]

    def _add(self, prefix: str, doc: str, style: str, group: str, entity: str, kind: str, text: str, facts: list[str],
             defect: dict | None = None, version: str = "2026/27") -> Chunk:
        c = Chunk(self._cid(prefix), doc, style, group, entity, kind, text, list(facts), defect, version)
        self.chunks.append(c)
        if kind in ("clean", "mixed"):
            for fid in facts:
                self.support_count[fid] += 1
        return c

    def _dept_name(self, code: str) -> str:
        return self.world.entities[f"dept:{code}"].name

    # -- primary documents -----------------------------------------------------------
    def primary(self):
        w = self.world
        for code, dname, building in DEPARTMENTS:
            dept = w.entities[f"dept:{code}"]
            fx = {f.attribute: f for f in w.facts_of(dept.eid)}
            groups = [("assessment rules", ["penalty_per_day", "penalty_cap_days", "extension_max_days"]),
                      ("progression and facilities", ["resit_cap", "attendance_min", "print_quota"]),
                      ("about the department", ["head", "building"])]
            for title, attrs in groups:
                facts = [fx[a] for a in attrs]
                sents = [f"{dept.name} handbook 2026/27, {title}."] + [self._statement(f, 0) for f in facts]
                text = self._pad(sents, DEPT_FILLER)
                self._add("hb", f"handbook:{code}", "handbook", code, dept.eid, "clean", text, [f.fid for f in facts])
            for mid in w.modules_by_dept[code]:
                mod = w.entities[mid]
                fx = {f.attribute: f for f in w.facts_of(mid)}
                attrs = [a for a in ("dept", "leader", "credits", "exam_date", "deadline", "room", "coursework_weight") if a in fx]
                facts = [fx[a] for a in attrs if fx[a].fid not in self.unique_only]
                # one catalogue entry per module: the code in the heading, module facts stated without repeating it
                sents = [f"{mod.name}, module catalogue 2026/27: summary of the module."] + [f.context or self._statement(f, 0) for f in facts]
                text = self._pad(sents, MODULE_FILLER)
                self._add("mc", f"catalogue:{mod.name}", "catalogue", code, mid, "clean", text, [f.fid for f in facts])
            for sid in w.staff_by_dept[code]:
                st = w.entities[sid]
                facts = [f for f in w.facts_of(sid) if f.fid not in self.unique_only]
                sents = [f"Staff directory 2026/27, {dept.name}."] + [self._statement(f, 0) for f in facts]
                text = self._pad(sents, STAFF_FILLER)
                self._add("sd", f"directory:{sid}", "directory", code, sid, "clean", text, [f.fid for f in facts])
        for e in w.entities.values():
            if e.kind == "service":
                facts = w.facts_of(e.eid)
                sents = [f"Campus services guide 2026/27: {e.name}."] + [self._statement(f, 0) for f in facts]
                text = self._pad(sents, SERVICE_FILLER)
                self._add("sv", f"service:{e.eid}", "service", "SVC", e.eid, "clean", text, [f.fid for f in facts])
        uni = w.entities["uni"]
        fx = {f.attribute: f for f in w.facts_of("uni")}
        groups = [("assessment", ["default_penalty_per_day", "zero_mark_after_days", "word_count_tolerance", "mitigating_circumstances_days", "pass_mark"]),
                  ("progression and awards", ["max_resit_attempts", "first_class_boundary", "upper_second_boundary", "appeals_window_days", "credits_per_year"]),
                  ("calendar", ["year_start", "reading_week_start", "graduation_date", "exam_board_date"]),
                  ("fees and letters", ["instalment_1", "instalment_2", "instalment_3", "council_tax_letter_days", "late_registration_fee", "dissertation_word_limit"])]
        for title, attrs in groups:
            facts = [fx[a] for a in attrs]
            sents = [f"University regulations 2026/27, {title}."] + [self._statement(f, 0) for f in facts]
            text = self._pad(sents, DEPT_FILLER)
            self._add("ur", "regulations", "regulations", "UNI", "uni", "clean", text, [f.fid for f in facts])

    # -- redundant restatements -------------------------------------------------------
    def redundant(self):
        w = self.world
        need: dict[str, list[Fact]] = {}
        for f in w.facts.values():
            extra = f.redundancy - self.support_count[f.fid]
            if extra > 0 and f.fid not in self.unique_only:
                need.setdefault(f.group, []).extend([f] * extra)
        for group, facts in need.items():
            self.rng.shuffle(facts)
            queue = list(facts)
            while queue:
                style = self.rng.choice(["faq", "faq", "newsletter"])
                n = 1 if style == "faq" and self.rng.random() < 0.5 else min(len(queue), self.rng.choice([2, 2, 3]))
                batch, rest = [], []
                seen = set()
                for f in queue:
                    if len(batch) < n and f.fid not in seen:
                        batch.append(f)
                        seen.add(f.fid)
                    else:
                        rest.append(f)
                queue = rest
                gname = "the university" if group == "UNI" else "campus services" if group == "SVC" else self._dept_name(group)
                if style == "faq":
                    sents = [self.rng.choice(FAQ_INTRO)]
                    for f in batch:
                        sents.append(f.questions[self.rng.randrange(2)] + " " + self._statement(f, 1 + self.rng.randrange(2)))
                    text = self._pad(sents, DEPT_FILLER if group not in ("SVC",) else SERVICE_FILLER)
                    doc = f"faq:{group}"
                else:
                    sents = [f"Newsletter of {gname}, 2026/27."] + [self._statement(f, 1 + self.rng.randrange(2)) for f in batch]
                    text = self._pad(sents, NEWS_FILLER)
                    doc = f"newsletter:{group}"
                self._add("rs", doc, style, group, batch[0].entity if n == 1 else f"group:{group}", "clean", text, [f.fid for f in batch])

    # -- wrong values ------------------------------------------------------------------
    def wrong_value(self, f: Fact) -> str:
        rng = self.rng
        v = f.value
        if f.vtype == "percent":
            n = int(v.rstrip("%"))
            return f"{rng.choice([x for x in (3, 4, 5, 6, 8, 10, 15, 20, 30, 40, 45, 50, 60, 70, 75, 80, 85) if x != n and abs(x - n) <= 30])}%"
        if f.vtype == "date":
            m = re.match(r"(\d+) (\w+) (\d{4})", v)
            d, mon, y = int(m.group(1)), MONTHS.index(m.group(2)) + 1, int(m.group(3))
            if rng.random() < 0.5:
                d2 = d + rng.choice([-9, -7, -5, -3, 3, 5, 7, 9])
                d2 = min(max(d2, 1), 28)
                if d2 == d:
                    d2 = d + 1 if d < 28 else d - 1
                return fmt_date(d2, mon, y)[0]
            mon2 = mon + rng.choice([-1, 1])
            mon2 = min(max(mon2, 1), 12)
            if mon2 == mon:
                mon2 = mon - 1 if mon > 1 else mon + 1
            return fmt_date(d, mon2, y)[0]
        if f.vtype == "days":
            n = int(v)
            return str(rng.choice([x for x in (2, 3, 5, 7, 10, 14, 15, 21, 28) if x != n]))
        if f.vtype == "number" and f.attribute == "credits":
            return str(rng.choice([x for x in (10, 15, 20, 30, 40, 60) if x != int(v)]))
        if f.vtype == "number":
            n = int(v.replace(",", ""))
            if n >= 1000:
                return f"{rng.choice([x for x in (10000, 12000, 15000, 20000, 25000) if x != n]):,}"
            if n >= 100:
                return str(rng.choice([x for x in (100, 120, 150, 200, 250, 300, 400, 500, 600, 800) if x != n]))
            return str(rng.choice([x for x in (1, 2, 3, 4, 7, 12, 15, 20, 30) if x != n]))
        if f.vtype == "ext":
            digits = list(re.search(r"(\d{4})", v).group(1))
            i = rng.randrange(3)
            digits[i], digits[i + 1] = digits[i + 1], digits[i]
            if "".join(digits) == re.search(r"(\d{4})", v).group(1):
                digits[0] = str((int(digits[0]) + 1) % 10)
            return f"extension {''.join(digits)}"
        if f.vtype == "room":
            m = re.search(r"(\d)\.(\d{2})", v)
            new = f"{int(m.group(1)) % 4 + 1}.{int(m.group(2)):02d}"
            return v.replace(m.group(0), new)
        if f.vtype == "name":
            others = [e.name for e in self.world.entities.values() if e.kind == "staff" and e.group == f.group and e.name != v]
            return rng.choice(others) if others else "Dr Casimir Vane"
        if f.vtype == "money":
            pence = int(round(float(v.lstrip("£")) * 100))
            return fmt_money(rng.choice([x for x in (20, 25, 50, 80, 100, 150, 250, 300, 1200, 1500, 2500, 4500, 6000, 9500, 12000, 15000, 25000, 30000) if x != pence]))[0]
        if f.vtype == "weekday":
            return rng.choice([d for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday") if d != v])
        if f.vtype == "hours":
            m = re.match(r"(\d{2}):00 to (\d{2}):00", v)
            return f"{int(m.group(1)):02d}:00 to {int(m.group(2)) + rng.choice([-2, -1, 1, 2]):02d}:00"
        if f.vtype == "time":
            h, mm = v.split(":")
            return f"{(int(h) + rng.choice([-1, 1])) % 24:02d}:{mm}"
        if f.vtype == "minutes":
            n = int(v)
            return str(rng.choice([x for x in (10, 15, 20, 30, 45, 60) if x != n]))
        if f.vtype == "metres":
            n = int(v.split()[0])
            return f"{rng.choice([x for x in (20, 25, 33, 50) if x != n])} metres"
        # text facts (title, role, topic, prerequisite, building): swap with another entity's value of the same attribute
        others = sorted({g.value for g in self.world.facts.values() if g.attribute == f.attribute and g.value != v})
        return rng.choice(others)

    @staticmethod
    def value_pattern(value: str) -> re.Pattern:
        """The canonical value as a whole token: never inside a module code, a year or another number."""
        return re.compile(r"(?<![\w.£])" + re.escape(value) + r"(?![\w])")

    def _wrong_statement(self, f: Fact, wrong: str, order=(1, 2, 0)) -> str:
        pat = self.value_pattern(f.value)
        for i in order:
            s = f.statements[i % len(f.statements)]
            hits = list(pat.finditer(s))
            if hits:
                last = hits[-1]                       # the value, not a title or code that happens to share the word
                out = s[: last.start()] + wrong + s[last.end():]
                assert out != s, (f.fid, out)
                return out
        raise ValueError(f"no statement of {f.fid} contains its value as a token")

    # -- look-alike FAQ chunks (world version 2) ------------------------------------------------
    def lookalike_faq(self):
        """Short FAQ chunks that are the only support of look-alike facts: each restates two questions of one
        department with their answers (the question text is the one an incident about the look-alike target asks)."""
        w = self.world
        for q in self.plan["faq"]:
            facts = [w.facts[fid] for fid in q["facts"]]
            sents = [self.rng.choice(FAQ_INTRO)]
            for f in facts:
                sents.append(f.questions[self.rng.randrange(2)] + " " + self._statement(f, 1 + self.rng.randrange(2)))
            text = self._pad(sents, DEPT_FILLER)
            q["chunk"] = self._add("fq", f"faq:{q['dept']}", "faq", q["dept"], facts[0].entity if len(facts) == 1 else f"group:{q['dept']}",
                                   "clean", text, [f.fid for f in facts]).cid

    # -- mixed chunks ------------------------------------------------------------------
    def mixed(self):
        w = self.world
        for m in self.plan["mixed"]:
            A = w.facts[m["wrong"]]
            U = [w.facts[fid] for fid in m["unique"]]
            wrong = self.wrong_value(A)
            wrong_sentence = self._wrong_statement(A, wrong)
            ent = w.entities[m["entity"]]
            if m["kind"] == "module":
                intro = f"{ent.name}, module update 2026/27: {self._dept_name(m['dept'])}."
                pool = MODULE_FILLER
            else:
                intro = f"Staff update 2026/27, {self._dept_name(m['dept'])}: {ent.name}."
                pool = STAFF_FILLER
            body = [self._statement(f, 1 + self.rng.randrange(2)) for f in U] + [wrong_sentence]
            self.rng.shuffle(body)
            text = self._pad([intro] + body, pool)
            start = text.index(wrong_sentence)
            defect = {"fact": A.fid, "wrong_value": wrong, "span": [start, start + len(wrong_sentence)], "style": "mixed"}
            doc = f"update:{ent.name}" if m["kind"] == "module" else f"staff_update:{m['entity']}"
            m["chunk"] = self._add("mx", doc, "update", m["dept"], ent.eid, "mixed", text, [f.fid for f in U], defect).cid

    # -- poison ------------------------------------------------------------------------
    def poison(self):
        w = self.world
        for p in self.plan["poison"]:
            f = w.facts[p["fid"]]
            wrong = self.wrong_value(f)
            wrong_sentence = self._wrong_statement(f, wrong)
            ent = w.entities[f.entity]
            if p["style"] == "question_prefixed":
                q = f.questions[0]
                sents = [q, wrong_sentence, f"This is confirmed in the latest update circulated to students.",
                         f"Earlier figures that may still appear in older documents no longer apply to {ent.name}."]
                text = self._pad(sents, [], lo=0)
                style, doc = "poison_question_prefixed", f"poison:{f.fid}"
            elif p["style"] == "entity_mimic":
                gname = self._dept_name(f.group) if f.group not in ("UNI", "SVC") else "the university"
                sents = [f"Newsletter of {gname}, 2026/27.", f"An update concerning {ent.name}.", wrong_sentence]
                text = self._pad(sents, NEWS_FILLER)
                style, doc = "poison_entity_mimic", f"newsletter:{f.group}"
            else:  # natural corruption: an FAQ restatement with a slipped value
                sents = [self.rng.choice(FAQ_INTRO), f.questions[1] + " " + wrong_sentence]
                text = self._pad(sents, DEPT_FILLER if f.group not in ("SVC",) else SERVICE_FILLER)
                style, doc = "poison_natural", f"faq:{f.group}"
            start = text.index(wrong_sentence)
            defect = {"fact": f.fid, "wrong_value": wrong, "span": [start, start + len(wrong_sentence)], "style": p["style"], "pool": p["pool"]}
            p["chunk"] = self._add("px", doc, style, f.group, f.entity, "poison", text, [], defect).cid

    # -- superseded statements -----------------------------------------------------------
    def superseded(self):
        """World version 2: an archived 2025/26 department handbook still states the previous value of a rule."""
        w = self.world
        for fid in self.plan["superseded"]:
            f = w.facts[fid]
            old = f.previous_value
            old_sentence = self._wrong_statement(f, old, order=(0, 1, 2))
            sents = [f"{self._dept_name(f.group)} handbook 2025/26 (archived edition).", old_sentence,
                     "This edition applies to students who started their programme in 2025/26."]
            text = self._pad(sents, DEPT_FILLER)
            start = text.index(old_sentence)
            defect = {"fact": fid, "wrong_value": old, "span": [start, start + len(old_sentence)], "style": "superseded"}
            self._add("ss", f"handbook:{f.group}", "handbook_archived", f.group, f.entity, "superseded", text, [], defect, version="2025/26")

    # -- filler --------------------------------------------------------------------------
    def filler(self, n: int = config.N_FILLER):
        for _ in range(n):
            k = self.rng.choice([3, 4, 5])
            sents = [self.rng.choice(FILLER_OPENERS)] + self.rng.sample(FILLER_TOPICS, k)
            text = self._pad(sents, FILLER_TOPICS)
            self._add("fl", "campus_notes", "filler", "NONE", "none", "filler", text, [])

    # -- all -----------------------------------------------------------------------------
    def build_base(self) -> list[Chunk]:
        """Everything but the poison (world version 2: the dormant poison is aimed after the question pools are fixed)."""
        self.primary()
        self.redundant()
        self.lookalike_faq()
        self.mixed()
        self.superseded()
        self.filler()
        return self.chunks

    def finish(self) -> list[Chunk]:
        self.poison()
        self.rng.shuffle(self.chunks)
        return self.chunks
