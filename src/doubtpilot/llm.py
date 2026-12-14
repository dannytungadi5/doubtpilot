"""LLM providers. The model layer is optional, off by default, and advisory only.

off     (default) no model at all.
replay  answers from recorded traces on disk. No key, no network. This is what a stranger runs.
record  calls a real OpenAI-compatible endpoint and appends every answer to a trace file, so a
        run with a key can be replayed later by anyone without one.
http    calls a real OpenAI-compatible endpoint. Needs LLM_BASE_URL, LLM_API_KEY and LLM_MODEL.

A provider only turns text into text. It has no tools. What the agent does with the text is decided
in advisor.py, which treats it as untrusted data.

`complete(task, prompt, cancel=None)` may take the run's cancellation token; a provider that ignores it
is still fine, and a provider that honours it (llm_http does) lets the kill switch abandon a slow request.
"""
import hashlib, json
from pathlib import Path

class LLMError(Exception):
    """Provider failed or had no answer. The agent falls back to rules and carries on."""

def trace_key(task: str, prompt: str) -> str:
    return hashlib.sha256((task + "\n" + prompt).encode()).hexdigest()

class ReplayProvider:
    name = "replay"
    def __init__(self, trace_dir):
        self.answers = {}
        for p in sorted(Path(trace_dir).glob("*.jsonl")):
            for line in p.read_text().splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self.answers[rec["key"]] = rec["response"]

    def complete(self, task, prompt, cancel=None):
        key = trace_key(task, prompt)
        if key not in self.answers:
            raise LLMError(f"no recorded trace for this input ({key[:12]})")
        return self.answers[key], 0.0

class RecordingProvider:
    """Wraps another provider and appends each answer to a trace file."""
    def __init__(self, inner, path):
        self.inner, self.path = inner, Path(path)
        self.name = f"record({inner.name})"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def complete(self, task, prompt, cancel=None):
        text, cost = self.inner.complete(task, prompt, cancel=cancel)
        with self.path.open("a") as f:
            f.write(json.dumps({"key": trace_key(task, prompt), "task": task, "response": text,
                                "source": self.inner.name}) + "\n")
        return text, cost

def http_provider(cfg):
    """The OpenAI-compatible client from the configured base URL, key and model. Raises LLMError when a piece is missing."""
    if not (cfg.llm_base_url and cfg.llm_api_key and cfg.llm_model):
        raise LLMError("needs LLM_BASE_URL, LLM_API_KEY and LLM_MODEL")
    from .llm_http import HTTPProvider  # the only module that opens a network connection
    return HTTPProvider(cfg.llm_base_url, cfg.llm_api_key, cfg.llm_model, cfg.llm_timeout,
                        cfg.llm_price_in, cfg.llm_price_out)

def make_provider(cfg):
    name = (cfg.llm_provider or "off").lower()
    if name == "off":
        return None
    if name == "replay":
        return ReplayProvider(cfg.llm_trace_dir)
    if name in ("http", "record"):
        if not (cfg.llm_base_url and cfg.llm_api_key and cfg.llm_model):
            raise LLMError(f"LLM_PROVIDER={name} needs LLM_BASE_URL, LLM_API_KEY and LLM_MODEL")
        from .llm_http import HTTPProvider  # the only module that opens a network connection
        real = HTTPProvider(cfg.llm_base_url, cfg.llm_api_key, cfg.llm_model, cfg.llm_timeout,
                            cfg.llm_price_in, cfg.llm_price_out)
        return real if name == "http" else RecordingProvider(real, Path(cfg.llm_trace_dir) / "recorded.jsonl")
    raise LLMError(f"unknown LLM_PROVIDER '{name}' (use off, replay, record or http)")
