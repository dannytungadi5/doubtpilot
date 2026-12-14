"""OpenAI-compatible chat completion over HTTPS. The only network code in DoubtPilot.

Only imported when LLM_PROVIDER is http or record. It sends one request per call to the configured
base URL, with the key from the environment, and returns text plus an estimated cost.
"""
import json, urllib.error, urllib.request
from . import killswitch
from .llm import LLMError

class HTTPProvider:
    name = "http"
    def __init__(self, base_url, api_key, model, timeout=20.0, price_in=0.0, price_out=0.0):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.key, self.model, self.timeout = api_key, model, timeout
        self.price_in, self.price_out = price_in, price_out  # USD per 1000 tokens

    def complete(self, task, prompt, cancel=None):
        payload = {"model": self.model, "messages": [{"role": "user", "content": prompt}]}
        if "api.openai.com" in self.url:      # newer OpenAI models reject max_tokens and temperature
            payload["max_completion_tokens"] = 1500
        else:
            payload.update(max_tokens=500, temperature=0)
        body = json.dumps(payload).encode()
        req = urllib.request.Request(self.url, body, {"Content-Type": "application/json",
                                                      "Authorization": f"Bearer {self.key}"})
        timeout = cancel.remaining(self.timeout) if cancel is not None else self.timeout

        def send():
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode())

        try:
            # The kill switch and the deadline reach inside the request: `call` abandons it the moment either fires.
            data = cancel.call(send) if cancel is not None else send()
            text = data["choices"][0]["message"]["content"]
            use = data.get("usage") or {}
        except killswitch.Stopped:
            raise
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError) as e:
            raise LLMError(f"request failed: {type(e).__name__}") from None  # never echo the key or the body
        cost = use.get("prompt_tokens", 0) / 1000 * self.price_in + use.get("completion_tokens", 0) / 1000 * self.price_out
        return text, cost
