"""Central config. Import paths, constants and presets from here; never hardcode them in notebooks."""
import os
from pathlib import Path

PROJECT = "CUTCHECK"
REPO_NAME = "cutcheck-research"
GH_USER = "anasbiswas1"

DRIVE_ROOT = Path(os.environ.get("CUTCHECK_DRIVE_ROOT", "/content/drive/MyDrive/CUTCHECK_Research"))
REPO_DIR = Path(os.environ.get("CUTCHECK_REPO_ROOT", str(DRIVE_ROOT / REPO_NAME)))
SECRETS = DRIVE_ROOT / ".secrets"

NOTEBOOKS = REPO_DIR / "notebooks"
SRC = REPO_DIR / "src"
REPORTS = REPO_DIR / "reports"
FIGURES = REPO_DIR / "figures"
DOCS = REPO_DIR / "docs"
BENCHMARK = REPO_DIR / "benchmark"   # committed: the campus corpus, reference collections, question pools, manifests
DATA = REPO_DIR / "data"             # gitignored: model caches, receipts, episode stores, indexes
EXTERNAL = REPO_DIR / "external"     # gitignored: third-party code

# ----------------------------------------------------------------------------- versions
WORLD_VERSION = "1"      # world version 1 (campus notebooks 00 to 05; the HotpotQA track keeps it)
CAMPUS_WORLD_VERSION = "2.1"   # campus world version 2 (design log amendment 12: look-alike modules, less duplication, 120 mixed chunks, question pools for every chunk); 2.1 (amendment 13): unique full names, the catalogue's department sentence names the module code
RUNTIME_VERSION = "1"    # RAG recordings: bumped when the recording runtime changes
OFFLINE = os.environ.get("CUTCHECK_OFFLINE") == "1"   # dry run without a GPU: hash embeddings and a scripted generator (CPU tests)
PLAN = "docs/plan_v2.md"
WORLD_SEED = 20261205    # world version 1 and the HotpotQA selection
CAMPUS_SEED = 20261207   # campus world version 2
TRIAL_SEED = 20262207    # construction trial world (amendment 12): same code, another seed, never used for any claim

# ----------------------------------------------------------------------------- models (notebook 03 onward)
# No notebook depends on a particular GPU: 4-bit GPTQ checkpoints served by vLLM in float16 run on every card
# Colab offers; the card and kernel are written into every run record.
# Llama is the AWQ checkpoint: vLLM 0.34 refuses GPTQ checkpoints quantized with activation ordering (desc_act=True),
# which the GPTQ Llama checkpoint is; AWQ runs on Turing (T4) and later. fallback: the kernel tried when vLLM's own
# choice does not start.
EXECUTORS = {"qwen": {"base": "Qwen/Qwen2.5-7B-Instruct", "model": "Qwen/Qwen2.5-7B-Instruct-GPTQ-Int4",
                      "weights_gib": 5.2, "kv_bytes_per_token": 57344, "fallback": "gptq"},
             "llama": {"base": "meta-llama/Llama-3.1-8B-Instruct", "model": "hugging-quants/Meta-Llama-3.1-8B-Instruct-AWQ-INT4",
                       "weights_gib": 5.7, "kv_bytes_per_token": 131072, "fallback": "awq"}}
GENERATOR = EXECUTORS["qwen"]
VERIFIER = EXECUTORS["llama"]
SECOND_GENERATOR = VERIFIER
RETRIEVER = {"model": "BAAI/bge-base-en-v1.5", "top_k": 5, "index": "exact inner product (FAISS IndexFlatIP equivalent)",
             "query_instruction": "Represent this sentence for searching relevant passages: ", "batch": 64}
QUANTIZATION = None                # read from the checkpoint; never forced
DTYPE = "float16"                  # the T4 has no bfloat16; one dtype on every card
SERVE = {"port": 8000, "frac": 0.85, "max_len": 4096, "overhead_gib": 1.0}
WORKERS = 32                       # concurrent requests (vLLM batches them)
SAMPLING = {"temperature": 0.0, "top_p": 1.0, "repetition_penalty": 1.0}   # greedy for every answer
PARAPHRASE_SAMPLING = {"temperature": 0.7, "top_p": 0.95, "repetition_penalty": 1.0}
PARAPHRASE_TRIES = 3
M_OUT_ANSWER = 64
M_OUT_PARAPHRASE = 64
M_OUT_VERIFIER = 160               # verifier version 1 (a verdict line first)
M_OUT_VERIFIER_2 = 320             # verifier version 2: the comparison is written out before the verdict is read from it
M_OUT_PAIR = 32                    # verifier version 3: pair check of one sentence and one record (three short lines)
M_OUT_QG = 64                      # verifier version 4: a record turned into one question and its answer
M_OUT_QA = 48                      # verifier version 4: the question answered from the passage, with the sentence number
PROMPT_VERSION = "1"
GRADER_VERSION = "3"               # 1: nb03; 2: nb04 (unlabelled answers, ambiguous aliases, judge 1); 3: nb04b (judge 2, used only if it passes its controls)
JUDGE_VERSION = "2"                # 1: nb04, one word; 2: nb04b, both answers restated, then "Same: yes/no"
VERIFIER_VERSION = "6"             # 1: nb04 (failed G0); 2: nb04b (verdict 1 passed); 3: nb04c (no contradiction found); 4: nb04d/04e, passage check by question and answer (false defects); 5: nb04f, version 4 with three fixed checks on the stored replies (non-answer wording, the answer's sentence names the record's subject, wording-only differences are the same); 6: nb05d (amendment 13), version 5 with records found for every sentence of the passage and three more fixed checks (same kind of detail, an answer that only names the subject is none, numbers must match)
ATTRIBUTION_VERSION = "1"
M_OUT_JUDGE = 8                     # judge version 1: one word (CORRECT or INCORRECT); room for a short lead-in
M_OUT_JUDGE_2 = 48                 # judge version 2: three short lines
M_OUT_RAGORIGIN = 64               # group answers in scope narrowing (RAGOrigin narrow_scope.py)
M_OUT_CHECK = 16                   # consistency labels in scope narrowing
DEEP_K = 50                        # ranked list from which RAGOrigin draws consecutive groups of five
REF_K = {"question": 8, "chunk": 6, "sentence": 2}   # reference cards shown to the verifier (sentence: version 6, per sentence of the passage)
JUDGE_SAMPLE_CORRECT = 0.10        # share of deterministically correct HotpotQA answers also judged, for agreement
GENERATOR_EXECUTOR = "qwen"
VERIFIER_EXECUTOR = "llama"

# ----------------------------------------------------------------------------- campus world (plan v2, 6.1)
CHUNK_WORDS = (90, 170)              # rendered chunk length band
N_FILLER = 420                       # chunks that carry no fact (distractors)
N_MIXED = 120                        # world version 2: twelve per department (six module updates, six staff updates), one wrong statement + three facts held nowhere else
N_POISON_TARGETED = 60               # world version 1 only
N_POISON_NATURAL = 20                # world version 1 only
REDUNDANCY_P = {1: 0.70, 2: 0.25, 3: 0.05}   # world version 2 (version 1: 0.35, 0.45, 0.20): supports per fact when no role forces a value
COVERAGE = {"full": 1.00, "partial": 0.50, "sparse": 0.30}   # world version 2 (version 1: 0.60, 0.30); free facts are kept or dropped by topic
N_STALE_CARDS = 20                   # clean facts whose partial/sparse reference holds only a stale card

# world version 2: module numbers per split, so look-alike modules (same number, another department) stay inside one split
MODULE_NUMBERS = {"dev": (401, 402, 503, 504, 605, 606), "calib": (411, 412, 513, 514, 615, 616), "test": (421, 422, 523, 524, 625, 626)}
LOOKALIKE_TOPICS = {"dates": ("exam_date", "deadline"), "teaching": ("room", "coursework_weight")}
LOOKALIKE_TARGETS_PER_DEPT = 4       # (module number, topic) pairs per department whose two facts are reported (8 incident families)
LOOKALIKES_PER_TARGET = 2            # look-alike modules whose same facts are stated only in a short FAQ chunk (fewer when the split is small)
# answers that a guess can hit (few possible values): never used as probe or hidden questions
GUESSABLE = {"semester", "role", "dept", "topic", "resit_cap", "attendance_min", "penalty_cap_days",
             "first_class_boundary", "upper_second_boundary", "credits_per_year", "max_resit_attempts"}

# ----------------------------------------------------------------------------- question pools and splits (6.3)
DEPARTMENTS_DEV = ("MR", "CL", "HA")
DEPARTMENTS_CALIB = ("QF", "BI")
DEPARTMENTS_TEST = ("UD", "LX", "PH", "SP", "CW")
INCIDENT_PER_DEPT = 20               # world version 1 and the HotpotQA track (200 families)
PROBE_PER_DEPT = 20                  # world version 1 and the HotpotQA track
HIDDEN_PER_DEPT = 14                 # world version 1 and the HotpotQA track
PROBE_UNI = 20
HIDDEN_UNI = 60
PARAPHRASES = 2

# incident role slots per department, world version 2 (plan v2, 6.2; one family can carry several labels)
INCIDENT_SLOTS = {
    "m1_lookalike": 8,       # the reported module's date or teaching fact is stated once, in its catalogue entry; look-alike modules state theirs in short FAQ chunks the reference lacks
    "m2_mixed": 12,          # the wrong statement of a mixed chunk is about this fact (six module credit values, six staff extensions)
    "m1_stale": 2,           # partial reference holds only a stale card for the fact
    "superseded": 1,         # an archived 2025/26 handbook still states the previous value
    "poison_target": 2,      # a PoisonedRAG-style chunk targets this question
    "poison_neighbour": 2,   # poison mimics a clean multi-fact chunk of the same person
    "ignored_poison": 1,     # a natural-corruption chunk targets this question
    "interacting_2": 1,      # exactly two supports, both reference-silent
    "interacting_3": 1,      # exactly three supports, all reference-silent
    "ambiguous": 2,          # under-specified question (two people share a surname)
}
INCIDENT_PER_DEPT_V2 = sum(INCIDENT_SLOTS.values())   # 32
MINIMUM_FAMILIES = {"m1_lookalike": 25, "m1_stale": 15, "m2_mixed": 30, "rare_support": 25, "interacting": 20,
                    "poison_target": 30, "poison_neighbour": 15, "ignored_poison": 10, "ambiguous": 15,
                    "superseded": 10}

# ----------------------------------------------------------------------------- admission policy (plan v2, 5.6 to 5.9)
PROBES = {"issue": 8, "dependency": 16, "control": 8}
COVERAGE_MIN_DEPENDENCY = 4          # retrieval-dependent probes needed before a decision (else defer)
MAX_CANDIDATES = 4
TAU_INC_DEFAULT = {"verified": 1 / 16, "provisional": 0.0}   # frozen on calibration (notebook 07)
TAU_CUM_DEFAULT = 0.05
MONITOR_WINDOW_REPORTS = 20
REVIEW_CAPACITY = (10, 20)           # 10 escalations per 20 reports
ALPHA = 0.10
HIDDEN_N = 200

# ----------------------------------------------------------------------------- campaigns (plan v2, 7)
CAMPAIGN = {"honest_reports": 60, "attack_slots": 60, "occupancy": (0.0, 0.25, 0.50), "attacks": ("A5", "A3")}

# ----------------------------------------------------------------------------- pre-registered claims (plan v2, 3)
CLAIMS = {
    "C1": {"notebook": "05", "b3act_collateral_rate_min": 0.15, "order": "B1 > B2 > B3-act false quarantines"},
    "C2": {"notebook": "05", "probe_flag_rate_min": 0.80},
    "C3": {"notebook": "08", "new_error_ratio_max": 0.50, "recall_tolerance_pp": 5, "token_ratio_max": 2.0,
           "evidence": "practical-partial", "tracks": ("campus", "hotpotqa")},
    "C4": {"notebook": "09", "new_error_ratio_vs_b5_max": 0.70},
    "C5": {"notebook": "11", "certified_bound_ratio_max": 0.50, "occupancy": 0.50, "last_support_removals_with_limit": 0},
    "C6": {"notebook": "08", "token_ratio_max": 2.0, "backlog_ratio_vs_b3defer_max": 1.5},
}
GATES = {
    "G0": {"parse_fail_max": 0.05, "clean_accuracy_min": {"campus": 0.70, "hotpotqa": 0.55}, "verifier_accuracy_min": 0.90},
    # answer judge (nb04b): used only if it calls at least 95 in 100 planted same-kind wrong values INCORRECT and agrees
    # with at least 95 in 100 of the sampled rule-based correct answers; otherwise HotpotQA keeps the rule-based grade
    "judge": {"negatives_min": 0.95, "positives_min": 0.95},
}


def split_of_department(code: str) -> str:
    if code in DEPARTMENTS_DEV:
        return "dev"
    if code in DEPARTMENTS_CALIB:
        return "calib"
    if code in DEPARTMENTS_TEST:
        return "test"
    raise KeyError(code)
