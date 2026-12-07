"""Generation (plan v2, 1.4 and 5.1): the RAG answer prompt, its parser, the paraphrase prompt, the generation store
and the parallel runner; vLLM serving of one model at a time on an OpenAI-compatible endpoint.

Nothing here names a GPU: the model is a 4-bit GPTQ checkpoint served in float16; vLLM reads the quantization from
the checkpoint and picks a kernel the card supports; memory is a fraction of the card present. Every generation is
stored once under the hash of the model, the full message list, the sampling settings, the token limit and the
seed, so a re-run of a notebook after a disconnect is served from Drive and records only what is missing.
In a dry run without a GPU (config.OFFLINE) a scripted stand-in answers; it is never used for a recording.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import config

# ----------------------------------------------------------------------------- prompts
SYSTEM_ANSWER = (
    "You answer questions about the documents of an organisation using only the numbered passages you are given.\n"
    "Reply in exactly two lines.\n"
    "Line 1: Answer: <the shortest complete answer: a name, number, date or short phrase>\n"
    "Line 2: Sources: <the numbers of the passages you used, for example [2] or [1][3]>\n"
    "If the passages do not contain the answer, reply:\n"
    "Answer: I don't know\n"
    "Sources: none")

SYSTEM_PARAPHRASE = (
    "Rewrite the question in different words so that it asks for exactly the same thing. Keep every name, title, "
    "number and date exactly as written. Reply with the rewritten question only, on one line, ending with a question mark.")


def answer_messages(question: str, passages: list[str]) -> list[dict]:
    body = "\n".join(f"[{i + 1}] {p}" for i, p in enumerate(passages))
    return [{"role": "system", "content": SYSTEM_ANSWER},
            {"role": "user", "content": f"Passages:\n{body}\n\nQuestion: {question}"}]


def paraphrase_messages(question: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM_PARAPHRASE}, {"role": "user", "content": question}]


ANSWER_LINE = re.compile(r"^\s*\**\s*answer\s*\**\s*[:\-]\s*(.*)$", re.I)
SOURCES_LINE = re.compile(r"^\s*\**\s*sources?\s*\**\s*[:\-]\s*(.*)$", re.I)


def parse_answer(text: str) -> dict:
    """answer: the text after 'Answer:' (or the first non-empty line when the label is missing); sources: passage
    numbers on the 'Sources:' line; format_ok: both labels present; empty: nothing usable was written."""
    lines = [l for l in (text or "").splitlines() if l.strip()]
    answer, sources, has_a, has_s = None, [], False, False
    for l in lines:
        m = ANSWER_LINE.match(l)
        if m and not has_a:
            answer, has_a = m.group(1).strip(), True
            continue
        m = SOURCES_LINE.match(l)
        if m and not has_s:
            has_s = True
            sources = sorted({int(x) for x in re.findall(r"\d+", m.group(1))})
    if answer is None:
        rest = [l for l in lines if not SOURCES_LINE.match(l)]   # an unlabelled answer, never the Sources line
        answer = rest[0].strip() if rest else ""
    answer = (answer or "").strip().strip("*").strip()
    return {"answer": answer, "sources": sources, "format_ok": has_a and has_s, "empty": not answer}


def parse_paraphrase(text: str) -> str:
    line = next((l.strip() for l in (text or "").splitlines() if l.strip()), "")
    return re.sub(r"^(rewritten question|question)\s*:\s*", "", line, flags=re.I).strip().strip('"').strip()


# ----------------------------------------------------------------------------- store
STORE = config.DATA / "generations"                 # old layout: one file per generation (still read)
SHARDS = config.DATA / "generation_shards"          # current layout: many generations per file
FLUSH_EVERY = 500


def gen_key(model: str, messages: list[dict], sampling: dict, max_tokens: int, seed: int) -> str:
    blob = json.dumps({"model": model, "messages": messages, "sampling": sampling, "max_tokens": max_tokens, "seed": seed},
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


def _path(key: str) -> Path:
    return STORE / key[:2] / f"{key}.json.gz"


def _legacy_load(key: str) -> dict | None:
    try:
        with gzip.open(_path(key), "rt", encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def _legacy_keys() -> set:
    keys = set()
    if STORE.exists():
        for d in STORE.iterdir():
            if d.is_dir():
                keys.update(f[:-8] for f in os.listdir(d) if f.endswith(".json.gz"))
    return keys


class ShardStore:
    """Generations kept many to a file ("shards", data/generation_shards), read once per session into memory, so a
    stored generation costs no file access on Drive. New generations are written in shards of FLUSH_EVERY and at the
    end of every batch. A generation stored the old way (one file each, data/generations) is still found: the old
    file names are listed once per session, and a generation read from there is copied into the next shard."""

    def __init__(self):
        self.lock = threading.Lock()
        self.index: dict | None = None
        self.legacy: set | None = None
        self.pending: list[dict] = []
        self.run = f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
        self.seq = 0

    def _load_index(self):
        idx = {}
        if SHARDS.exists():
            for p in sorted(SHARDS.glob("*.jsonl.gz")):
                try:
                    with gzip.open(p, "rt", encoding="utf-8") as f:
                        for line in f:
                            try:
                                r = json.loads(line)
                            except ValueError:
                                continue
                            idx[r["key"]] = r
                except (OSError, EOFError):             # a shard cut off while being written: what was read is kept
                    pass
        self.index = idx

    def get(self, key: str) -> dict | None:
        with self.lock:
            if self.index is None:
                self._load_index()
            r = self.index.get(key)
            if r is not None:
                return r
            if self.legacy is None:
                t0 = time.time()
                self.legacy = _legacy_keys()
                print(f"  (old one-file store listed once: {len(self.legacy)} files, {time.time() - t0:.0f} s)", flush=True)
            old = key in self.legacy
        if not old:
            return None
        r = _legacy_load(key)
        if r is not None:
            self.put(r)
        return r

    def put(self, rec: dict):
        with self.lock:
            if self.index is None:
                self._load_index()
            self.index[rec["key"]] = rec
            self.pending.append(rec)
            if len(self.pending) >= FLUSH_EVERY:
                self._flush()

    def flush(self):
        with self.lock:
            self._flush()

    def _flush(self):
        if not self.pending:
            return
        SHARDS.mkdir(parents=True, exist_ok=True)
        self.seq += 1
        p = SHARDS / f"{self.run}-{self.seq:05d}.jsonl.gz"
        tmp = SHARDS / f"{self.run}-{self.seq:05d}.tmp"
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            for r in self.pending:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, p)
        self.pending = []

    def stats(self) -> dict:
        with self.lock:
            return {"in_memory": len(self.index or {}), "old_layout_files": len(self.legacy or ()), "unwritten": len(self.pending),
                    "shards_written": self.seq}


SHARD_STORE = ShardStore()


def load(key: str) -> dict | None:
    return SHARD_STORE.get(key)


def save(rec: dict):
    SHARD_STORE.put(rec)


def flush():
    SHARD_STORE.flush()


import atexit  # noqa: E402

atexit.register(flush)


# ----------------------------------------------------------------------------- serving (vLLM, OpenAI-compatible)
FALLBACK_QUANTIZATION = "gptq"


def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.0)
        return s.connect_ex(("127.0.0.1", port)) == 0


def gpu_info() -> dict:
    try:
        import torch
        if not torch.cuda.is_available():
            return {"gpu": None}
        p = torch.cuda.get_device_properties(0)
        return {"gpu": torch.cuda.get_device_name(0), "capability": f"{p.major}.{p.minor}", "memory_gib": round(p.total_memory / 2**30, 2)}
    except Exception as e:
        return {"gpu": None, "why": type(e).__name__}


def offload_gib(executor: str, memory_gib: float | None = None) -> int:
    c = config.EXECUTORS[executor]
    mem = memory_gib if memory_gib is not None else gpu_info().get("memory_gib")
    if not mem:
        return 0
    need = c["weights_gib"] + config.SERVE["max_len"] * c["kv_bytes_per_token"] / 2**30 + config.SERVE["overhead_gib"]
    return max(0, math.ceil(need - config.SERVE["frac"] * mem))


def command(executor: str, quantization: str | None = None, memory_gib: float | None = None) -> list[str]:
    c = config.EXECUTORS[executor]
    cmd = [sys.executable, "-m", "vllm.entrypoints.openai.api_server", "--model", c["model"], "--served-model-name", "generator",
           "--port", str(config.SERVE["port"]), "--gpu-memory-utilization", str(config.SERVE["frac"]),
           "--max-model-len", str(config.SERVE["max_len"]), "--seed", "0", "--dtype", config.DTYPE]
    q = quantization or config.QUANTIZATION
    if q:
        cmd += ["--quantization", q]
    off = offload_gib(executor, memory_gib)
    if off:
        cmd += ["--cpu-offload-gb", str(off), "--enforce-eager"]
    return cmd


def _tail(log: Path, n: int = 60) -> str:
    return "".join(open(log, errors="replace").readlines()[-n:]) if log.exists() else "(no log)"


def _launch(executor: str, log: Path, quantization: str | None, timeout: int) -> subprocess.Popen:
    cmd = command(executor, quantization)
    print("launching:", " ".join(cmd), flush=True)
    env = dict(os.environ)
    env.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    proc = subprocess.Popen(cmd, stdout=open(log, "w"), stderr=subprocess.STDOUT, env=env)
    proc.quantization_forced = quantization
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            raise RuntimeError(f"{executor}: vLLM exited early (code {proc.returncode})\n{_tail(log)}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{config.SERVE['port']}/v1/models", timeout=3) as r:
                if r.status == 200:
                    print(f"{executor}: up after {time.time() - t0:.0f} s")
                    return proc
        except Exception:
            time.sleep(5)
    proc.kill()
    raise RuntimeError(f"{executor}: vLLM did not come up in {timeout} s\n{_tail(log)}")


def start(executor: str, log_dir: str = "/content", timeout: int = 1800) -> subprocess.Popen | None:
    """Starts the server with the kernel vLLM chooses for this card; if that fails to start, tries once more with the
    executor's plain fallback kernel. Any server already on the port is stopped first, so a request can never reach
    another model. Returns None in a dry run."""
    if config.OFFLINE:
        return None
    log = Path(log_dir) / f"vllm_{executor}.log"
    if port_open(config.SERVE["port"]):
        print(f"stopping the server already on port {config.SERVE['port']}")
        stop(None)
    fallback = config.EXECUTORS[executor].get("fallback", FALLBACK_QUANTIZATION)
    attempts = [None] if config.QUANTIZATION else [None, fallback]
    for k, q in enumerate(attempts):
        q2 = attempts[k + 1] if k + 1 < len(attempts) else None
        try:
            return _launch(executor, log, q, timeout)
        except RuntimeError as e:
            if k + 1 == len(attempts) or "exited early" not in str(e):
                raise
            shutil.copy(log, log.with_name(f"vllm_{executor}_automatic.log"))
            print(f"the automatic kernel choice did not start; last lines:\n{_tail(log, 15)}\nretrying with --quantization {q2}", flush=True)


def stop(proc: subprocess.Popen | None):
    if config.OFFLINE:
        return
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
    subprocess.run(["pkill", "-f", f"api_server.*--port {config.SERVE['port']}"], capture_output=True)
    t0 = time.time()
    while port_open(config.SERVE["port"]) and time.time() - t0 < 60:
        time.sleep(2)


def kernel_lines(log_path: str, limit: int = 6) -> list[str]:
    text = Path(log_path).read_text(errors="replace") if Path(log_path).exists() else ""
    keep = []
    for line in text.splitlines():
        low = line.lower()
        if ("using" in low and "kernel" in low) or "offload" in low:
            msg = line.split("] ", 1)[-1].strip()[:240]
            if msg not in keep:
                keep.append(msg)
        if len(keep) >= limit:
            break
    return keep


def kv_capacity(log_path: str) -> dict:
    text = Path(log_path).read_text(errors="replace") if Path(log_path).exists() else ""
    out = {}
    m = re.findall(r"GPU KV cache size:\s*([\d,]+)\s*tokens", text)
    if m:
        out["kv_tokens"] = int(m[-1].replace(",", ""))
    m = re.findall(r"Maximum concurrency for ([\d,]+) tokens per request:\s*([\d.]+)x", text)
    if m:
        out["max_len"], out["concurrency"] = int(m[-1][0].replace(",", "")), float(m[-1][1])
    return out


class Server:
    """One model's server, started the first time a request misses the store (`ensure`), so a re-run whose answers are
    all stored never starts it; `stop` ends it. Nothing starts in a dry run."""

    def __init__(self, executor: str, log_dir: str = "/content"):
        self.executor, self.log_dir = executor, log_dir
        self.log = str(Path(log_dir) / f"vllm_{executor}.log")
        self.proc, self.started, self.error = None, False, None
        self.lock = threading.Lock()

    def ensure(self):
        if self.started:
            return
        with self.lock:
            if self.error:                              # a failed start is not retried by every waiting thread
                raise RuntimeError(self.error)
            if not self.started:
                try:
                    self.proc = start(self.executor, self.log_dir)
                except Exception as e:  # noqa: BLE001
                    self.error = f"{self.executor} server did not start: {e}"
                    raise
                self.started = True

    def stop(self):
        with self.lock:
            if self.started:
                stop(self.proc)
            self.proc, self.started = None, False


class ChatClient:
    def __init__(self, timeout: float = 600.0):
        from openai import OpenAI
        self.client = OpenAI(base_url=f"http://127.0.0.1:{config.SERVE['port']}/v1", api_key="local", timeout=timeout, max_retries=2)

    def chat(self, messages: list[dict], max_tokens: int, seed: int, sampling: dict) -> dict:
        s = dict(sampling)
        extra = {"repetition_penalty": s.pop("repetition_penalty", 1.0)}
        r = self.client.chat.completions.create(model="generator", messages=messages, max_tokens=max_tokens, seed=seed,
                                                temperature=s["temperature"], top_p=s.get("top_p", 1.0), extra_body=extra)
        ch = r.choices[0]
        return {"text": ch.message.content or "", "finish": ch.finish_reason,
                "prompt_tokens": int(r.usage.prompt_tokens or 0), "completion_tokens": int(r.usage.completion_tokens or 0)}


# Dry-run replies for structured prompts, registered by the module that owns the prompt (system text -> function of
# the messages returning the reply text), so a dry run exercises the real parsers.
SCRIPTED: dict = {}


class ScriptedBackend:
    """CPU stand-in for tests and dry runs. Answers by copying the passage sentence that shares most words with the
    question; paraphrases by reordering the question. Not a model and never used for a recording."""

    def chat(self, messages: list[dict], max_tokens: int, seed: int, sampling: dict) -> dict:
        system, user = messages[0]["content"], messages[-1]["content"]
        if system in SCRIPTED:
            text = SCRIPTED[system](messages)
            return {"text": text, "finish": "stop", "prompt_tokens": len(user.split()) + 60, "completion_tokens": len(text.split())}
        if system == SYSTEM_PARAPHRASE:
            words = user.rstrip("?").split()
            text = ("Could you tell me " + " ".join(words[1:]) + "?") if len(words) > 3 and seed % 2 == 0 else user
            return {"text": text, "finish": "stop", "prompt_tokens": len(user.split()) + 40, "completion_tokens": len(text.split())}
        q = user.split("Question:", 1)[1].strip() if "Question:" in user else user
        qw = set(re.findall(r"[a-z0-9]+", q.lower())) - {"what", "which", "who", "is", "the", "of", "in", "a", "for", "does", "how", "many"}
        best, best_i, best_s = None, 0, -1
        for line in user.split("\n"):
            m = re.match(r"\[(\d+)\] (.*)", line)
            if not m:
                continue
            for sent in re.split(r"(?<=[.!?])\s+", m.group(2)):
                sc = len(qw & set(re.findall(r"[a-z0-9]+", sent.lower())))
                if sc > best_s:
                    best, best_i, best_s = sent, int(m.group(1)), sc
        if not best or best_s < 2:
            text = "Answer: I don't know\nSources: none"
        else:
            text = f"Answer: {best.strip()}\nSources: [{best_i}]"
        return {"text": text, "finish": "stop", "prompt_tokens": len(user.split()) + 80, "completion_tokens": len(text.split())}


def make_backend():
    return ScriptedBackend() if config.OFFLINE else ChatClient()


def is_request_error(e: Exception) -> bool:
    try:
        import openai
        if isinstance(e, openai.BadRequestError):
            return True
        if isinstance(e, (openai.APIConnectionError, openai.APITimeoutError, openai.InternalServerError)):
            return False
    except ImportError:
        pass
    return "context length" in str(e).lower() or "maximum model length" in str(e).lower()


# ----------------------------------------------------------------------------- runner
class Runner:
    """generate() returns the stored record of one request, generating it when the store lacks it; run_many() does so
    for a batch in parallel and keeps counters of what was requested, served from the store and newly generated."""

    def __init__(self, backend, model: str, workers: int = config.WORKERS, server: "Server | None" = None):
        self.backend, self.model, self.workers, self.server = backend, model, workers, server
        self.lock = threading.Lock()
        self.counts = {"requested": 0, "served": 0, "generated": 0, "request_errors": 0, "prompt_tokens": 0,
                       "completion_tokens": 0, "seconds": 0.0}
        self._inflight: dict[str, threading.Event] = {}

    def generate(self, messages: list[dict], max_tokens: int, seed: int = 0, sampling: dict | None = None) -> dict:
        sampling = dict(sampling or config.SAMPLING)
        key = gen_key(self.model, messages, sampling, max_tokens, seed)
        rec = load(key)                                 # outside the runner's lock: the store has its own
        with self.lock:
            self.counts["requested"] += 1
            if rec is None:
                ev = self._inflight.get(key)
                owner = ev is None
                if owner:
                    ev = self._inflight[key] = threading.Event()
        if rec is not None:
            with self.lock:
                self.counts["served"] += 1
            return rec
        if not owner:                                   # the same request is being generated by another thread
            ev.wait()
            with self.lock:
                self.counts["served"] += 1
            return load(key)
        try:
            return self._generate(key, messages, max_tokens, seed, sampling)
        finally:
            with self.lock:
                self._inflight.pop(key, None)
            ev.set()

    def _generate(self, key: str, messages: list[dict], max_tokens: int, seed: int, sampling: dict) -> dict:
        if self.server is not None:
            self.server.ensure()
        t0 = time.time()
        try:
            out = self.backend.chat(messages, max_tokens, seed, sampling)
        except Exception as e:  # noqa: BLE001
            if not is_request_error(e):
                raise
            out = {"text": "", "finish": "request_error", "prompt_tokens": 0, "completion_tokens": 0, "error": str(e)[:300]}
            with self.lock:
                self.counts["request_errors"] += 1
        rec = {"key": key, "model": self.model, "max_tokens": max_tokens, "seed": seed, "sampling": sampling,
               "runtime_version": config.RUNTIME_VERSION, "seconds": round(time.time() - t0, 3), **out}
        save(rec)
        with self.lock:
            self.counts["generated"] += 1
            self.counts["prompt_tokens"] += rec["prompt_tokens"]
            self.counts["completion_tokens"] += rec["completion_tokens"]
            self.counts["seconds"] += rec["seconds"]
        return rec

    def run_many(self, jobs: list[dict], label: str = "", every: int = 500) -> list[dict]:
        """jobs: dicts with messages, max_tokens and optional seed and sampling; returns records in job order."""
        out: list[dict | None] = [None] * len(jobs)
        t0, done = time.time(), 0
        before = dict(self.counts)
        try:
            with ThreadPoolExecutor(max_workers=self.workers) as ex:
                futs = {ex.submit(self.generate, j["messages"], j["max_tokens"], j.get("seed", 0), j.get("sampling")): i
                        for i, j in enumerate(jobs)}
                for f in as_completed(futs):
                    out[futs[f]] = f.result()
                    done += 1
                    if done % every == 0 or done == len(jobs):
                        new = self.counts["generated"] - before["generated"]
                        rate = new / max(1e-9, time.time() - t0)
                        print(f"  {label}: {done}/{len(jobs)} ({new} generated, {rate:.1f}/s, {time.time() - t0:.0f} s)", flush=True)
        finally:
            flush()                                     # what was generated is on Drive even if the batch stops
        return out
