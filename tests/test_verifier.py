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


def test_question_from_record():
    g = V.parse_qg("Question: What is the examination date of CL402?\nAnswer: 22 May 2027")
    assert g == {"question": "What is the examination date of CL402?", "answer": "22 May 2027"}
    assert V.parse_qg("**Question:** Where is Dr Ivo Haddad's office?\n**Answer:** Room 1.17, Arena Pavilion")["answer"] == "Room 1.17, Arena Pavilion"
    assert V.parse_qg("This record is about CL402.") is None
    assert V.parse_qg("Question: What is it?\nAnswer: none") is None


def test_answer_from_passage():
    p = V.parse_qa("Answer: 22 June 2027\nSentence: 2", 4)
    assert p == {"answer": "22 June 2027", "sentence": 2, "read": True}
    assert V.parse_qa("Answer: none\nSentence: none", 4) == {"answer": None, "sentence": None, "read": True}
    assert V.parse_qa("Answer: Not stated.\nSentence: none", 4)["answer"] is None
    assert V.parse_qa("Answer: Room 2.10\nSentence: 9", 4)["sentence"] is None          # no such sentence
    assert V.parse_qa("I cannot find it.", 4)["answer"] is None


def test_verdict_3_by_question_and_answer():
    import grading as GR
    chunk = "Examination timetable 2026/27. CL402 is examined on 22 June 2027. CL401 is examined on 4 June 2027."
    cards = [{"card_id": "c1", "text": "Registry current record 2026/27. CL402: examination date = 22 May 2027.", "fact": "f1"},
             {"card_id": "c2", "text": "Registry current record 2026/27. CL401: examination date = 4 June 2027.", "fact": "f2"},
             {"card_id": "c3", "text": "Registry archived record 2025/26. CL401: examination date = 5 June 2026.", "fact": "f2", "archived": True}]

    class R:
        by_id = {c["card_id"]: c for c in cards}
    refs = {"full": R}
    t = {"text": {"x1": chunk}}
    job = {"kind": "v3", "coverage": "full", "cid": "x1", "cards": ["c1", "c2", "c3"]}
    qg = {j["key"]: V.parse_qg(V._scripted_qg(j["messages"])) for j in V.qg_jobs([job], refs)}
    assert len(qg) == 2 and qg[cards[0]["text"]]["answer"] == "22 May 2027"           # the archived record is not asked
    qa = {j["key"]: V.parse_qa(V._scripted_qa(j["messages"]), 3) for j in V.qa_jobs(t, [job], refs, qg)}
    settled, judge = V.compare_jobs(qg, qa)
    assert list(settled.values()) == ["agreement"] and len(judge) == 1                 # CL401 agrees; CL402 goes to the judge
    rel = dict(settled)
    for j in judge:
        rel[j["key"]] = "agreement" if GR.parse_judge_2(GR._scripted_judge_2(j["messages"])) == "CORRECT" else "contradiction"
    p = V.verdict3_from_qa(job, t, refs, qa, rel)
    assert p["verdict"] == "DEFECT" and p["sentence"] == 2 and p["evidence"] == [1]


# replies of Llama-3.1-8B to the question-from-passage prompt, as stored in notebook 04d
REAL_QA = [("No answer \nNone", None, None), ("None\nNone", None, None), ("No answer\nNone", None, None), ("None \nNone", None, None),
           ("No\nNone", None, None), ("No answer.\nNone", None, None),
           ("No answer is available in the passage for the question about this course.\nNone", None, None),
           ("July 23, 2013\n(7)", "July 23, 2013", 7), ("Department of Quantitative Finance \nSentence: (2)", "Department of Quantitative Finance", 2),
           ("28 March 2027\n(2)", "28 March 2027", 2), ("Arthur James Ledger Hill \n\n(1)", "Arthur James Ledger Hill", 1),
           ("Mondays 15:00 to 16:00\n(5)", "Mondays 15:00 to 16:00", 5), ("semester 1\n(6)", "semester 1", 6),
           ("31 people were injured \n31", "31 people were injured", None), ("2690\n(2)", "2690", 2), ("King Duncan\nSentence: 3", "King Duncan", 3),
           ("1984 \n(2)", "1984", 2), ("Answer: 22 June 2027\nSentence: 2", "22 June 2027", 2), ("Answer: none\nSentence: none", None, None)]


def test_answer_from_passage_real_replies():
    for text, ans, sent in REAL_QA:
        p = V.parse_qa(text, 8)
        assert p["read"] and p["answer"] == ans and p["sentence"] == sent, (text, p)
    assert V.parse_qa("", 8)["read"] is False
    assert V.parse_qa("Northumberland\n(3)", 8)["answer"] == "Northumberland"       # an answer that starts with "No" is kept
    assert V.parse_qa("Norway\n(1)", 8)["answer"] == "Norway"


def test_version_5_checks():
    camp = "Registry current record 2026/27. CL504: module leader = Dr Oisin Rasmussen."
    assert V.record_subject(camp) == "CL504"
    assert V.record_subject("Reference snapshot. Bletchley, Milton Keynes, sentence 2: It is a town.") == "Bletchley, Milton Keynes"
    assert V.record_subject("Registry current record 2026/27. Dr Dalia Haddad: office = Room 1.15, Arena Pavilion.") == "Dr Dalia Haddad"
    other = "Modules. The module leader for LX504 is Dr Wren Holmgren. Rooms are on the board."
    same = "Modules. The module leader for CL504 is Dr Wren Holmgren. Rooms are on the board."
    assert not V.grounded(camp, other, 2) and V.grounded(camp, same, 2) and not V.grounded(camp, same, None)
    hp = "Reference snapshot. Blue Lagoon Local Nature Reserve, sentence 2: It covers 9 ha."
    assert V.grounded(hp, "Blue Lagoon Local Nature Reserve: The reserve is in Bletchley. It covers 12 ha.", 2)      # the heading names it
    assert V.same_wording("Thursday 09:00 to 10:00", "Thursdays 09:00 to 10:00")
    assert V.same_wording("Heritage Archaeology", "Department of Heritage Archaeology")
    assert not V.same_wording("22 May 2027", "22 June 2027") and not V.same_wording("", "x")
    for t in ("Dr Nikhil Lindgren's current position is not mentioned in the passage.", "Dr Lorcan Iqbal's post is not specified in the passage.",
              "The answer is not given in the passage.", "Sentence: (3)"):
        assert V.parse_qa(t + "\nNone", 6)["answer"] is None, t
    qa = {(same, camp): {"answer": "Dr Wren Holmgren", "sentence": 2, "read": True}, (other, camp): {"answer": "Dr Wren Holmgren", "sentence": 2, "read": True}}
    qg = {camp: {"question": "Who is the module leader for CL504?", "answer": "Dr Oisin Rasmussen"}}
    settled, jobs = V.compare_jobs_5(qg, qa)
    assert not settled and len(jobs) == 2
    rel = V.ground(qa, {j["key"]: "contradiction" for j in jobs})
    assert rel[(same, camp)] == "contradiction" and rel[(other, camp)] == "not grounded"


# ----------------------------------------------------------------------------- version 6 (amendment 13), real replies from notebook 05c
def test_version_6_answer_kinds():
    kinds = {"Extension 2350": "extension", "Room 1.21, Quill Annexe.": "room", "5 May 2027": "date", "Thursdays 14:00 to 15:00": "time",
             "100 per cent": "percent", "£3.20": "money", "10 days": "days", "28": "number", "Senior Lecturer.": "text",
             "the first semester": "number", "Ledger 2.09.": "room"}
    for a, k in kinds.items():
        assert V.answer_kind(a) == k, (a, V.answer_kind(a))
    assert V.same_kind("10 days", "28") and V.same_kind("Extension 6034", "6034") and not V.same_kind("Extension 2350", "Room 1.21")


def test_version_6_checks_on_05c_replies():
    rec = "Registry current record 2026/27. "
    # a reader that answers another detail of the person is no evidence
    assert V.check6(rec + "Professor Quentin Ganesan: office = Room 1.21, Quill Annexe.", "Room 1.21, Quill Annexe.", "Extension 2350", "contradiction") == "kind differs"
    # an answer that only names the person is no answer
    assert V.check6(rec + "Dr Wren Ganesan: post = Senior Lecturer.", "Senior Lecturer.", "Dr Wren Ganesan is a Dr.", "contradiction") == "names only the subject"
    assert V.check6(rec + "Dr Yusuf Moreau: post = Research Fellow.", "Research Fellow.", "Dr Yusuf Moreau is a staff member.", "contradiction") == "names only the subject"
    # the module code is not a title
    assert V.check6(rec + "BI616: title = Phylogenetics.", "Phylogenetics.", "BI616", "contradiction") == "kind differs"
    # numbers must match for "the same"
    assert V.check6(rec + "Dr Freya Ueda: telephone extension = extension 2669.", "Extension 2669.", "Internal extension 3669", "agreement") == "contradiction"
    assert V.check6(rec + "BI513: coursework deadline = 4 March 2027.", "4 March 2027.", "BI513 coursework must be submitted by 4 March 2027.", "agreement") == "agreement"
    assert V.check6(rec + "QF411: semester = 1.", "Semester 1.", "the first semester", "agreement") == "agreement"
    # a real contradiction stays one
    assert V.check6(rec + "HA606: credit value = 30 credits.", "30 credits.", "Students taking HA606 earn 40 credits.", "contradiction") == "contradiction"
    assert V.check6(rec + "Department of Marine Robotics: zero-mark days = 7 days.", "7 days.", "21", "contradiction") == "contradiction"
    # relations that are not a comparison pass through
    assert V.check6(rec + "X: y = z.", "z", None, "not grounded") == "not grounded"


def test_version_6_shows_the_records_of_every_sentence(tmp_path, monkeypatch):
    import config
    import retrieval as RT
    monkeypatch.setattr(config, "DATA", tmp_path)
    cards = [{"card_id": f"c{i}", "fact": f"f{i}", "text": t, "archived": False} for i, t in enumerate([
        "Registry current record 2026/27. HA606: credit value = 30 credits.",
        "Registry current record 2026/27. HA606: title = Ceramic Typology.",
        "Registry current record 2026/27. HA606: number of places = 45 places.",
        "Registry current record 2026/27. HA606: semester = 2.",
        "Registry current record 2026/27. HA605: title = Lithic Analysis.",
        "Registry current record 2026/27. MR606: title = Ocean Data Pipelines.",
        "Registry current record 2026/27. CL606: title = Climate Model Downscaling.",
        "Registry current record 2026/27. BI616: title = Phylogenetics."])]
    emb = RT.HashEmbedder()
    ri = V.RefIndex(cards, emb, RT.VectorCache(emb.name, "passage"), RT.VectorCache(emb.name, "query"))
    text = ("HA606, module update 2026/27: Department of Heritage Archaeology. Module HA606 is titled Ceramic Typology. "
            "Enrolment on HA606 is capped at 45 students. Teaching for HA606 takes place in semester 2. Students taking HA606 earn 40 credits.")
    t = {"text": {"mx-1": text}}
    r = {"receipt_id": "r1", "question": "What is the title of module HA606?", "answer": "Ceramic Typology", "retrieved": ["mx-1"]}
    j5 = [j for j in V.build_jobs(t, [r], {"full": ri}, k_q=1, k_c=1, version="2") if j["kind"] == "v3"][0]
    j6 = [j for j in V.build_jobs(t, [r], {"full": ri}, k_q=1, k_c=1, version="6", k_s=1) if j["kind"] == "v3"][0]
    assert set(j5["cards"]) <= set(j6["cards"]) and len(j6["cards"]) > len(j5["cards"])
    assert "c0" in j6["cards"]          # the record of the detail the chunk lies about is shown


def test_amendment_14_every_contradicted_sentence():
    """verdict3_from_qa lists every contradicted sentence; flagged_sentences rebuilds the list for rows of notebook
    05d from the committed passage-answer table, and its earliest sentence is the stored one."""
    chunk = "Staff update. Call Dr A on extension 1234. Dr A holds the post of Lecturer."
    cards = [{"card_id": "k1", "text": "Dr A: head = Dr B."}, {"card_id": "k2", "text": "Dr A: extension = 9999."},
             {"card_id": "k3", "text": "Dr A: post = Lecturer."}]

    class R:
        by_id = {c["card_id"]: c for c in cards}
    refs = {"full": R}
    t = {"text": {"x1": chunk}}
    job = {"kind": "v3", "coverage": "full", "cid": "x1", "cards": ["k1", "k2", "k3"]}
    qa = {(chunk, cards[0]["text"]): {"sentence": 1}, (chunk, cards[1]["text"]): {"sentence": 2}, (chunk, cards[2]["text"]): {"sentence": 3}}
    rel = {(chunk, cards[0]["text"]): "contradiction", (chunk, cards[1]["text"]): "contradiction", (chunk, cards[2]["text"]): "agreement"}
    p = V.verdict3_from_qa(job, t, refs, qa, rel)
    assert p["verdict"] == "DEFECT" and p["sentence"] == 1 and p["sentences"] == [1, 2]
    row = {"kind": "v3", "pred": "DEFECT", "coverage": "full", "cid": "x1", "cards": ["k1", "k2", "k3"], "sentence_pred": 1}
    table = [{"cid": "x1", "record": cards[0]["text"], "sentence": 1.0, "relation": "contradiction"},
             {"cid": "x1", "record": cards[1]["text"], "sentence": 2.0, "relation": "contradiction"},
             {"cid": "x1", "record": cards[2]["text"], "sentence": 3.0, "relation": "agreement"}]
    out = V.flagged_sentences([row, {"kind": "v1", "pred": "ERROR"}], table, {"full": {c["card_id"]: c["text"] for c in cards}})
    assert out[0]["sentences_pred"] == [1, 2] and out[1]["sentences_pred"] is None
