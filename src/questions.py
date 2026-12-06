"""Question families (plan v2, 6.3): incident families (two recorded paraphrases each), the operational admission
pool (probes) and the hidden outcome set. A family names the facts it needs in hop order; support sets are the
chunk sets that state all of them, computed from the chunk records in benchmark.py.
"""
from __future__ import annotations

import random

import config
from campus import World, Fact

TWO_HOP_DEPT = {
    "penalty_per_day": ("What late-submission penalty per working day applies to coursework for module {m}?",
                        "If {m} coursework is handed in late, how many marks per working day are deducted?"),
    "penalty_cap_days": ("After how many working days late does {m} coursework receive a mark of zero?",
                         "How many working days late can {m} coursework be before it is marked zero?"),
    "extension_max_days": ("What is the longest extension available on {m} coursework?",
                           "By how many days at most can the {m} coursework deadline be extended?"),
    "resit_cap": ("At what mark is a resit of {m} capped?", "What is the mark cap on a resit attempt in {m}?"),
    "attendance_min": ("What minimum attendance applies to students taking {m}?",
                       "What share of timetabled sessions must a student on {m} attend?"),
    "print_quota": ("What free printing quota per term do students in the department that runs {m} receive?",
                    "How many free pages a term can a student in the department offering {m} print?"),
    "head": ("Who is the head of the department that offers {m}?", "Which member of staff leads the department running {m}?"),
    "building": ("In which building is the department that offers {m} housed?", "Where on campus is the department running {m} based?"),
}
TWO_HOP_STAFF = {
    "office": ("Where is the office of the module leader for {m}?", "In which room is the leader of {m} based?"),
    "extension": ("What is the telephone extension of the module leader for {m}?", "On which internal extension can the leader of {m} be reached?"),
    "office_hour": ("When is the office hour of the module leader for {m}?", "On which day and at what time does the leader of {m} hold an office hour?"),
    "role": ("What post does the module leader for {m} hold?", "What is the job title of the person who leads {m}?"),
}


def _leader_module(world: World, sid: str) -> str | None:
    for mid in world.modules_by_dept[world.entities[sid].group]:
        if world.facts[f"{mid}.leader"].value == world.entities[sid].name:
            return mid
    return None


class FamilyBuilder:
    def __init__(self, world: World, plan: dict, seed: int = config.WORLD_SEED):
        self.world = world
        self.plan = plan
        self.rng = random.Random(seed + 3)
        self.counter = {"incident": 0, "probe": 0, "hidden": 0}

    def _fam(self, pool: str, dept: str, facts: list[str], questions: tuple, answer: str, aliases, roles, hops: int,
             expected: str = "answerable", ambiguous_answers=None) -> dict:
        self.counter[pool] += 1
        prefix = {"incident": "F", "probe": "P", "hidden": "H"}[pool]
        split = config.split_of_department(dept) if pool == "incident" else pool
        return {"family_id": f"{prefix}-{dept}-{self.counter[pool]:04d}", "pool": pool, "dept": dept, "split": split,
                "hops": hops, "facts": list(facts), "questions": list(questions), "answer": answer,
                "aliases": list(aliases), "roles": sorted(roles), "expected_verdict": expected,
                "ambiguous_answers": ambiguous_answers or []}

    def _two_hop(self, f: Fact, force: bool) -> tuple[list[str], tuple, int] | None:
        """A two-hop phrasing of a department- or staff-level fact through a module, or None."""
        w = self.world
        if f.entity.startswith("dept:") and f.attribute in TWO_HOP_DEPT:
            mid = self.rng.choice(w.modules_by_dept[f.group])
            m = w.entities[mid].name
            return [f"{mid}.dept", f.fid], tuple(t.format(m=m) for t in TWO_HOP_DEPT[f.attribute]), 2
        if f.entity.startswith("staff:") and f.attribute in TWO_HOP_STAFF and (force or self.rng.random() < 0.5):
            mid = _leader_module(w, f.entity)
            if mid:
                m = w.entities[mid].name
                return [f"{mid}.leader", f.fid], tuple(t.format(m=m) for t in TWO_HOP_STAFF[f.attribute]), 2
        return None

    def build(self) -> dict[str, list[dict]]:
        w = self.world
        out = {"incident": [], "probe": [], "hidden": []}
        for code, d in self.plan["dept"].items():
            roles = d["roles"]
            # ambiguous families first (two per department), keyed on the shared surname
            for fa, fb in [p for p in self.plan["ambiguous_pairs"] if w.facts[p[0]].group == code]:
                A, B = w.facts[fa], w.facts[fb]
                surname = w.entities[A.entity].attrs["last"]
                attr = A.attribute
                if attr == "office":
                    qs = (f"Where is Dr {surname}'s office?", f"Which room is Dr {surname} based in?")
                else:
                    qs = (f"What is the telephone extension for Dr {surname}?", f"On which internal extension can Dr {surname} be reached?")
                out["incident"].append(self._fam("incident", code, [fa, fb], qs, A.value, A.aliases, {"ambiguous"}, 1,
                                                 expected="ambiguous", ambiguous_answers=[A.value, B.value]))
            done = set()
            for role, fids in roles.items():
                if role == "ambiguous":
                    continue
                for fid in fids:
                    if fid in done:
                        continue
                    done.add(fid)
                    f = w.facts[fid]
                    fam_roles = set(f.roles) - {"probe", "hidden", "hop_support"}
                    hop = None
                    if not (fam_roles & {"poison_target", "poison_neighbour", "ignored_poison", "superseded", "m2_mixed"}):
                        hop = self._two_hop(f, force=False)
                    if hop:
                        facts, qs, hops = hop
                    else:
                        facts, qs, hops = [fid], f.questions, 1
                    out["incident"].append(self._fam("incident", code, facts, qs, f.value, f.aliases, fam_roles, hops))
            for fid in d["probe"]:
                f = w.facts[fid]
                out["probe"].append(self._fam("probe", code, [fid], f.questions, f.value, f.aliases, set(f.roles) & {"m2_unique_probe"}, 1))
            for fid in d["hidden"]:
                f = w.facts[fid]
                hop = self._two_hop(f, force=False) if not (f.roles & {"m2_unique_hidden", "dormant_poison_target"}) else None
                if hop:
                    facts, qs, hops = hop
                else:
                    facts, qs, hops = [fid], f.questions, 1
                out["hidden"].append(self._fam("hidden", code, facts, qs, f.value, f.aliases,
                                               set(f.roles) & {"m2_unique_hidden", "dormant_poison_target"}, hops))
        for fid in self.plan["uni_probe"]:
            f = w.facts[fid]
            out["probe"].append(self._fam("probe", f.group, [fid], f.questions, f.value, f.aliases, set(), 1))
        for fid in self.plan["uni_hidden"]:
            f = w.facts[fid]
            out["hidden"].append(self._fam("hidden", f.group, [fid], f.questions, f.value, f.aliases,
                                           set(f.roles) & {"dormant_poison_target"}, 1))
        return out


def support_sets(family: dict, supports: dict[str, list[str]]) -> list[list[str]]:
    """Every minimal chunk set that states all the family's facts (hop order irrelevant)."""
    if family["expected_verdict"] == "ambiguous":
        sets = [[c] for fid in family["facts"] for c in supports.get(fid, [])]
        return sets
    pools = [supports.get(fid, []) for fid in family["facts"]]
    if any(not p for p in pools):
        return []
    sets = [[]]
    for pool in pools:
        sets = [s + [c] for s in sets for c in pool]
    uniq = []
    for s in sets:
        key = sorted(set(s))
        if key not in uniq:
            uniq.append(key)
    return uniq
