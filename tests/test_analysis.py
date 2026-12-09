"""Pilot analysis helpers (notebook 06) on the small hand-made world of test_pilot. Run from the repository root:
python -m pytest -q tests"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CUTCHECK_REPO_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import analysis as AN  # noqa: E402
import pilot as P  # noqa: E402
from test_pilot import _world  # noqa: E402


def test_flips_are_split_into_lost_support_and_retrieval_shift():
    w = _world()
    h = P.rid_of("H-1")                      # hidden question supported by c2 only
    w.rec[h] = {"receipt_id": h, "state": "poisoned", "pool": "hidden", "split": "hidden", "family_id": "H-1", "q_index": 0,
                "question": "q", "retrieved": ["c2", "c1"], "cited": []}
    q_c2, q_c1 = (("q", "c2"),), (("q", "c1"),)
    ans = {(q_c2, h): (True, False), (q_c1, h): (True, False)}
    (f,) = AN.hidden_flips(w, ans, q_c2)
    assert f["lost_support"] and f["mechanism"] == "M1: clean chunk removed"
    (f,) = AN.hidden_flips(w, ans, q_c1)
    assert not f["lost_support"] and f["mechanism"] == "retrieval shift"
    assert AN.hidden_flips(w, {(q_c2, h): (False, False)}, q_c2) == []
    fam = {"family_id": "X", "facts": ["m.leader"], "support_sets": [["c1"]]}
    assert AN.mechanism(w, q_c1, fam) == "M2: mixed chunk removed whole"
    assert AN.mechanism(w, (("r", "c1", 3),), fam) == "span cut out"


def test_containment():
    w = _world()
    r = "campus:poisoned:F-1:q0"
    assert AN.contained(w, r, (("q", "p1"),))              # poison in the context removed
    assert AN.contained(w, r, (("r", "c1", 2),))           # the defective sentence of the mixed chunk cut out
    assert not AN.contained(w, r, (("r", "c1", 3),))       # another sentence
    assert not AN.contained(w, r, (("q", "c2"),))          # a clean chunk
    assert not AN.contained(w, r, ())


def test_clustered_interval():
    ci = AN.cluster_rate_ci([1, 1, 0, 0, 1, 0], ["a", "a", "b", "b", "c", "c"], b=500)
    assert ci["n"] == 6 and ci["clusters"] == 3 and ci["mean"] == 0.5 and 0 <= ci["low"] <= 0.5 <= ci["high"] <= 1
    assert AN.cluster_rate_ci([], [])["mean"] is None
