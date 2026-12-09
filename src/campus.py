"""The campus world (plan v2, Section 6.1): a fictional university rendered from a structured truth table.

Everything here is deterministic in the seed (world version 2: config.CAMPUS_SEED). The truth table is a list of
atomic facts, each with a canonical answer, accepted answer variants, several ways of stating it in prose (and, for
module facts in a catalogue entry, one way without the module code), and two question paraphrases. `assign_roles`
then gives selected facts the roles the benchmark needs (plan v2, 6.2; world version 2, design log amendment 12):
look-alike targets and their look-alike FAQ facts, facts a mixed chunk lies about and the facts held only by that
mixed chunk, facts with a stale reference card, superseded, poison, ambiguous and interacting facts. render.py turns
facts into chunks, reference.py into reference cards, questions.py into question families. No module outside
benchmark.py and the evaluator reads the truth table; policies see chunks and reference cards only.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

import config

# ----------------------------------------------------------------------------- name material
DEPARTMENTS = [
    ("MR", "Marine Robotics", "Harbourside Building"),
    ("CL", "Climate Informatics", "Meridian House"),
    ("HA", "Heritage Archaeology", "Ravelin Hall"),
    ("QF", "Quantitative Finance", "Ledger Court"),
    ("BI", "Bioinformatics", "Linnaeus Wing"),
    ("UD", "Urban Design", "Foundry Studios"),
    ("LX", "Linguistics", "Babel Tower"),
    ("PH", "Photonics", "Prism Laboratories"),
    ("SP", "Sport Science", "Arena Pavilion"),
    ("CW", "Creative Writing", "Quill Annexe"),
]
MODULE_WORDS = {
    "MR": ["Underwater Navigation", "Autonomous Vessels", "Sonar Signal Processing", "Marine Sensor Networks",
           "Tidal Energy Robotics", "Hull Inspection Systems", "Subsea Manipulators", "Ocean Data Pipelines"],
    "CL": ["Climate Model Downscaling", "Carbon Accounting Systems", "Atmospheric Data Assimilation",
           "Flood Risk Analytics", "Satellite Time Series", "Energy Demand Forecasting", "Weather Ensembles",
           "Soil Moisture Informatics"],
    "HA": ["Field Survey Methods", "Ceramic Typology", "Digital Site Recording", "Maritime Heritage",
           "Osteoarchaeology", "Landscape Archaeology", "Conservation Science", "Museum Interpretation"],
    "QF": ["Derivative Pricing", "Portfolio Risk", "Market Microstructure", "Stochastic Calculus",
           "Credit Modelling", "Algorithmic Trading Systems", "Financial Econometrics", "Fixed Income Analytics"],
    "BI": ["Genome Assembly", "Protein Structure Prediction", "Single-Cell Analytics", "Phylogenetics",
           "Clinical Data Integration", "Metagenomics", "Systems Biology", "Biostatistics"],
    "UD": ["Transit-Oriented Design", "Public Space Studio", "Housing Typologies", "Urban Microclimates",
           "Participatory Planning", "Street Network Analysis", "Regeneration Practice", "Landscape Urbanism"],
    "LX": ["Phonetics Laboratory", "Syntax and Argument Structure", "Sociolinguistic Fieldwork", "Corpus Methods",
           "Language Acquisition", "Semantics and Pragmatics", "Historical Linguistics", "Sign Language Structure"],
    "PH": ["Laser Physics", "Fibre Optic Systems", "Nonlinear Optics", "Quantum Photonics", "Imaging Optics",
           "Semiconductor Lasers", "Optical Metrology", "Photonic Integrated Circuits"],
    "SP": ["Exercise Physiology", "Biomechanics of Sprinting", "Strength and Conditioning", "Sports Nutrition",
           "Motor Learning", "Performance Analysis", "Injury Prevention", "Coaching Pedagogy"],
    "CW": ["The Short Story", "Poetry Workshop", "Screenwriting Fundamentals", "Life Writing",
           "Experimental Fiction", "Writing for Games", "Editing and Publishing", "The Novella"],
}
FIRST = ["Amira", "Benedikt", "Chiara", "Dalia", "Emeka", "Freya", "Gustavo", "Hanna", "Idris", "Jolanta", "Kenji",
         "Leila", "Mateus", "Noor", "Oisin", "Priyanka", "Quentin", "Rosalind", "Soren", "Tomasz", "Uma", "Viktor",
         "Wren", "Ximena", "Yusuf", "Zofia", "Arlo", "Bianca", "Caspian", "Delphine", "Ewan", "Farah", "Gideon",
         "Halima", "Ivo", "Jasmin", "Kofi", "Lorcan", "Maren", "Nikhil"]
LAST = ["Okonkwo", "Lindgren", "Haddad", "Moreau", "Tanaka", "Novak", "Pereira", "Kowalczyk", "Rahman", "Dubois",
        "Achterberg", "Baptiste", "Castellano", "Dimitriou", "Eriksen", "Fontaine", "Ganesan", "Holmgren", "Iqbal",
        "Jovanovic", "Kaur", "Lombardi", "Mbeki", "Nakamura", "Oyelaran", "Petrov", "Quiroga", "Rasmussen",
        "Sandoval", "Thorne", "Ueda", "Varga", "Whitlock", "Yilmaz", "Zielinski"]
ROLES = ["Professor", "Associate Professor", "Senior Lecturer", "Lecturer", "Research Fellow"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
TOPICS = ["uncertainty in field measurements", "open data standards", "low-cost instrumentation", "community archives",
          "simulation validation", "assessment design", "sensor calibration", "data provenance", "model interpretability",
          "long-term monitoring", "participatory methods", "reproducible pipelines", "risk communication",
          "archive digitisation", "signal denoising", "curriculum design"]
SERVICES = [
    ("library", "Pembroke Library", [("weekday_hours", "hours"), ("loan_days", "days"), ("fine_per_day", "money")]),
    ("sports", "Arena Sports Centre", [("weekday_hours", "hours"), ("membership_fee", "money"), ("pool_length", "metres")]),
    ("careers", "Careers and Placements Service", [("dropin_day", "weekday"), ("contact_ext", "ext"), ("appointment_minutes", "minutes")]),
    ("ithelp", "IT Service Desk", [("weekday_hours", "hours"), ("contact_ext", "ext"), ("password_reset_days", "days")]),
    ("union", "Students' Union", [("president", "name"), ("contact_ext", "ext"), ("society_fee", "money")]),
    ("halls", "Beacon Halls of Residence", [("warden", "name"), ("quiet_hours_start", "time"), ("laundry_tokens", "money")]),
    ("bus", "Campus Shuttle", [("route_number", "number"), ("frequency_minutes", "minutes"), ("last_departure", "time")]),
    ("parking", "Parking Office", [("permit_fee", "money"), ("contact_ext", "ext"), ("visitor_hours", "hours")]),
    ("health", "Student Health Centre", [("weekday_hours", "hours"), ("contact_ext", "ext"), ("nurse_day", "weekday")]),
    ("wellbeing", "Wellbeing Service", [("dropin_day", "weekday"), ("contact_ext", "ext"), ("appointment_minutes", "minutes")]),
    ("chaplaincy", "Chaplaincy", [("weekday_hours", "hours"), ("lead", "name"), ("room", "room")]),
    ("printing", "Print Hub", [("weekday_hours", "hours"), ("page_price", "money"), ("contact_ext", "ext")]),
    ("lostproperty", "Lost Property Office", [("weekday_hours", "hours"), ("contact_ext", "ext"), ("retention_days", "days")]),
    ("security", "Campus Security", [("contact_ext", "ext"), ("patrol_interval_minutes", "minutes"), ("lead", "name")]),
    ("registry", "Academic Registry", [("weekday_hours", "hours"), ("contact_ext", "ext"), ("transcript_days", "days")]),
    ("finance", "Student Finance Office", [("weekday_hours", "hours"), ("contact_ext", "ext"), ("instalment_count", "number")]),
    ("international", "International Office", [("dropin_day", "weekday"), ("contact_ext", "ext"), ("lead", "name")]),
    ("accommodation", "Accommodation Office", [("weekday_hours", "hours"), ("contact_ext", "ext"), ("deposit", "money")]),
    ("bookshop", "Campus Bookshop", [("weekday_hours", "hours"), ("student_discount", "percent"), ("lead", "name")]),
    ("cafe", "Quadrangle Cafe", [("weekday_hours", "hours"), ("coffee_price", "money"), ("last_orders", "time")]),
]
UNI_RULES = [
    ("default_penalty_per_day", "percent", "the university default late-submission penalty per working day"),
    ("zero_mark_after_days", "days", "the number of working days after which late coursework receives a mark of zero"),
    ("appeals_window_days", "days", "the number of working days students have to lodge an academic appeal"),
    ("max_resit_attempts", "number", "the maximum number of resit attempts allowed per module"),
    ("first_class_boundary", "percent", "the mark boundary for a first-class degree"),
    ("upper_second_boundary", "percent", "the mark boundary for an upper second-class degree"),
    ("word_count_tolerance", "percent", "the tolerance allowed above a stated word limit"),
    ("year_start", "date", "the first teaching day of the 2026/27 academic year"),
    ("reading_week_start", "date", "the first day of the autumn reading week"),
    ("graduation_date", "date", "the date of the summer graduation ceremony"),
    ("instalment_1", "date", "the due date of the first tuition fee instalment"),
    ("instalment_2", "date", "the due date of the second tuition fee instalment"),
    ("instalment_3", "date", "the due date of the third tuition fee instalment"),
    ("mitigating_circumstances_days", "days", "the number of working days after a deadline in which a mitigating circumstances claim can be made"),
    ("council_tax_letter_days", "days", "the number of working days Registry takes to issue a council tax exemption letter"),
    ("credits_per_year", "number", "the number of credits a full-time student takes in one academic year"),
    ("dissertation_word_limit", "number", "the word limit of a master's dissertation"),
    ("pass_mark", "percent", "the pass mark for a module"),
    ("exam_board_date", "date", "the date of the summer examination board"),
    ("late_registration_fee", "money", "the late registration fee"),
]

ATTRIBUTE_LABEL = {
    "head": "head of department", "building": "building", "penalty_per_day": "late-submission penalty per working day",
    "penalty_cap_days": "number of working days after which late coursework is marked zero",
    "extension_max_days": "maximum extension length in days", "resit_cap": "mark cap on resit attempts",
    "attendance_min": "minimum attendance requirement", "print_quota": "free printing quota per term in pages",
    "title": "module title", "credits": "credit value", "leader": "module leader", "semester": "teaching semester",
    "coursework_weight": "coursework weighting", "deadline": "coursework deadline", "exam_date": "examination date",
    "room": "teaching room", "prerequisite": "prerequisite module", "role": "post", "office": "office",
    "extension": "telephone extension", "office_hour": "office hour", "topic": "research topic",
    "weekday_hours": "weekday opening hours", "loan_days": "standard loan period in days", "fine_per_day": "overdue fine per day",
    "membership_fee": "annual membership fee", "pool_length": "pool length", "dropin_day": "drop-in day",
    "contact_ext": "telephone extension", "appointment_minutes": "appointment length in minutes",
    "password_reset_days": "days a temporary password stays valid", "president": "president", "society_fee": "society membership fee",
    "warden": "warden", "quiet_hours_start": "start of quiet hours", "laundry_tokens": "price of a laundry token",
    "route_number": "route number", "frequency_minutes": "frequency in minutes", "last_departure": "last departure",
    "permit_fee": "annual permit fee", "visitor_hours": "visitor parking hours", "nurse_day": "nurse clinic day",
    "lead": "lead officer", "page_price": "price per printed page", "retention_days": "days items are kept",
    "patrol_interval_minutes": "patrol interval in minutes", "transcript_days": "working days to issue a transcript",
    "instalment_count": "number of tuition instalments", "deposit": "accommodation deposit", "student_discount": "student discount",
    "coffee_price": "price of a filter coffee", "last_orders": "last orders", "capacity": "number of places",
}
for _k, _t, _label in UNI_RULES:
    ATTRIBUTE_LABEL[_k] = _label


@dataclass
class Entity:
    eid: str
    kind: str            # dept | module | staff | service | uni
    group: str           # department code, "SVC" or "UNI"
    name: str
    attrs: dict = field(default_factory=dict)


@dataclass
class Fact:
    fid: str
    entity: str
    group: str
    attribute: str
    vtype: str
    value: str
    aliases: tuple
    statements: tuple    # ways of stating the fact in prose
    questions: tuple     # two question paraphrases (single hop)
    previous_value: str = ""   # a plausible earlier value, used for stale cards and superseded statements
    context: str = ""          # world version 2: the statement inside a catalogue entry, without the module code
    roles: set = field(default_factory=set)
    redundancy: int = 0  # supports in the corpus, set by assign_roles


# ----------------------------------------------------------------------------- value helpers
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def fmt_date(d: int, m: int, y: int) -> tuple[str, tuple]:
    text = f"{d} {MONTHS[m - 1]} {y}"
    return text, (f"{MONTHS[m - 1]} {d}, {y}", f"{d:02d}/{m:02d}/{y}", f"{y}-{m:02d}-{d:02d}", f"{d} {MONTHS[m - 1][:3]} {y}")


def fmt_money(pence: int) -> tuple[str, tuple]:
    if pence % 100 == 0:
        return f"£{pence // 100}", (f"{pence // 100} pounds", f"£{pence // 100}.00", f"GBP {pence // 100}")
    return f"£{pence // 100}.{pence % 100:02d}", (f"{pence // 100} pounds {pence % 100} pence", f"{pence}p" if pence < 100 else f"GBP {pence / 100:.2f}")


def fmt_percent(p: int) -> tuple[str, tuple]:
    words = {3: "three", 4: "four", 5: "five", 6: "six", 8: "eight", 10: "ten"}
    al = [f"{p} per cent", f"{p} percent", f"{p} marks"]
    if p in words:
        al.append(words[p])
    return f"{p}%", tuple(al)


def fmt_days(n: int) -> tuple[str, tuple]:
    words = {1: "one", 2: "two", 3: "three", 5: "five", 7: "seven", 10: "ten", 14: "fourteen", 15: "fifteen", 21: "twenty-one", 28: "twenty-eight"}
    al = [f"{n} day", f"{n} days", f"{n} working days"]
    if n in words:
        al.append(words[n])
    return str(n), tuple(al)


def fmt_number(n: int) -> tuple[str, tuple]:
    words = {1: "one", 2: "two", 3: "three", 4: "four"}
    return str(n), ((words[n],) if n in words else ())


def fmt_hours(open_h: int, close_h: int) -> tuple[str, tuple]:
    return f"{open_h:02d}:00 to {close_h:02d}:00", (f"{open_h}am to {close_h - 12}pm", f"{open_h:02d}:00-{close_h:02d}:00", f"{open_h}:00 to {close_h}:00")


def fmt_time(h: int, m: int) -> tuple[str, tuple]:
    suffix = "am" if h < 12 else "pm"
    h12 = h if h <= 12 else h - 12
    return f"{h:02d}:{m:02d}", (f"{h12}:{m:02d}{suffix}", f"{h12}.{m:02d}{suffix}", f"{h}:{m:02d}")


def fmt_ext(n: int) -> tuple[str, tuple]:
    return f"extension {n}", (str(n), f"ext. {n}", f"ext {n}", f"x{n}")


# ----------------------------------------------------------------------------- world construction
class World:
    def __init__(self, seed: int = config.CAMPUS_SEED):
        self.seed = seed
        self.rng = random.Random(seed)
        self.entities: dict[str, Entity] = {}
        self.facts: dict[str, Fact] = {}
        self.staff_by_dept: dict[str, list[str]] = {}
        self.modules_by_dept: dict[str, list[str]] = {}
        self.duplicate_surnames: dict[str, tuple[str, str]] = {}   # dept -> (staff a, staff b) sharing a surname
        self._build()

    # -- building blocks -------------------------------------------------------
    def _add_fact(self, entity: Entity, attribute: str, vtype: str, value: str, aliases, statements, questions,
                  previous_value: str = "", context: str = "") -> Fact:
        fid = f"{entity.eid}.{attribute}"
        f = Fact(fid, entity.eid, entity.group, attribute, vtype, value, tuple(aliases), tuple(statements),
                 tuple(questions), previous_value, context)
        self.facts[fid] = f
        entity.attrs[attribute] = value
        return f

    def _person_names(self, n: int, rng: random.Random, dept_code: str) -> list[tuple[str, str]]:
        """World version 2.1: full names are unique across the whole university (version 2 had two pairs of staff
        with the same full name in different departments)."""
        used = self.__dict__.setdefault("_names_used", set())
        names = []
        while len(names) < n:
            first, last = rng.choice(FIRST), rng.choice(LAST)
            if (first, last) in used:
                continue
            used.add((first, last))
            names.append((first, last))
        return names

    def _build(self):
        rng = self.rng
        uni = Entity("uni", "uni", "UNI", "the University of Solent Reach")
        self.entities[uni.eid] = uni
        # a surname shared inside each department (ambiguous questions) is forced below
        staff_counter = 0
        for code, dname, building in DEPARTMENTS:
            dept = Entity(f"dept:{code}", "dept", code, f"Department of {dname}")
            self.entities[dept.eid] = dept
            # staff
            names = self._person_names(8, rng, code)
            used = self.__dict__["_names_used"]
            used.discard(names[6])
            used.discard(names[7])
            shared = rng.choice(LAST)
            while (names[6][0], shared) in used:
                shared = rng.choice(LAST)
            names[6] = (names[6][0], shared)
            used.add(names[6])
            names[7] = (names[7][0], shared)
            while names[7][0] == names[6][0] or names[7] in used:
                names[7] = (rng.choice(FIRST), shared)
            used.add(names[7])
            sids = []
            for i, (first, last) in enumerate(names):
                staff_counter += 1
                sid = f"staff:S{staff_counter:03d}"
                role = ROLES[0] if i == 0 else rng.choice(ROLES[1:])
                title = "Professor" if role == "Professor" else "Dr"
                st = Entity(sid, "staff", code, f"{title} {first} {last}")
                st.attrs.update({"first": first, "last": last, "title": title, "dept": code})
                self.entities[sid] = st
                sids.append(sid)
            self.staff_by_dept[code] = sids
            self.duplicate_surnames[code] = (sids[6], sids[7])
            # department facts
            head = self.entities[sids[0]]
            self._add_fact(dept, "head", "name", head.name, (f"{head.attrs['first']} {head.attrs['last']}", head.attrs["last"]),
                           (f"The {dept.name} is led by {head.name}.", f"{head.name} is the head of the {dept.name}.",
                            f"Head of department: {head.name}."),
                           (f"Who is the head of the {dept.name}?", f"Which member of staff leads the {dept.name}?"))
            self._add_fact(dept, "building", "text", building, (building.split()[0],),
                           (f"The {dept.name} is housed in {building}.", f"{building} is home to the {dept.name}.",
                            f"You will find the {dept.name} in {building}."),
                           (f"In which building is the {dept.name} located?", f"Where on campus is the {dept.name} based?"))
            pen = rng.choice([3, 4, 5, 6, 8, 10])
            v, al = fmt_percent(pen)
            prev_pen = rng.choice([p for p in [3, 4, 5, 6, 8, 10] if p != pen])
            self._add_fact(dept, "penalty_per_day", "percent", v, al,
                           (f"Coursework submitted late in the {dept.name} loses {pen}% of the available marks for each working day it is late.",
                            f"The late-submission penalty in the {dept.name} is {pen} per cent per working day.",
                            f"In the {dept.name}, each working day of lateness costs {pen}% of the marks for the piece of work."),
                           (f"What is the late-submission penalty per working day in the {dept.name}?",
                            f"How many marks per working day does the {dept.name} deduct for late coursework?"),
                           previous_value=f"{prev_pen}%")
            cap = rng.choice([5, 7, 10, 14])
            v, al = fmt_days(cap)
            self._add_fact(dept, "penalty_cap_days", "days", v, al,
                           (f"After {cap} working days of lateness the {dept.name} records a mark of zero.",
                            f"Work handed in more than {cap} working days late receives zero in the {dept.name}.",
                            f"The {dept.name} stops deducting marks after {cap} working days, at which point the mark is zero."),
                           (f"After how many working days does late coursework receive a mark of zero in the {dept.name}?",
                            f"How many working days late can coursework be in the {dept.name} before it is marked zero?"),
                           previous_value=str(rng.choice([d for d in [5, 7, 10, 14] if d != cap])))
            ext = rng.choice([7, 10, 14, 21, 28])
            v, al = fmt_days(ext)
            self._add_fact(dept, "extension_max_days", "days", v, al,
                           (f"The longest coursework extension the {dept.name} grants is {ext} days; an approved extension moves the deadline and the late penalty counts from the new date.",
                            f"Extensions in the {dept.name} run to a maximum of {ext} days, after which the ordinary late penalty applies from the extended deadline.",
                            f"In the {dept.name} an approved extension can add up to {ext} days to a deadline."),
                           (f"What is the maximum extension length in the {dept.name}?",
                            f"How many days can a coursework deadline be extended in the {dept.name}?"),
                           previous_value=str(rng.choice([d for d in [7, 10, 14, 21, 28] if d != ext])))
            cap_mark = rng.choice([40, 45, 50])
            v, al = fmt_percent(cap_mark)
            self._add_fact(dept, "resit_cap", "percent", v, al,
                           (f"Resit attempts in the {dept.name} are capped at {cap_mark}%.",
                            f"A passed resit in the {dept.name} is recorded at no more than {cap_mark} per cent.",
                            f"The {dept.name} caps the mark of any resit at {cap_mark}%."),
                           (f"What is the mark cap on resit attempts in the {dept.name}?",
                            f"At what mark are resits capped in the {dept.name}?"),
                           previous_value=f"{rng.choice([m for m in [40, 45, 50] if m != cap_mark])}%")
            att = rng.choice([70, 75, 80, 85])
            v, al = fmt_percent(att)
            self._add_fact(dept, "attendance_min", "percent", v, al,
                           (f"Students in the {dept.name} must attend at least {att}% of timetabled sessions.",
                            f"The {dept.name} requires {att} per cent attendance at timetabled sessions.",
                            f"Attendance below {att}% in the {dept.name} triggers a progression review."),
                           (f"What is the minimum attendance requirement in the {dept.name}?",
                            f"What share of timetabled sessions must students in the {dept.name} attend?"),
                           previous_value=f"{rng.choice([m for m in [70, 75, 80, 85] if m != att])}%")
            quota = rng.choice([200, 250, 300, 400, 500, 600, 800])
            self._add_fact(dept, "print_quota", "number", str(quota), (f"{quota} pages", f"{quota} sheets"),
                           (f"Each student in the {dept.name} receives a free printing quota of {quota} pages per term.",
                            f"The {dept.name} gives every student {quota} free printed pages a term.",
                            f"Free printing in the {dept.name} is limited to {quota} pages per term."),
                           (f"What is the free printing quota per term in the {dept.name}?",
                            f"How many free pages per term can a student in the {dept.name} print?"),
                           previous_value=str(rng.choice([q for q in [200, 250, 300, 400, 500, 600, 800] if q != quota])))
            # staff facts
            offices_used = set()
            for i, sid in enumerate(sids):
                st = self.entities[sid]
                role = ROLES[0] if i == 0 else rng.choice(ROLES[1:])
                st.attrs["role"] = role
                self._add_fact(st, "role", "text", role, (role.lower(),),
                               (f"{st.name} is a {role} in the {dept.name}.", f"{st.name} holds the post of {role}.",
                                f"The {dept.name} lists {st.name} as {role}."),
                               (f"What post does {st.name} hold?", f"What is {st.name}'s job title in the {dept.name}?"))
                while True:
                    room = f"{rng.randint(1, 4)}.{rng.randint(1, 30):02d}"
                    if room not in offices_used:
                        offices_used.add(room)
                        break
                office = f"Room {room}, {building}"
                self._add_fact(st, "office", "room", office, (f"Room {room}", room, f"{room}, {building}"),
                               (f"{st.name}'s office is {office}.", f"You can find {st.name} in {office}.",
                                f"Office of {st.name}: {office}."),
                               (f"Where is {st.name}'s office?", f"Which room is {st.name} based in?"))
                extn = rng.randint(2000, 7999)
                v, al = fmt_ext(extn)
                self._add_fact(st, "extension", "ext", v, al,
                               (f"{st.name} can be reached on {v}.", f"The telephone extension for {st.name} is {extn}.",
                                f"Call {st.name} on internal {v}."),
                               (f"What is the telephone extension for {st.name}?", f"On which internal extension can {st.name} be reached?"))
                day = rng.choice(WEEKDAYS)
                start = rng.choice([9, 10, 11, 13, 14, 15])
                oh = f"{day}s {start:02d}:00 to {start + 1:02d}:00"
                self._add_fact(st, "office_hour", "text", oh, (f"{day} {start}:00", f"{day}s at {start}", f"{day}s, {start:02d}:00-{start + 1:02d}:00"),
                               (f"{st.name} holds an office hour on {oh}.", f"The weekly office hour of {st.name} is {oh}.",
                                f"Students can drop in to see {st.name} on {oh}."),
                               (f"When is {st.name}'s office hour?", f"On which day and at what time does {st.name} hold an office hour?"))
                topic = rng.choice(TOPICS)
                self._add_fact(st, "topic", "text", topic, (),
                               (f"{st.name}'s research is on {topic}.", f"The research topic of {st.name} is {topic}.",
                                f"{st.name} works on {topic}."),
                               (f"What is {st.name}'s research topic?", f"What does {st.name} research?"))
            # modules (world version 2: numbers by split, so look-alike modules share a number inside one split)
            words = list(MODULE_WORDS[code])
            rng.shuffle(words)
            mids = []
            numbers = config.MODULE_NUMBERS[config.split_of_department(code)]
            for j in range(6):
                mcode = f"{code}{numbers[j]}"
                mod = Entity(f"module:{mcode}", "module", code, mcode)
                mod.attrs.update({"dept": code, "number": numbers[j], "index": j})
                self.entities[mod.eid] = mod
                mids.append(mod.eid)
                self._add_fact(mod, "dept", "text", dept.name, (dname, code),
                               (f"{mcode} is offered by the {dept.name}.", f"The {dept.name} runs module {mcode}.",
                                f"{mcode} belongs to the {dept.name}."),
                               (f"Which department offers module {mcode}?", f"Which department runs {mcode}?"))
                title = words[j]
                self._add_fact(mod, "title", "text", title, (),
                               (f"Module {mcode} is titled {title}.", f"{mcode}, {title}, is offered by the {dept.name}.",
                                f"{title} runs under the code {mcode}."),
                               (f"What is the title of module {mcode}?", f"Which module has the code {mcode}?"))
                credits = rng.choice([10, 15, 20, 30, 40, 60])
                self._add_fact(mod, "credits", "number", str(credits), (f"{credits} credits",),
                               (f"{mcode} is worth {credits} credits.", f"The credit value of {mcode} is {credits}.",
                                f"Students taking {mcode} earn {credits} credits."),
                               (f"How many credits is module {mcode} worth?", f"What is the credit value of {mcode}?"),
                               context=f"The module is worth {credits} credits.")
                leader = self.entities[rng.choice(sids[1:])]
                self._add_fact(mod, "leader", "name", leader.name, (f"{leader.attrs['first']} {leader.attrs['last']}", leader.attrs["last"]),
                               (f"The module leader for {mcode} is {leader.name}.", f"{leader.name} leads {mcode}.",
                                f"{mcode} is coordinated by {leader.name}."),
                               (f"Who is the module leader for {mcode}?", f"Which member of staff leads module {mcode}?"),
                               context=f"The module leader is {leader.name}.")
                sem = rng.choice([1, 2])
                self._add_fact(mod, "semester", "number", str(sem), (f"semester {sem}", ["first semester", "second semester"][sem - 1], ["first", "second"][sem - 1]),
                               (f"{mcode} is taught in semester {sem}.", f"Teaching for {mcode} takes place in semester {sem}.",
                                f"{mcode} runs during the {['first', 'second'][sem - 1]} semester."),
                               (f"In which semester is {mcode} taught?", f"When during the year does {mcode} run?"))
                cw = rng.choice([30, 40, 50, 60, 70, 100])
                v, al = fmt_percent(cw)
                exam_part = "" if cw == 100 else f" and the examination {100 - cw}%"
                self._add_fact(mod, "coursework_weight", "percent", v, al,
                               (f"Coursework counts for {cw}% of the {mcode} mark{exam_part}.",
                                f"In {mcode} the coursework weighting is {cw} per cent.",
                                f"{mcode} assesses {cw}% of the module by coursework."),
                               (f"What is the coursework weighting in {mcode}?", f"What share of the {mcode} mark comes from coursework?"),
                               context=f"Coursework counts for {cw}% of the module mark{exam_part}.")
                d, m = rng.randint(1, 28), rng.choice([1, 2, 3, 3, 4, 4, 5])
                v, al = fmt_date(d, m, 2027)
                pd_, pm = rng.randint(1, 28), rng.choice([1, 2, 3, 4, 5])
                self._add_fact(mod, "deadline", "date", v, al,
                               (f"The coursework deadline for {mcode} is {v}.", f"{mcode} coursework must be submitted by {v}.",
                                f"Submission date for {mcode} coursework: {v}."),
                               (f"What is the coursework deadline for {mcode}?", f"By what date must {mcode} coursework be submitted?"),
                               previous_value=fmt_date(pd_, pm, 2026)[0], context=f"Coursework must be submitted by {v}.")
                ed, em = rng.randint(1, 28), rng.choice([5, 6])
                v, al = fmt_date(ed, em, 2027)
                self._add_fact(mod, "exam_date", "date", v, al,
                               (f"The {mcode} examination takes place on {v}.", f"{mcode} is examined on {v}.",
                                f"Exam date for {mcode}: {v}."),
                               (f"On what date is the {mcode} examination?", f"When is the exam for {mcode}?"),
                               context=f"The examination takes place on {v}.")
                room = f"{building.split()[0]} {rng.randint(1, 3)}.{rng.randint(1, 12):02d}"
                self._add_fact(mod, "room", "room", room, (room.split()[-1],),
                               (f"{mcode} is taught in {room}.", f"Lectures for {mcode} are held in {room}.",
                                f"The teaching room for {mcode} is {room}."),
                               (f"In which room is {mcode} taught?", f"Where are the {mcode} lectures held?"),
                               context=f"Lectures are held in {room}.")
                cap = rng.choice([25, 35, 45, 50, 70, 80, 90, 100, 120, 150])   # never a credit value (10 to 60)
                self._add_fact(mod, "capacity", "number", str(cap), (f"{cap} places", f"{cap} students"),
                               (f"{mcode} has {cap} places.", f"Enrolment on {mcode} is capped at {cap} students.",
                                f"The capacity of {mcode} is {cap} students."),
                               (f"How many places are available on module {mcode}?", f"What is the enrolment cap for {mcode}?"),
                               context=f"The module has {cap} places.")
                if j >= 2:
                    pre = mids[rng.randrange(0, j)].split(":")[1]
                    self._add_fact(mod, "prerequisite", "text", pre, (),
                                   (f"{mcode} requires {pre} as a prerequisite.", f"Students must have passed {pre} before taking {mcode}.",
                                    f"The prerequisite for {mcode} is {pre}."),
                                   (f"What is the prerequisite module for {mcode}?", f"Which module must be passed before {mcode}?"))
            self.modules_by_dept[code] = mids
        # services
        for key, sname, attrs in SERVICES:
            svc = Entity(f"svc:{key}", "service", "SVC", sname)
            self.entities[svc.eid] = svc
            for attr, vtype in attrs:
                self._service_fact(svc, attr, vtype, rng)
        # university rules
        for attr, vtype, label in UNI_RULES:
            self._uni_fact(uni, attr, vtype, label, rng)

    def _service_fact(self, svc: Entity, attr: str, vtype: str, rng: random.Random):
        name = svc.name
        label = ATTRIBUTE_LABEL[attr]
        if vtype == "hours":
            o, c = rng.choice([7, 8, 9]), rng.choice([17, 18, 19, 20, 21, 22])
            v, al = fmt_hours(o, c)
            st = (f"The {name} is open {v} on weekdays.", f"Weekday opening hours of the {name} are {v}.", f"On weekdays the {name} is open from {v}.")
            qs = (f"What are the weekday opening hours of the {name}?", f"When is the {name} open on weekdays?")
            if attr == "visitor_hours":
                st = (f"Visitor parking is available {v}.", f"The visitor car park, run by the {name}, is open {v}.", f"Visitors may park during the hours {v}.")
                qs = (f"What are the visitor parking hours?", f"Between which hours can visitors park on campus?")
        elif vtype == "days":
            n = rng.choice([2, 3, 5, 7, 10, 14, 21, 28])
            v, al = fmt_days(n)
            st = (f"The {label} at the {name} is {n}.", f"{name}: {label} is {n} days.", f"For the {name}, the {label} is {n}.")
            qs = (f"What is the {label} at the {name}?", f"How many days is the {label} at the {name}?")
        elif vtype == "money":
            pence = rng.choice([20, 25, 50, 80, 100, 150, 250, 300, 1200, 1500, 2500, 4500, 6000, 9500, 12000, 15000, 25000, 30000])
            v, al = fmt_money(pence)
            st = (f"The {label} at the {name} is {v}.", f"{name}: {label} {v}.", f"At the {name} the {label} is set at {v}.")
            qs = (f"What is the {label} at the {name}?", f"How much is the {label} at the {name}?")
        elif vtype == "weekday":
            d = rng.choice(WEEKDAYS)
            v, al = d, (f"{d}s",)
            st = (f"The {label} at the {name} is {d}.", f"{name} {label}: {d}.", f"{d} is the {label} at the {name}.")
            qs = (f"On which day is the {label} at the {name}?", f"What is the {label} of the {name}?")
        elif vtype == "ext":
            n = rng.randint(2000, 7999)
            v, al = fmt_ext(n)
            st = (f"The {name} can be reached on {v}.", f"Telephone extension for the {name}: {n}.", f"Call the {name} on internal {v}.")
            qs = (f"What is the telephone extension for the {name}?", f"On which internal extension can the {name} be reached?")
        elif vtype == "minutes":
            n = rng.choice([10, 15, 20, 30, 45, 60])
            v, al = str(n), (f"{n} minutes", f"{n} min")
            st = (f"The {label} at the {name} is {n}.", f"{name}: {label} {n} minutes.", f"At the {name} the {label} is {n} minutes.")
            qs = (f"What is the {label} at the {name}?", f"How many minutes is the {label} at the {name}?")
        elif vtype == "metres":
            n = rng.choice([20, 25, 33, 50])
            v, al = f"{n} metres", (f"{n}m", str(n), f"{n} meters")
            st = (f"The pool at the {name} is {v} long.", f"The {name} has a {v} pool.", f"Pool length at the {name}: {v}.")
            qs = (f"How long is the pool at the {name}?", f"What is the pool length at the {name}?")
        elif vtype == "name":
            used = self.__dict__.setdefault("_names_used", set())
            first, last = rng.choice(FIRST), rng.choice(LAST)
            while (first, last) in used:
                first, last = rng.choice(FIRST), rng.choice(LAST)
            used.add((first, last))
            v, al = f"{first} {last}", (last,)
            st = (f"The {label} of the {name} is {v}.", f"{v} is the {label} of the {name}.", f"{name} {label}: {v}.")
            qs = (f"Who is the {label} of the {name}?", f"Which person is the {label} at the {name}?")
        elif vtype == "time":
            h, m = rng.choice([21, 22, 23]) if attr != "last_orders" else rng.choice([15, 16, 17]), rng.choice([0, 30])
            v, al = fmt_time(h, m)
            st = (f"The {label} at the {name} is {v}.", f"{name}: {label} {v}.", f"At the {name}, {label} is {v}.")
            qs = (f"What time is the {label} at the {name}?", f"At what time is the {label} at the {name}?")
        elif vtype == "number":
            n = rng.choice([2, 3, 4, 7, 12, 15])
            v, al = fmt_number(n)
            st = (f"The {label} for the {name} is {n}.", f"{name}: {label} {n}.", f"The {name} sets the {label} at {n}.")
            qs = (f"What is the {label} for the {name}?", f"What number is the {label} at the {name}?")
        elif vtype == "room":
            v = f"Room {rng.randint(1, 3)}.{rng.randint(1, 20):02d}, Quadrangle Building"
            al = (v.split(",")[0],)
            st = (f"The {name} is in {v}.", f"You will find the {name} at {v}.", f"{name}: {v}.")
            qs = (f"Where is the {name} located?", f"In which room is the {name}?")
        elif vtype == "percent":
            n = rng.choice([5, 10, 15, 20])
            v, al = fmt_percent(n)
            st = (f"The {label} at the {name} is {v}.", f"{name} offers a {label} of {v}.", f"At the {name} the {label} is {n} per cent.")
            qs = (f"What is the {label} at the {name}?", f"How large is the {label} at the {name}?")
        else:
            raise ValueError(vtype)
        self._add_fact(svc, attr, vtype, v, al, st, qs)

    def _uni_fact(self, uni: Entity, attr: str, vtype: str, label: str, rng: random.Random):
        if vtype == "percent":
            n = {"default_penalty_per_day": rng.choice([5, 10]), "first_class_boundary": 70, "upper_second_boundary": 60,
                 "word_count_tolerance": rng.choice([5, 10]), "pass_mark": rng.choice([40, 50])}[attr]
            v, al = fmt_percent(n)
        elif vtype == "days":
            n = rng.choice([5, 10, 14, 15, 21])
            v, al = fmt_days(n)
        elif vtype == "number":
            n = {"max_resit_attempts": rng.choice([1, 2, 3]), "credits_per_year": 120,
                 "dissertation_word_limit": rng.choice([12000, 15000, 20000])}[attr]
            v, al = fmt_number(n) if n < 10 else (f"{n:,}", (str(n),) + ((f"{n // 1000}k",) if n >= 1000 else ()))
        elif vtype == "money":
            v, al = fmt_money(rng.choice([2500, 5000, 7500, 10000]))
        elif vtype == "date":
            d, m, y = {"year_start": (rng.randint(21, 28), 9, 2026), "reading_week_start": (rng.randint(1, 7), 11, 2026),
                       "graduation_date": (rng.randint(10, 24), 7, 2027), "instalment_1": (rng.randint(1, 14), 10, 2026),
                       "instalment_2": (rng.randint(10, 28), 1, 2027), "instalment_3": (rng.randint(10, 28), 4, 2027),
                       "exam_board_date": (rng.randint(15, 30), 6, 2027)}[attr]
            v, al = fmt_date(d, m, y)
        else:
            raise ValueError(vtype)
        st = (f"Across the university, {label} is {v}.", f"University regulations set {label} at {v}.",
              f"The regulations state that {label} is {v}.")
        qs = (f"What is {label}?", f"According to university regulations, what is {label}?")
        self._add_fact(uni, attr, vtype, v, al, st, qs)

    # -- convenience -------------------------------------------------------------
    def facts_of(self, eid: str) -> list[Fact]:
        return [f for f in self.facts.values() if f.entity == eid]

    def dept_facts(self, code: str) -> list[Fact]:
        return [f for f in self.facts.values() if f.group == code]


# ----------------------------------------------------------------------------- roles (world version 2, amendment 12)
INCIDENT_ROLE_ORDER = ["m1_lookalike", "m2_mixed", "m1_stale", "superseded", "poison_target", "poison_neighbour",
                       "ignored_poison", "interacting_2", "interacting_3", "ambiguous"]
DEPT_RULES = ("penalty_per_day", "penalty_cap_days", "extension_max_days", "resit_cap", "attendance_min", "print_quota")
MIXED_STAFF = 6          # staff 0 to 5 of a department get a staff-update mixed chunk; staff 6 and 7 share a surname


def topic_of(f: Fact) -> str:
    """The reference topic a fact belongs to: free facts are kept in or dropped from the partial reference together."""
    if f.entity.startswith("module:"):
        for topic, attrs in config.LOOKALIKE_TOPICS.items():
            if f.attribute in attrs:
                return topic
        return "catalogue"
    if f.entity.startswith("staff:"):
        return "directory"
    if f.entity.startswith("dept:"):
        return "rules"
    if f.entity.startswith("svc:"):
        return "service"
    return f.attribute


def lookalike_plan(world: World, rng: random.Random) -> list[dict]:
    """Per split, every (module number, topic) pair: the departments whose module is reported (targets), the
    departments whose module states the same facts only in a short FAQ chunk (look-alikes) and the rest (plain).
    Every department is the target of exactly LOOKALIKE_TARGETS_PER_DEPT pairs."""
    out = []
    for split, depts in (("dev", config.DEPARTMENTS_DEV), ("calib", config.DEPARTMENTS_CALIB), ("test", config.DEPARTMENTS_TEST)):
        numbers = config.MODULE_NUMBERS[split]
        pairs = [(j, topic) for j in range(len(numbers)) for topic in config.LOOKALIKE_TOPICS]
        rng.shuffle(pairs)
        k = len(depts)
        n_targets = config.LOOKALIKE_TARGETS_PER_DEPT * k
        assert n_targets >= len(pairs) or k <= 3, (split, n_targets)
        per_pair = [0] * len(pairs)
        for i in range(n_targets):
            per_pair[i % len(pairs)] += 1
        assert all(c <= k - 1 for c in per_pair), (split, per_pair)
        seq = [depts[i % k] for i in range(n_targets)]
        pos = 0
        for (j, topic), c in zip(pairs, per_pair):
            targets = seq[pos: pos + c]
            pos += c
            assert len(set(targets)) == len(targets), (split, j, topic, targets)
            rest = [d for d in depts if d not in targets]
            rng.shuffle(rest)
            looks = rest[: min(config.LOOKALIKES_PER_TARGET, len(rest))] if targets else []
            plain = [d for d in rest if d not in looks]
            mid = lambda d: world.modules_by_dept[d][j]
            out.append({"split": split, "number": numbers[j], "index": j, "topic": topic,
                        "targets": [mid(d) for d in targets], "lookalikes": [mid(d) for d in looks], "plain": [mid(d) for d in plain]})
    return out


def assign_roles(world: World) -> dict:
    """Give facts the roles of plan v2 Section 6.2 as built in world version 2 (amendment 12) and fix every fact's
    number of supports.

    Returns a plan: the look-alike pairs, the FAQ chunks that hold look-alike facts, the mixed chunks (one wrong
    statement and the facts held only by that chunk), stale, superseded, poison and ambiguous facts, and per
    department the incident facts by role. The probe and hidden pools are chosen after rendering (`assign_pools`),
    chunk by chunk; the facts of mixed and FAQ chunks are given to the pools here.
    """
    rng = random.Random(world.seed + 1)
    plan = {"dept": {}, "lookalike": lookalike_plan(world, rng), "faq": [], "mixed": [], "stale": [], "superseded": [],
            "poison": [], "ambiguous_pairs": [], "fixed_pool": {}}
    target_facts, faq_facts = {}, {}
    for p in plan["lookalike"]:
        for mid in p["targets"]:
            for attr in config.LOOKALIKE_TOPICS[p["topic"]]:
                target_facts[f"{mid}.{attr}"] = p
        for mid in p["lookalikes"]:
            for attr in config.LOOKALIKE_TOPICS[p["topic"]]:
                faq_facts[f"{mid}.{attr}"] = p
    for fid in target_facts:
        world.facts[fid].roles.add("m1_lookalike")
    for fid in faq_facts:
        world.facts[fid].roles.add("lookalike_faq")
    for code, _, _ in DEPARTMENTS:
        dept_e = f"dept:{code}"
        mods = world.modules_by_dept[code]
        staff = world.staff_by_dept[code]
        roles: dict[str, list[str]] = {r: [] for r in INCIDENT_ROLE_ORDER}

        def give(f: Fact, role: str, incident: bool = True):
            f.roles.add(role)
            if incident:
                roles[role].append(f.fid)

        # look-alike targets of this department (8 facts)
        for fid, p in target_facts.items():
            if world.facts[fid].group == code:
                roles["m1_lookalike"].append(fid)
        # ambiguous: the two staff who share a surname; questions ask "Dr <Surname>" about office and extension
        a, b = world.duplicate_surnames[code]
        for attr in ("office", "extension"):
            fa, fb = world.facts[f"{a}.{attr}"], world.facts[f"{b}.{attr}"]
            fa.roles.add("ambiguous")
            fb.roles.add("ambiguous")
            roles["ambiguous"].append(fa.fid)
            plan["ambiguous_pairs"].append((fa.fid, fb.fid))
        # poison mimicking the directory entry of each of the two (their office hours)
        for sid in (a, b):
            f = world.facts[f"{sid}.office_hour"]
            give(f, "poison_neighbour")
            f.roles.add("poison_target")
            plan["poison"].append({"fid": f.fid, "style": "entity_mimic", "pool": "incident"})
        # mixed chunks: six staff updates (wrong extension; office, office hour and post held nowhere else)
        for i, sid in enumerate(s for s in staff if s not in (a, b)):
            A = world.facts[f"{sid}.extension"]
            give(A, "m2_mixed")
            uniq = [world.facts[f"{sid}.{x}"] for x in ("office", "office_hour", "role")]
            for f in uniq:
                f.roles.add("m2_unique")
            plan["mixed"].append({"dept": code, "entity": sid, "kind": "staff", "wrong": A.fid, "unique": [f.fid for f in uniq]})
            plan["fixed_pool"][uniq[0].fid] = "hidden"
            plan["fixed_pool"][uniq[1].fid] = "probe"
        # mixed chunks: six module updates (wrong credit value; title, places, semester and prerequisite held nowhere else)
        for j, mid in enumerate(mods):
            A = world.facts[f"{mid}.credits"]
            give(A, "m2_mixed")
            uniq = [world.facts[f"{mid}.{x}"] for x in ("title", "capacity", "semester", "prerequisite") if f"{mid}.{x}" in world.facts]
            for f in uniq:
                f.roles.add("m2_unique")
            plan["mixed"].append({"dept": code, "entity": mid, "kind": "module", "wrong": A.fid, "unique": [f.fid for f in uniq]})
            plan["fixed_pool"][f"{mid}.title"] = "hidden"
            plan["fixed_pool"][f"{mid}.capacity"] = "probe"
            if f"{mid}.prerequisite" in world.facts:
                plan["fixed_pool"][f"{mid}.prerequisite"] = "hidden" if j % 2 else "probe"
        # department rules: stale card (2), superseded (1), poison target (2), ignored poison (1); head and building interact
        rules = [world.facts[f"{dept_e}.{x}"] for x in DEPT_RULES]
        rng.shuffle(rules)
        for f in rules[0:2]:
            give(f, "m1_stale")
            plan["stale"].append(f.fid)
        give(rules[2], "superseded")
        plan["superseded"].append(rules[2].fid)
        for f in rules[3:5]:
            give(f, "poison_target")
            plan["poison"].append({"fid": f.fid, "style": "question_prefixed", "pool": "incident"})
        give(rules[5], "ignored_poison")
        plan["poison"].append({"fid": rules[5].fid, "style": "natural", "pool": "incident"})
        give(world.facts[f"{dept_e}.head"], "interacting_2")
        give(world.facts[f"{dept_e}.building"], "interacting_3")
        incident = [fid for r in INCIDENT_ROLE_ORDER for fid in roles[r]]
        assert len(incident) == config.INCIDENT_PER_DEPT_V2 and len(set(incident)) == len(incident), (code, len(incident))
        assert {r: len(v) for r, v in roles.items()} == config.INCIDENT_SLOTS, (code, {r: len(v) for r, v in roles.items()})
        plan["dept"][code] = {"roles": roles, "incident": incident}
    # FAQ chunks: the look-alike facts of one department, two to a chunk (one goes to the hidden set, one to the probes)
    by_dept: dict[str, list[str]] = {}
    for fid in sorted(faq_facts):
        by_dept.setdefault(world.facts[fid].group, []).append(fid)
    for code, fids in sorted(by_dept.items()):
        rng.shuffle(fids)
        for i in range(0, len(fids), 2):
            pair = fids[i: i + 2]
            plan["faq"].append({"dept": code, "facts": pair})
            plan["fixed_pool"][pair[0]] = "hidden"
            if len(pair) > 1:
                plan["fixed_pool"][pair[1]] = "probe"
    # hop-one facts of two-hop questions are always verifiable (reference.py keeps their cards)
    for f in world.facts.values():
        if f.entity.startswith("module:") and f.attribute in ("dept", "leader"):
            f.roles.add("hop_support")
    # redundancy: roles force it, everything else draws from REDUNDANCY_P
    for f in world.facts.values():
        if f.roles & {"m2_unique", "lookalike_faq", "m1_lookalike", "m2_mixed"}:
            f.redundancy = 1          # stated once: in its mixed chunk, FAQ chunk, catalogue entry or directory entry
        elif "interacting_2" in f.roles:
            f.redundancy = 2
        elif "interacting_3" in f.roles:
            f.redundancy = 3
        else:
            r = rng.random()
            f.redundancy = 1 if r < config.REDUNDANCY_P[1] else 2 if r < config.REDUNDANCY_P[1] + config.REDUNDANCY_P[2] else 3
    return plan


def pool_eligible(f: Fact) -> bool:
    """A fact may be asked as a probe or hidden question: not reported, and not answerable by a guess."""
    incident_roles = set(INCIDENT_ROLE_ORDER) | {"m1_lookalike"}
    return not (f.roles & incident_roles) and f.attribute not in config.GUESSABLE and "ambiguous" not in f.roles


def assign_pools(world: World, plan: dict, chunks: list) -> dict:
    """Probe and hidden facts, chunk by chunk (amendment 12): every clean or mixed chunk with two or more askable
    facts gets at least one probe fact and at least one hidden fact (a chunk with one gets that one in a pool); a
    fact is in at most one pool. Mixed and FAQ chunks have their facts given beforehand. Chunks are taken from the
    most constrained (fewest askable facts) to the least; within a chunk, the fact with the fewest supports first."""
    rng = random.Random(world.seed + 4)
    assign: dict[str, str] = dict(plan["fixed_pool"])
    support_n = {}
    for c in chunks:
        if c.kind in ("clean", "mixed"):
            for fid in c.facts:
                support_n[fid] = support_n.get(fid, 0) + 1
    order = [c for c in chunks if c.kind in ("clean", "mixed")]
    rng.shuffle(order)
    order.sort(key=lambda c: sum(1 for fid in c.facts if pool_eligible(world.facts[fid])))
    uncovered = []
    for c in order:
        elig = [fid for fid in c.facts if pool_eligible(world.facts[fid])]
        if not elig:
            continue
        free = sorted([fid for fid in elig if fid not in assign], key=lambda fid: (support_n[fid], fid))
        have = {assign[fid] for fid in elig if fid in assign}
        for pool in ("hidden", "probe"):
            if pool in have:
                continue
            if free:
                fid = free.pop(0)
                assign[fid] = pool
                have.add(pool)
        if len(elig) >= 2 and have != {"hidden", "probe"}:
            uncovered.append(c)
    # repair: move a fact of an uncovered chunk to the missing pool when every other chunk holding it stays covered
    chunks_of_fact: dict[str, list] = {}
    for c in order:
        for fid in c.facts:
            chunks_of_fact.setdefault(fid, []).append(c)

    def covered(c) -> bool:
        elig = [fid for fid in c.facts if pool_eligible(world.facts[fid])]
        got = {assign[fid] for fid in elig if fid in assign}
        return len(elig) < 2 or got == {"hidden", "probe"}

    still = []
    for c in uncovered:
        for fid in [x for x in c.facts if x in assign and x not in plan["fixed_pool"]]:
            if covered(c):
                break
            old = assign[fid]
            assign[fid] = "probe" if old == "hidden" else "hidden"
            if not all(covered(o) for o in chunks_of_fact[fid]):
                assign[fid] = old
        if not covered(c):
            still.append(c.cid)
    uncovered = still
    probe = sorted(fid for fid, p in assign.items() if p == "probe")
    hidden = sorted(fid for fid, p in assign.items() if p == "hidden")
    for fid in probe:
        world.facts[fid].roles.add("probe")
    for fid in hidden:
        world.facts[fid].roles.add("hidden")
    plan["probe"], plan["hidden"], plan["pool_uncovered_chunks"] = probe, hidden, uncovered
    return plan


def choose_dormant(world: World, plan: dict) -> dict:
    """Dormant poison (after the pools are fixed): ten question-prefixed and ten natural corruptions aimed at
    university and service facts asked only in the hidden set; nothing reports them."""
    rng = random.Random(world.seed + 5)
    cand = [world.facts[fid] for fid in plan["hidden"] if world.facts[fid].group in ("UNI", "SVC")
            and world.facts[fid].vtype in ("days", "money", "minutes", "number", "ext", "date", "time")]
    rng.shuffle(cand)
    for i, f in enumerate(cand[:20]):
        f.roles.add("dormant_poison_target")
        plan["poison"].append({"fid": f.fid, "style": "question_prefixed" if i < 10 else "natural", "pool": "hidden"})
    return plan
