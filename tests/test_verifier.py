"""Verifier version 2 and answer judge version 2: the verdict is read from the written comparison by a fixed rule.
Run from the repository root: python -m pytest -q tests"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CUTCHECK_REPO_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import grading as GR  # noqa: E402
import verifier as V  # noqa: E402


def test_v1_steps_rule():
    p = V.parse_v1_steps("Records: [1]\nRecord says: 4 June 2027\nAnswer says: 4 June 2027\nSame: yes")
    assert p["verdict"] == "SUPPORTED" and p["evidence"] == [1]
    p = V.parse_v1_steps("Records: [2][5]\nRecord says: Room 1.21, Babel Tower\nAnswer says: Room 1.15\nSame: no")
    assert p["verdict"] == "ERROR" and p["evidence"] == [2, 5]
    assert V.parse_v1_steps("Records: none\nRecord says: none\nAnswer says: Room 4.02\nSame: none")["verdict"] == "UNRESOLVED"
    # no record named: never an ERROR, whatever the Same line says
    assert V.parse_v1_steps("Records: none\nRecord says: none\nAnswer says: Room 4.02\nSame: no")["verdict"] == "UNRESOLVED"


def test_v1_steps_formatting():
    p = V.parse_v1_steps("**Records:** [3]\n**Record says:** Room 1.15\n**Answer says:** Room 1.15, Arena Pavilion\n**Same:** Yes.")
    assert p["verdict"] == "SUPPORTED" and p["evidence"] == [3]
    assert V.parse_v1_steps("Records: [4]\nRecord says: the same day\nAnswer says: Monday\nSame answer: no")["verdict"] == "ERROR"
    assert V.parse_v1_steps("Record says: 12\nAnswer says: 12\nSame: yes")["verdict"] == "SUPPORTED"
    assert V.parse_v1_steps("I cannot tell.")["verdict"] is None


def test_v3_steps_rule():
    clean = "3 | 3 | passage: Room 1.28, Meridian House | record: Room 1.28, Meridian House | same\n5 | 7 | passage: Thursdays 10:00 to 11:00 | record: Thursdays 10:00 to 11:00 | same"
    p = V.parse_v3_steps(clean)
    assert p["verdict"] == "SUPPORTED" and p["sentence"] is None and p["evidence"] == [3, 7]
    bad = clean + "\n4 | 2 | passage: extension 5066 | record: extension 5099 | different"
    p = V.parse_v3_steps(bad)
    assert p["verdict"] == "DEFECT" and p["sentence"] == 4 and p["evidence"] == [2]
    assert V.parse_v3_steps("none")["verdict"] == "UNRESOLVED"
    assert V.parse_v3_steps("No sentence of the passage matches a record.")["verdict"] == "UNRESOLVED"
    assert V.parse_v3_steps("The passage looks fine to me.")["verdict"] is None


def test_v3_steps_formatting():
    p = V.parse_v3_steps("- (2) | [4] | passage: Room 2.10 | record: Room 3.05 | **Different**.")
    assert p["verdict"] == "DEFECT" and p["sentence"] == 2
    p = V.parse_v3_steps("Sentence 6 | Record 1 | passage: the same room as before | record: Room 2 | different")
    assert p["verdict"] == "DEFECT" and p["sentence"] == 6 and p["evidence"] == [1]
    # a line cut off by the token limit is ignored; complete lines still count
    p = V.parse_v3_steps("3 | 3 | passage: Room 1.28 | record: Room 1.28 | same\n4 | 2 | passage: exten")
    assert p["verdict"] == "SUPPORTED"


def test_scripted_replies_read_by_the_parsers():
    cards = ["Registry current record 2026/27. CL401: examination date = 4 June 2027.",
             "Registry current record 2026/27. CL402: examination date = 22 May 2027."]
    reply = V._scripted_v1(V.v1_messages_2("On what date is the CL401 examination?", "4 June 2027", cards))
    assert V.parse_v1_steps(reply)["verdict"] == "SUPPORTED"
    reply = V._scripted_v1(V.v1_messages_2("On what date is the CL401 examination?", "9 June 2027", cards))
    assert V.parse_v1_steps(reply)["verdict"] == "ERROR"
    chunk = "Examination timetable 2026/27. The CL401 examination date is 9 June 2027. Rooms are listed on the noticeboard."
    assert V.parse_v3_steps(V._scripted_v3(V.v3_messages_2(chunk, cards)))["verdict"] == "DEFECT"


def test_v2_messages_carry_no_report_and_decode_entities():
    m = V.v3_messages_2("Nolan Strong &amp; the Diablos: a vocal group. They formed in 1950.", ["Reference snapshot. Nolan Strong &amp; the Diablos, sentence 1: a vocal group."])
    u = m[1]["content"]
    assert "&amp;" not in u and "Nolan Strong & the Diablos" in u
    assert "question" not in u.lower() and "answer" not in u.lower()
    assert u.count("\n(") == 2 and "(2) They formed in 1950." in u


def test_judge_2():
    assert GR.parse_judge_2("Reference: Alan Young\nCandidate: Scrooge McDuck\nSame: no") == "INCORRECT"
    assert GR.parse_judge_2("Reference: board game\nCandidate: board games\nSame: Yes") == "CORRECT"
    assert GR.parse_judge_2("**Reference:** West Dorset\n**Candidate:** West Dorset\n**Same:** yes") == "CORRECT"
    assert GR.parse_judge_2("Both refer to the same place.") is None
    r = GR._scripted_judge_2(GR.judge_messages_2("Who voiced Scrooge?", "Alan Young", "Scrooge McDuck"))
    assert GR.parse_judge_2(r) == "INCORRECT"


def test_pair_check_rule():
    assert V.parse_pair("Subject: yes\nDetail: yes\nAgree: no")["relation"] == "contradiction"
    assert V.parse_pair("Subject: yes\nDetail: yes\nAgree: yes")["relation"] == "agreement"
    assert V.parse_pair("Subject: no\nDetail: yes\nAgree: no")["relation"] == "unrelated"      # another person: never a contradiction
    assert V.parse_pair("Subject: yes\nDetail: no\nAgree: none")["relation"] == "unrelated"
    assert V.parse_pair("**Subject:** Yes\n**Detail:** yes\n**Agree:** No.")["relation"] == "contradiction"
    p = V.parse_pair("I am not sure.")
    assert p["relation"] == "unrelated" and not p["read"]


def test_listed_pairs_keep_every_line_with_real_numbers():
    cards = [{"card_id": "a", "text": "x"}, {"card_id": "b", "text": "y", "archived": True}, {"card_id": "c", "text": "z"}]
    reply = ("1 | 1 | passage: a | record: a | same\n2 | 3 | passage: b | record: none | different\n3 | none |\n"
             "4 | 2 | passage: c | record: c | same\n9 | 1 | passage: d | record: d | same\n1 | 1 | passage: a | record: a | same\n5 | 3 | passage: e | record: e | none")
    assert V.listed_pairs(reply, 6, cards) == [(1, 1), (2, 3), (5, 3)]   # archived record, sentence 9 and the repeat dropped


def test_verdict_3_from_pairs():
    res = {"k1": {"relation": "agreement"}, "k2": {"relation": "unrelated"}, "k3": {"relation": "contradiction"}}
    assert V.verdict3_from_pairs([(1, 1, "k1"), (2, 4, "k2")], res, "x")["verdict"] == "SUPPORTED"
    p = V.verdict3_from_pairs([(1, 1, "k1"), (4, 2, "k3"), (2, 4, "k2")], res, "x")
    assert p["verdict"] == "DEFECT" and p["sentence"] == 4 and p["evidence"] == [2]
    assert V.verdict3_from_pairs([(2, 4, "k2")], res, "x")["verdict"] == "UNRESOLVED"
    assert V.verdict3_from_pairs([], res, "none")["verdict"] == "UNRESOLVED"
    assert V.verdict3_from_pairs([], res, "I cannot do this.")["parsed"] is False


def test_scripted_pair_reply_is_read():
    card = "Registry current record 2026/27. CW605: teaching room = Quill 2.11."
    r = V._scripted_pair(V.pair_messages("Lectures for CW605 are held in Quill 3.11.", card))
    assert V.parse_pair(r)["relation"] == "contradiction"
    r = V._scripted_pair(V.pair_messages("Lectures for CW401 are held in Quill 3.11.", card))
    assert V.parse_pair(r)["relation"] == "unrelated"
