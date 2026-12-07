"""Generation store: shards read once into memory; old one-file-per-generation layout still found and copied over.
Run from the repository root: python -m pytest -q tests"""
import gzip
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CUTCHECK_REPO_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import generation as G  # noqa: E402


def _fresh(tmp_path, monkeypatch, every=500):
    monkeypatch.setattr(G, "SHARDS", tmp_path / "shards")
    monkeypatch.setattr(G, "STORE", tmp_path / "old")
    monkeypatch.setattr(G, "FLUSH_EVERY", every)
    st = G.ShardStore()
    monkeypatch.setattr(G, "SHARD_STORE", st)
    return st


def _rec(k, text="x"):
    return {"key": k, "text": text, "finish": "stop", "prompt_tokens": 1, "completion_tokens": 1}


def test_put_flush_and_read_back(tmp_path, monkeypatch):
    st = _fresh(tmp_path, monkeypatch, every=3)
    for i in range(7):
        st.put(_rec(f"k{i}", f"t{i}"))
    st.flush()
    assert len(list((tmp_path / "shards").glob("*.jsonl.gz"))) == 3          # 3 + 3 + 1
    st2 = _fresh(tmp_path, monkeypatch)
    assert [st2.get(f"k{i}")["text"] for i in range(7)] == [f"t{i}" for i in range(7)]
    assert st2.get("missing") is None


def test_old_layout_found_and_copied(tmp_path, monkeypatch):
    st = _fresh(tmp_path, monkeypatch)
    p = tmp_path / "old" / "ab" / "abcd.json.gz"
    p.parent.mkdir(parents=True)
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(_rec("abcd", "old"), f)
    assert st.get("abcd")["text"] == "old"
    st.flush()
    p.unlink()                                          # now served from a shard
    assert _fresh(tmp_path, monkeypatch).get("abcd")["text"] == "old"


def test_cut_off_shard_keeps_what_was_written(tmp_path, monkeypatch):
    st = _fresh(tmp_path, monkeypatch)
    st.put(_rec("a"))
    st.put(_rec("b"))
    st.flush()
    good = next((tmp_path / "shards").glob("*.jsonl.gz"))
    data = good.read_bytes()
    (tmp_path / "shards" / "zz-cut.jsonl.gz").write_bytes(data[: len(data) // 2])
    st2 = _fresh(tmp_path, monkeypatch)
    assert st2.get("a") is not None and st2.get("b") is not None


def test_runner_resumes_from_shards(tmp_path, monkeypatch):
    _fresh(tmp_path, monkeypatch, every=7)
    jobs = [{"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": f"Question: q{i % 20}\nPassages:\n[1] a b c."}],
             "max_tokens": 8} for i in range(60)]                      # 20 distinct requests, each three times
    r1 = G.Runner(G.ScriptedBackend(), "m", workers=8)
    out1 = r1.run_many(jobs, label="t")
    assert r1.counts["generated"] <= 60 and r1.counts["generated"] >= 20
    _fresh(tmp_path, monkeypatch)                        # a new session
    r2 = G.Runner(G.ScriptedBackend(), "m", workers=8)
    out2 = r2.run_many(jobs, label="t")
    assert r2.counts["generated"] == 0 and r2.counts["served"] == 60
    assert [o["text"] for o in out1] == [o["text"] for o in out2]
