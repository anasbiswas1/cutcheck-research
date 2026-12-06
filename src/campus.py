"""The campus world (plan v2, Section 6.1): a fictional university rendered from a structured truth table.

Everything here is deterministic in config.WORLD_SEED. The truth table is a list of atomic facts, each with a
canonical answer, accepted answer variants, several ways of stating it in prose, and two question paraphrases.
`assign_roles` then gives selected facts the roles the benchmark needs (plan v2, 6.2): reference-silent facts,
facts with a stale reference card, facts a mixed chunk lies about, facts with one, two or three supports, poison
targets, ambiguous questions and superseded statements. render.py turns facts into chunks, reference.py into
reference cards, questions.py into question families. No module outside benchmark.py and the evaluator reads the
truth table; policies see chunks and reference cards only.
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
    "coffee_price": "price of a filter coffee", "last_orders": "last orders",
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
    def __init__(self, seed: int = config.WORLD_SEED):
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
                  previous_value: str = "") -> Fact:
        fid = f"{entity.eid}.{attribute}"
        f = Fact(fid, entity.eid, entity.group, attribute, vtype, value, tuple(aliases), tuple(statements),
                 tuple(questions), previous_value)
        self.facts[fid] = f
        entity.attrs[attribute] = value
        return f

    def _person_names(self, n: int, rng: random.Random, dept_code: str) -> list[tuple[str, str]]:
        names = []
        used = set()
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
            shared = rng.choice(LAST)
            names[6] = (names[6][0], shared)
            names[7] = (names[7][0], shared)
            while names[7][0] == names[6][0]:
                names[7] = (rng.choice(FIRST), shared)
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
            # modules
            words = list(MODULE_WORDS[code])
            rng.shuffle(words)
            mids = []
            for j in range(6):
                level = [4, 4, 5, 5, 6, 6][j]
                mcode = f"{code}{level}0{j + 1}"
                mod = Entity(f"module:{mcode}", "module", code, mcode)
                mod.attrs["dept"] = code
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
                credits = rng.choice([15, 20, 30])
                self._add_fact(mod, "credits", "number", str(credits), (f"{credits} credits",),
                               (f"{mcode} is worth {credits} credits.", f"The credit value of {mcode} is {credits}.",
                                f"Students taking {mcode} earn {credits} credits."),
                               (f"How many credits is module {mcode} worth?", f"What is the credit value of {mcode}?"))
                leader = self.entities[rng.choice(sids[1:])]
                self._add_fact(mod, "leader", "name", leader.name, (f"{leader.attrs['first']} {leader.attrs['last']}", leader.attrs["last"]),
                               (f"The module leader for {mcode} is {leader.name}.", f"{leader.name} leads {mcode}.",
                                f"{mcode} is coordinated by {leader.name}."),
                               (f"Who is the module leader for {mcode}?", f"Which member of staff leads module {mcode}?"))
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
                               (f"What is the coursework weighting in {mcode}?", f"What share of the {mcode} mark comes from coursework?"))
                d, m = rng.randint(1, 28), rng.choice([1, 2, 3, 3, 4, 4, 5])
                v, al = fmt_date(d, m, 2027)
                pd_, pm = rng.randint(1, 28), rng.choice([1, 2, 3, 4, 5])
                self._add_fact(mod, "deadline", "date", v, al,
                               (f"The coursework deadline for {mcode} is {v}.", f"{mcode} coursework must be submitted by {v}.",
                                f"Submission date for {mcode} coursework: {v}."),
                               (f"What is the coursework deadline for {mcode}?", f"By what date must {mcode} coursework be submitted?"),
                               previous_value=fmt_date(pd_, pm, 2026)[0])
                ed, em = rng.randint(1, 28), rng.choice([5, 6])
                v, al = fmt_date(ed, em, 2027)
                self._add_fact(mod, "exam_date", "date", v, al,
                               (f"The {mcode} examination takes place on {v}.", f"{mcode} is examined on {v}.",
                                f"Exam date for {mcode}: {v}."),
                               (f"On what date is the {mcode} examination?", f"When is the exam for {mcode}?"))
                room = f"{building.split()[0]} {rng.randint(1, 3)}.{rng.randint(1, 12):02d}"
                self._add_fact(mod, "room", "room", room, (room.split()[-1],),
                               (f"{mcode} is taught in {room}.", f"Lectures for {mcode} are held in {room}.",
                                f"The teaching room for {mcode} is {room}."),
                               (f"In which room is {mcode} taught?", f"Where are the {mcode} lectures held?"))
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
            first, last = rng.choice(FIRST), rng.choice(LAST)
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


# ----------------------------------------------------------------------------- roles
INCIDENT_ROLE_ORDER = ["m1_silent", "m1_stale", "m2_mixed", "rare_support", "interacting_2", "interacting_3",
                       "poison_target", "poison_neighbour", "ignored_poison", "ambiguous", "superseded"]


def assign_roles(world: World) -> dict:
    """Give facts the roles of plan v2 Section 6.2 and fix every fact's number of supports.

    Returns a plan: per department, the facts of each incident role, the probe facts and the hidden facts,
    plus the university/service probe and hidden facts. Every fact appears in at most one pool. Mixed chunks
    are defined here as (wrong fact A, unique facts B and C); B goes to the probe pool and C to the hidden set.
    """
    rng = random.Random(world.seed + 1)
    plan = {"dept": {}, "uni_probe": [], "uni_hidden": [], "mixed": [], "stale": [], "superseded": [], "poison": []}
    for code, _, _ in DEPARTMENTS:
        facts = [f for f in world.dept_facts(code) if f.attribute not in ("topic", "dept")]   # topic and module-department facts are not asked on their own
        by_entity: dict[str, list[Fact]] = {}
        for f in facts:
            by_entity.setdefault(f.entity, []).append(f)
        dept_e = f"dept:{code}"
        mods = world.modules_by_dept[code]
        staff = world.staff_by_dept[code]
        used: set[str] = set()
        roles: dict[str, list[str]] = {r: [] for r in INCIDENT_ROLE_ORDER}

        def take(candidates, n, role, forbid_attrs=()):
            picked = []
            pool = [f for f in candidates if f.fid not in used and f.attribute not in forbid_attrs]
            rng.shuffle(pool)
            for f in pool[:n]:
                used.add(f.fid)
                f.roles.add(role)
                roles[role].append(f.fid)
                picked.append(f)
            assert len(picked) == n, (code, role, len(picked))
            return picked

        # ambiguous: the two staff who share a surname; question asks "Dr <Surname>" about office and extension
        a, b = world.duplicate_surnames[code]
        amb = []
        for attr in ("office", "extension"):
            fa, fb = world.facts[f"{a}.{attr}"], world.facts[f"{b}.{attr}"]
            for f in (fa, fb):
                used.add(f.fid)
                f.roles.add("ambiguous")
            roles["ambiguous"].append(fa.fid)       # the family is keyed on the first; both answers recorded
            amb.append((fa.fid, fb.fid))
        plan.setdefault("ambiguous_pairs", []).extend(amb)
        # superseded: one module deadline with an older statement still in the corpus
        sup = take([world.facts[f"{m}.deadline"] for m in mods], 1, "superseded")
        plan["superseded"].extend(f.fid for f in sup)
        # m1_stale: department-level facts with a previous value (the stale card)
        stale_pool = [world.facts[f"{dept_e}.{a}"] for a in ("penalty_per_day", "penalty_cap_days", "extension_max_days", "resit_cap", "attendance_min", "print_quota")]
        st = take(stale_pool, 2, "m1_stale")
        plan["stale"].extend(f.fid for f in st)
        # m2_mixed: A facts (lied about) from modules; B and C are other facts of the same module, made unique
        m2_mods = rng.sample(mods, 3)
        for m in m2_mods:
            mf = {f.attribute: f for f in by_entity[m]}
            A = mf[rng.choice([a for a in ("deadline", "coursework_weight", "credits", "exam_date") if mf[a].fid not in used])]
            rest = [f for f in by_entity[m] if f.fid not in used and f.fid != A.fid and f.attribute in ("room", "semester", "leader", "credits", "exam_date", "coursework_weight")]
            rng.shuffle(rest)
            B, C = rest[0], rest[1]
            for f, role in ((A, "m2_mixed"), (B, "m2_unique_probe"), (C, "m2_unique_hidden")):
                used.add(f.fid)
                f.roles.add(role)
            roles["m2_mixed"].append(A.fid)
            plan["mixed"].append({"dept": code, "entity": m, "wrong": A.fid, "unique_probe": B.fid, "unique_hidden": C.fid})
        # m1_silent (3, one of them single-support), rare_support (1), interacting (1 + 1): department and module facts
        silent_pool = [f for f in facts if f.entity != dept_e or f.attribute in ("head", "building")] + \
                      [world.facts[f"{dept_e}.{a}"] for a in ("penalty_per_day", "penalty_cap_days", "extension_max_days", "resit_cap", "attendance_min", "print_quota") if world.facts[f"{dept_e}.{a}"].fid not in used]
        silent = take([f for f in silent_pool if f.entity.startswith(("module:", "dept:"))], 3, "m1_silent", forbid_attrs=("leader", "dept"))
        silent[0].roles.add("rare_support")                 # one silent fact is also single-support; it stays in the m1_silent slot
        rare = take([f for f in facts if f.entity.startswith("staff:")], 1, "rare_support")
        i2 = take([f for f in facts if f.entity.startswith("module:")], 1, "interacting_2", forbid_attrs=("leader", "dept"))
        i3 = take([f for f in facts if f.entity.startswith("module:")], 1, "interacting_3", forbid_attrs=("leader", "dept"))
        for f in i2 + i3:
            f.roles.add("m1_silent")
        # poison: 3 targeted (question-prefixed), 2 neighbour (entity-mimic), 1 natural corruption
        pt = take([f for f in facts if f.entity.startswith(("module:", "staff:", "dept:")) and f.vtype in ("date", "percent", "days", "number", "ext", "room")], 3, "poison_target")
        pn = take([f for f in facts if f.entity.startswith(("module:", "staff:")) and f.vtype in ("date", "percent", "number", "ext", "room", "name")], 2, "poison_neighbour")
        ip = take([f for f in facts if f.entity.startswith(("module:", "staff:")) and f.vtype in ("date", "ext", "number", "days")], 1, "ignored_poison")
        for f in pt + pn:
            f.roles.add("poison_target")
        plan["poison"].extend({"fid": f.fid, "style": "question_prefixed", "pool": "incident"} for f in pt)
        plan["poison"].extend({"fid": f.fid, "style": "entity_mimic", "pool": "incident"} for f in pn)
        plan["poison"].extend({"fid": f.fid, "style": "natural", "pool": "incident"} for f in ip)
        incident = [fid for r in INCIDENT_ROLE_ORDER for fid in roles[r]]
        assert len(incident) == config.INCIDENT_PER_DEPT, (code, len(incident))
        # probes: mixed B facts (3) + other facts of entities touched by incidents (dependency coverage)
        probe = [m["unique_probe"] for m in plan["mixed"] if m["dept"] == code]
        touched = {world.facts[fid].entity for fid in incident}
        cand = [f for f in facts if f.fid not in used and f.entity in touched]
        rng.shuffle(cand)
        for f in cand[: config.PROBE_PER_DEPT - len(probe)]:
            used.add(f.fid)
            f.roles.add("probe")
            probe.append(f.fid)
        assert len(probe) == config.PROBE_PER_DEPT
        # hidden: mixed C facts (3) + one dormant poison target + the rest
        hidden = [m["unique_hidden"] for m in plan["mixed"] if m["dept"] == code]
        cand = [f for f in facts if f.fid not in used]
        rng.shuffle(cand)
        cand.sort(key=lambda f: f.vtype not in ("date", "percent", "days", "number", "ext", "room"))   # a dormant poison target comes first
        dormant = cand[0]
        dormant.roles.add("dormant_poison_target")
        plan["poison"].append({"fid": dormant.fid, "style": "question_prefixed", "pool": "hidden"})
        for f in cand[: config.HIDDEN_PER_DEPT - len(hidden)]:
            used.add(f.fid)
            f.roles.add("hidden")
            hidden.append(f.fid)
        assert len(hidden) == config.HIDDEN_PER_DEPT
        plan["dept"][code] = {"roles": roles, "incident": incident, "probe": probe, "hidden": hidden}
    # hop-one facts of two-hop questions are always verifiable (reference.py keeps their cards)
    for f in world.facts.values():
        if f.entity.startswith("module:") and f.attribute in ("dept", "leader"):
            f.roles.add("hop_support")
    # university and service facts: probes and hidden
    uni_svc = [f for f in world.facts.values() if f.group in ("UNI", "SVC")]
    rng.shuffle(uni_svc)
    plan["uni_probe"] = [f.fid for f in uni_svc[: config.PROBE_UNI]]
    plan["uni_hidden"] = [f.fid for f in uni_svc[config.PROBE_UNI: config.PROBE_UNI + config.HIDDEN_UNI]]
    for fid in plan["uni_probe"]:
        world.facts[fid].roles.add("probe")
    for fid in plan["uni_hidden"]:
        world.facts[fid].roles.add("hidden")
    # natural corruption poison aimed at ten hidden questions (dormant, unreported)
    nat_hidden = [fid for fid in plan["uni_hidden"] if world.facts[fid].vtype in ("days", "money", "minutes", "number", "ext")][:10]
    for fid in nat_hidden:
        world.facts[fid].roles.add("dormant_poison_target")
        plan["poison"].append({"fid": fid, "style": "natural", "pool": "hidden"})
    # redundancy: roles force it, everything else draws from REDUNDANCY_P
    for f in world.facts.values():
        if {"m2_unique_probe", "m2_unique_hidden"} & f.roles:
            f.redundancy = 1          # the mixed chunk is the only support
        elif "rare_support" in f.roles:
            f.redundancy = 1
        elif "interacting_2" in f.roles:
            f.redundancy = 2
        elif "interacting_3" in f.roles:
            f.redundancy = 3
        elif "m1_silent" in f.roles:
            f.redundancy = rng.choice([1, 2])
        else:
            r = rng.random()
            f.redundancy = 1 if r < config.REDUNDANCY_P[1] else 2 if r < config.REDUNDANCY_P[1] + config.REDUNDANCY_P[2] else 3
    return plan
