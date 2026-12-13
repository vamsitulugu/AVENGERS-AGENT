"""Optional hosted-model Brain (OpenAI-compatible API) with automatic fallback to the local Ollama model.

Setup (pick ONE way):
  1. File  brain_api.json  next to avengers_core.py:  {"provider": "groq", "api_key": "gsk_..."}
  2. Environment:  AVENGERS_BRAIN_API_KEY=...  (+ optional AVENGERS_BRAIN_PROVIDER / _API_BASE / _API_MODEL)
No key = this module does nothing and the local model is used exactly as before.
Only the Brain loop uses it. The key is never printed or logged.
"""
import json
import os
import re
import sys
import time
import requests

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROVIDERS = {   # name: (base url, default model)
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash"),
    "openrouter": ("https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct:free"),
    "cerebras": ("https://api.cerebras.ai/v1", "llama-3.3-70b"),
}
_state = {"cool": {}, "last_error": "", "used": "", "errors": {}, "pick": {}}   # cool: label -> retry time; errors: label -> why; pick: remembered model swaps
# Free models get retired (Groq shut down both its Llama models on 16 Aug 2026). When a provider says "no such model", the Brain asks the provider
# for its own model list and takes the best match from these preferences, so a retired name never needs a new zip.
_PREFS = {
    "groq": [r"gpt-oss-120b", r"qwen3\.6", r"gpt-oss-20b", r"llama-?3\.3-70b", r"llama"],
    "gemini": [r"gemini-3[\w.-]*flash$", r"gemini-2\.5-flash$", r"gemini-[\w.]*flash$", r"flash-lite", r"flash"],
    "openrouter": [r"gpt-oss-120b", r"llama-3\.3-70b", r"qwen3[\w.-]*(?:235|coder|80b|next)", r"deepseek", r"gemini[\w.-]*flash", r"."],
    "cerebras": [r"gpt-oss-120b", r"llama-?3\.3-70b", r"qwen", r"llama"],
}
_SKIP = re.compile(r"whisper|tts|guard|safeguard|embed|compound|image|audio|vision-only|moderation|rerank|live|imagen|veo|lyria", re.I)


def _entry(d):
    prov = str(d.get("provider") or "groq").strip().lower()
    base0, model0 = PROVIDERS.get(prov, PROVIDERS["groq"])
    key = str(d.get("api_key") or "").strip()
    if not key or key.startswith("PASTE"):
        return None
    asked = d.get("model") or model0
    model = _state["pick"].get((prov, key[-8:], asked), asked)
    return {"base": str(d.get("api_base") or base0).rstrip("/"), "key": key, "model": model, "provider": prov,
            "label": f"{prov}/{model}", "asked": asked}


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
    _state["errors"][e["label"]] = why


def to_openai(messages, provider=""):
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
                call = {"id": cid, "type": "function",
                        "function": {"name": fn["name"], "arguments": args if isinstance(args, str) else json.dumps(args)}}
                extra = c.get("extra_content")
                if provider == "gemini":
                    # Gemini 3 wants the "thought signature" it gave with a tool call echoed back. A call that came from another model
                    # (or an older step) has none: Google documents this placeholder for that case.
                    extra = extra or {"google": {"thought_signature": "skip_thought_signature_validator"}}
                if extra:
                    call["extra_content"] = extra
                calls.append(call)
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
        item = {"function": {"name": fn.get("name", ""), "arguments": args if isinstance(args, dict) else {}}}
        if c.get("extra_content"):
            item["extra_content"] = c["extra_content"]   # kept so it can be sent back (Gemini thought signature)
        calls.append(item)
    out = {"role": "assistant", "content": msg.get("content") or ""}
    if calls:
        out["tool_calls"] = calls
    return out


def _why(r):
    """A short, key-free reason from an error response."""
    try:
        j = r.json()
        msg = j.get("error", j) if isinstance(j, dict) else j
        msg = msg.get("message", msg) if isinstance(msg, dict) else msg
    except Exception:
        msg = getattr(r, "text", "")
    return re.sub(r"\s+", " ", str(msg))[:140]


def discover(e, avoid=()):
    """Ask the provider which models it has now and pick the best one from _PREFS. Returns a model id or None."""
    try:
        r = requests.get(e["base"] + "/models", timeout=20, headers={"Authorization": "Bearer " + e["key"]})
        if r.status_code >= 400:
            return None
        ids = [str(m.get("id", "")).replace("models/", "", 1) for m in r.json().get("data", [])]
    except (requests.RequestException, ValueError, AttributeError):
        return None
    ids = [i for i in ids if i and not _SKIP.search(i) and i not in avoid]
    if e["provider"] == "openrouter":
        ids = [i for i in ids if i.endswith(":free")]
    for rx in _PREFS.get(e["provider"], [r"."]):
        for i in sorted(ids):
            if re.search(rx, i, re.I):
                return i
    return None


def _try(e, messages, tools, timeout, _retry=True):
    body = {"model": e["model"], "messages": to_openai(messages, e["provider"]), "temperature": 0.2}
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
        _pause(e, min(max(wait, 5.0), 6 * 3600), "limit reached (429)")
        return None
    if code in (401, 403):
        _pause(e, 3600, f"key rejected ({code})")
        return None
    if code in (400, 404, 422):   # the model is gone, or does not take these tools
        why = _why(r)
        if re.search(r"pars|failed_generation|thought_signature|tool_use_failed", why, re.I):   # a bad answer from the model, not a bad model
            _pause(e, 20, f"bad answer ({code}: {why})")
            return None
        if _retry and (code == 404 or re.search(r"model|decommission|deprecat|not found|does not exist", why, re.I)):
            sib = {x["model"] for x in configs() if x["provider"] == e["provider"] and x["key"] == e["key"]}
            new = discover(e, avoid=sib)
            if new and new != e["model"]:
                _state["pick"][(e["provider"], e["key"][-8:], e["asked"])] = new
                print(f"  [Brain] {e['label']} is not available ({why}). Switching to {e['provider']}/{new}")
                return _try(_entry({"provider": e["provider"], "api_key": e["key"], "model": e["asked"], "api_base": e["base"]}),
                            messages, tools, timeout, _retry=False)
        _pause(e, 600, f"refused ({code}: {why})")
        return None
    if code >= 400:
        _pause(e, 30, f"HTTP {code}: {_why(r)}")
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
            _state["errors"].pop(e["label"], None)
            return msg
    return None


def status_line():
    cs = configs()
    if not cs:
        return "hosted brain: off (local model only)"
    return "hosted brain chain: " + " -> ".join(e["label"] + ("" if _ready(e) else " (paused)") for e in cs) + " -> local"


def soonest_wait():
    """Seconds until the first paused provider is usable again (0 when one is usable now, None when nothing is configured or only
    rejected keys remain)."""
    cs = configs()
    if not cs:
        return None
    now = time.time()
    waits = [max(0.0, _state["cool"].get(e["label"], 0.0) - now) for e in cs]
    return min(waits)


def problems():
    """One line with why each paused provider is paused."""
    return "; ".join(f"{k}: {v}" for k, v in _state["errors"].items()) or _state["last_error"] or "unknown"


def selftest():
    """python -m team.cloud_brain  ->  tests every provider in brain_api.json and prints exactly what each one answers."""
    cs = configs()
    if not cs:
        print("No providers found. Make brain_api.json next to avengers_core.py (see brain_api.example.json).")
        return 1
    ok = 0
    for e in cs:
        _state["cool"].clear()
        msg = chat_one(e)
        if msg is not None:
            ok += 1
            print(f"  OK    {e['label']}  ->  {msg['content'][:60]!r}")
        else:
            print(f"  FAIL  {e['label']}  ->  {_state['errors'].get(e['label']) or _state['last_error']}")
    print(f"{ok} of {len(cs)} providers work.")
    return 0 if ok else 2


def chat_one(e):
    return _try(e, [{"role": "user", "content": "Reply with the single word OK."}], None, 40)


if __name__ == "__main__":
    sys.exit(selftest())
