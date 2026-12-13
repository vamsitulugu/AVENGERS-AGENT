"""Optional hosted-model Brain (OpenAI-compatible API) with automatic fallback to the local Ollama model.

Setup (pick ONE way):
  1. File  brain_api.json  next to avengers_core.py:  {"provider": "groq", "api_key": "gsk_..."}
  2. Environment:  AVENGERS_BRAIN_API_KEY=...  (+ optional AVENGERS_BRAIN_PROVIDER / _API_BASE / _API_MODEL)
No key = this module does nothing and the local model is used exactly as before.
Only the Brain loop uses it. The key is never printed or logged.
"""
import json
import os
import time
import requests

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROVIDERS = {   # name: (base url, default model)
    "groq": ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash"),
    "openrouter": ("https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct:free"),
    "cerebras": ("https://api.cerebras.ai/v1", "llama-3.3-70b"),
}
_state = {"cool": {}, "last_error": "", "used": ""}   # cool: entry label -> time it may be tried again


def _entry(d):
    prov = str(d.get("provider") or "groq").strip().lower()
    base0, model0 = PROVIDERS.get(prov, PROVIDERS["groq"])
    key = str(d.get("api_key") or "").strip()
    if not key or key.startswith("PASTE"):
        return None
    model = d.get("model") or model0
    return {"base": str(d.get("api_base") or base0).rstrip("/"), "key": key, "model": model, "provider": prov, "label": f"{prov}/{model}"}


def configs():
    """The ordered failover list: first = best. Sources: brain_api.json ({"providers":[...]} or one provider), else env vars."""
    cfg = {}
    try:
        with open(os.path.join(_ROOT, "brain_api.json"), encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        pass
    items = cfg.get("providers") if isinstance(cfg, dict) and isinstance(cfg.get("providers"), list) else [cfg] if isinstance(cfg, dict) else []
    env = os.environ.get
    if env("AVENGERS_BRAIN_API_KEY"):
        items = [{"provider": env("AVENGERS_BRAIN_PROVIDER") or "groq", "api_key": env("AVENGERS_BRAIN_API_KEY"),
                  "model": env("AVENGERS_BRAIN_API_MODEL"), "api_base": env("AVENGERS_BRAIN_API_BASE")}] + list(items)
    out = []
    for d in items:
        e = _entry(d) if isinstance(d, dict) else None
        if e and all(e["label"] != o["label"] or e["key"] != o["key"] for o in out):
            out.append(e)
    return out


def config():
    """First configured provider or None (kept for older callers and tests)."""
    c = configs()
    return c[0] if c else None


def _ready(e):
    return time.time() >= _state["cool"].get(e["label"], 0.0)


def enabled():
    return any(_ready(e) for e in configs())


def _pause(e, seconds, why):
    _state["cool"][e["label"]] = time.time() + seconds
    _state["last_error"] = f"{e['label']}: {why}"


def to_openai(messages):
    """Ollama-style messages -> OpenAI-style (tool calls need ids; arguments are JSON text)."""
    out, pending, n = [], [], 0
    for m in messages:
        role = m.get("role")
        if role == "assistant" and m.get("tool_calls"):
            calls = []
            for c in m["tool_calls"]:
                n += 1
                cid = f"call_{n}"
                fn = c["function"]
                args = fn.get("arguments") or {}
                calls.append({"id": cid, "type": "function",
                              "function": {"name": fn["name"], "arguments": args if isinstance(args, str) else json.dumps(args)}})
                pending.append((cid, fn["name"]))
            out.append({"role": "assistant", "content": m.get("content") or None, "tool_calls": calls})
        elif role == "tool":
            cid = None
            for i, (pid, pname) in enumerate(pending):
                if pname == m.get("tool_name") or not m.get("tool_name"):
                    cid = pid
                    del pending[i]
                    break
            if cid is None:   # a tool result with no matching call: send it as plain text so the API does not reject it
                out.append({"role": "user", "content": "Tool result: " + str(m.get("content", ""))})
            else:
                out.append({"role": "tool", "tool_call_id": cid, "content": str(m.get("content", ""))})
        else:
            out.append({"role": role, "content": m.get("content") or ""})
    return out


def from_openai(data):
    """OpenAI response -> Ollama-style message the Brain loop already understands."""
    msg = data["choices"][0]["message"]
    calls = []
    for c in msg.get("tool_calls") or []:
        fn = c.get("function", {})
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            args = {}
        calls.append({"function": {"name": fn.get("name", ""), "arguments": args if isinstance(args, dict) else {}}})
    out = {"role": "assistant", "content": msg.get("content") or ""}
    if calls:
        out["tool_calls"] = calls
    return out


def _try(e, messages, tools, timeout):
    body = {"model": e["model"], "messages": to_openai(messages), "temperature": 0.2}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    try:
        r = requests.post(e["base"] + "/chat/completions", json=body, timeout=timeout,
                          headers={"Authorization": "Bearer " + e["key"], "Content-Type": "application/json"})
    except requests.RequestException as ex:
        _pause(e, 30, type(ex).__name__)
        return None
    code = r.status_code
    if code == 429:   # a limit was hit: honour the wait the provider asks for (a daily cap can mean hours), else 60 s
        try:
            wait = float(r.headers.get("retry-after", 60))
        except ValueError:
            wait = 60.0
        _pause(e, min(max(wait, 30.0), 6 * 3600), "limit reached (429)")
        return None
    if code in (401, 403):
        _pause(e, 3600, f"key rejected ({code})")
        return None
    if code in (400, 404, 422):   # this model does not take these tools / is gone: skip it for a while
        _pause(e, 600, f"request refused ({code})")
        return None
    if code >= 400:
        _pause(e, 30, f"HTTP {code}")
        return None
    try:
        return from_openai(r.json())
    except (KeyError, IndexError, ValueError):
        _pause(e, 30, "bad reply")
        return None


def chat(messages, tools=None, timeout=60):
    """Ask the hosted models in order; the first one that answers wins. Returns an Ollama-style message, or None when every
    one is out (the caller then uses the local model, which never runs out)."""
    for e in configs():
        if not _ready(e):
            continue
        msg = _try(e, messages, tools, timeout)
        if msg is not None:
            _state["used"] = e["label"]
            return msg
    return None


def status_line():
    cs = configs()
    if not cs:
        return "hosted brain: off (local model only)"
    return "hosted brain chain: " + " -> ".join(e["label"] + ("" if _ready(e) else " (paused)") for e in cs) + " -> local"
