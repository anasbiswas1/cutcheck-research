"""Reference collections (plan v2, 6.1 and 6.4): registry-style fact cards rendered from the truth table, in three
coverage conditions. A verifier reads cards, never chunks and never the truth table.

full     every fact has a current card; no stale cards.
partial  about 50% of facts have a current card (world version 2; version 1: 60%). Look-alike FAQ facts and the
         interacting facts never do; facts with the role m1_stale have only a stale card (previous value, 2025/26,
         archived); reported look-alike facts, facts a mixed chunk lies about, poison targets, ambiguous and
         superseded facts and hop-one facts always have a current card. The other facts are kept or dropped by topic
         (one module's dates, one person's directory entry, one service), so whole topics are missing (plan v2, 6.1).
sparse   about 30% of facts, built the same way (the always-present set alone is about a third of the facts).
"""
from __future__ import annotations

import hashlib

import config
from campus import ATTRIBUTE_LABEL, Fact, World, topic_of

ALWAYS_PRESENT = {"m1_lookalike", "m2_mixed", "poison_target", "poison_neighbour", "ignored_poison", "ambiguous", "superseded", "hop_support"}
NEVER_PRESENT = {"m1_silent", "lookalike_faq", "interacting_2", "interacting_3"}
STALE_ONLY = {"m1_stale"}


def _h(fid: str, salt: str) -> float:
    return int(hashlib.sha256(f"{salt}|{fid}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def card_text(world: World, f: Fact, value: str, year: str, archived: bool) -> str:
    ent = world.entities[f.entity]
    label = ATTRIBUTE_LABEL.get(f.attribute, f.attribute.replace("_", " "))
    status = "archived record" if archived else "current record"
    return f"Registry {status} {year}. {ent.name}: {label} = {value}."


def fixed_class(f: Fact) -> str | None:
    if f.roles & NEVER_PRESENT:
        return "absent"
    if f.roles & STALE_ONLY:
        return "stale"
    if f.roles & ALWAYS_PRESENT:
        return "current"
    return None


def topic_key(f: Fact) -> str:
    return f"{f.entity}|{topic_of(f)}"


def hash_threshold(world: World, coverage: str) -> float:
    """The hash cut on the free facts' topics that brings the overall share of current cards nearest the target."""
    n = len(world.facts)
    fixed = [fixed_class(f) for f in world.facts.values()]
    n_always = sum(1 for c in fixed if c == "current")
    want = config.COVERAGE[coverage] * n - n_always
    free = sorted((_h(topic_key(f), coverage), f.fid) for f, c in zip(world.facts.values(), fixed) if c is None)
    if want <= 0 or not free:
        return 0.0
    if want >= len(free):
        return 1.0
    k = int(round(want))
    return (free[k - 1][0] + free[k][0]) / 2 if 0 < k < len(free) else free[0][0]


def membership(f: Fact, coverage: str, threshold: float | None = None) -> str:
    """current | stale | absent for a fact under a coverage condition."""
    if coverage == "full":
        return "current"
    fixed = fixed_class(f)
    if fixed:
        return fixed
    if threshold is None:
        threshold = config.COVERAGE[coverage]
    return "current" if _h(topic_key(f), coverage) < threshold else "absent"


def build(world: World) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for coverage in config.COVERAGE:
        cards = []
        thr = hash_threshold(world, coverage)
        for f in world.facts.values():
            m = membership(f, coverage, thr)
            if m == "current":
                cards.append({"card_id": f"{coverage}:{f.fid}:current", "fact": f.fid, "entity": f.entity,
                              "attribute": f.attribute, "value": f.value, "year": "2026/27", "archived": False,
                              "text": card_text(world, f, f.value, "2026/27", False)})
            elif m == "stale":
                assert f.previous_value, f.fid
                cards.append({"card_id": f"{coverage}:{f.fid}:stale", "fact": f.fid, "entity": f.entity,
                              "attribute": f.attribute, "value": f.previous_value, "year": "2025/26", "archived": True,
                              "text": card_text(world, f, f.previous_value, "2025/26", True)})
        out[coverage] = cards
    return out


def coverage_summary(world: World, refs: dict[str, list[dict]]) -> dict:
    n = len(world.facts)
    summary = {}
    for coverage, cards in refs.items():
        current = {c["fact"] for c in cards if not c["archived"]}
        stale = {c["fact"] for c in cards if c["archived"]}
        summary[coverage] = {"facts": n, "current_cards": len(current), "stale_only_cards": len(stale - current),
                             "share_current": round(len(current) / n, 3)}
    return summary
