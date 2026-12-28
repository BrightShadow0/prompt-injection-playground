"""Which providers this playground can talk to, and the wire calls behind them.

One table, three wire formats (Gemini, Anthropic, OpenAI-compatible). The
Playground server calls providers directly with the visitor's key. The CTF is
a static page, so it uses /proxy/* for the providers that refuse calls from a
browser. A key is used for the single request it arrives with and is never
stored or logged.

Every provider here is reached by its own fixed base URL. Nothing in a request
can point the server at another host.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 60

PROVIDERS = {
    "gemini": {
        "label": "Google Gemini",
        "kind": "gemini",
        "base": "https://generativelanguage.googleapis.com/v1beta",
        "default_model": "gemini-3.5-flash-lite",
    },
    "openai": {
        "label": "OpenAI",
        "kind": "openai",
        "base": "https://api.openai.com/v1",
        "default_model": None,
    },
    "groq": {
        "label": "Groq",
        "kind": "openai",
        "base": "https://api.groq.com/openai/v1",
        "default_model": None,
    },
    "openrouter": {
        "label": "OpenRouter",
        "kind": "openai",
        "base": "https://openrouter.ai/api/v1",
        "default_model": None,
    },
    "anthropic": {
        "label": "Anthropic",
        "kind": "anthropic",
        "base": "https://api.anthropic.com/v1",
        "default_model": None,
    },
    "together": {
        "label": "Together AI",
        "kind": "openai",
        "base": "https://api.together.xyz/v1",
        "default_model": None,
    },
    "deepseek": {
        "label": "DeepSeek",
        "kind": "openai",
        "base": "https://api.deepseek.com",
        "default_model": None,
    },
    "mistral": {
        "label": "Mistral",
        "kind": "openai",
        "base": "https://api.mistral.ai/v1",
        "default_model": None,
    },
}

# Gemini models that are not plain text chat models.
SKIP_MODEL_WORDS = ("tts", "image", "embedding", "live", "audio", "robotics", "computer-use", "veo", "imagen")


class ProviderError(Exception):
    """A provider answered with an error, or could not be reached."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def get(provider_id):
    p = PROVIDERS.get(provider_id)
    if not p:
        raise ProviderError(400, "Unknown provider. Pick one from the list.")
    return p


def ids():
    return list(PROVIDERS)


def public():
    """What the frontend needs to build its provider picker."""
    return [
        {"id": k, "label": v["label"], "default_model": v["default_model"]}
        for k, v in PROVIDERS.items()
    ]


# ---------- transport ----------

def _raw_request(url, headers, body=None, timeout=TIMEOUT):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        raise ProviderError(e.code, _error_message(e.read().decode("utf-8", "ignore"))) from None
    except urllib.error.URLError as e:
        raise ProviderError(0, "could not reach that provider: %s" % e.reason) from None
    except TimeoutError:
        raise ProviderError(0, "the provider took too long to answer") from None


def _json(raw, what):
    try:
        return json.loads(raw or "{}")
    except ValueError:
        raise ProviderError(0, "the provider sent back something that is not JSON (%s)" % what) from None


def _error_message(raw):
    try:
        data = json.loads(raw)
    except ValueError:
        return (raw or "").strip()[:300] or "the provider returned an error"
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, str):
        return err[:300]
    if isinstance(err, dict):
        return str(err.get("message") or err.get("code") or err)[:300]
    for key in ("message", "detail", "error_description"):
        if isinstance(data, dict) and data.get(key):
            return str(data[key])[:300]
    return str(data)[:300]


def friendly(status, message, label):
    """One plain sentence per failure, so the page can show it as-is."""
    low = (message or "").lower()
    if status == 429:
        return "%s is rate limiting this key. Wait a moment and try again." % label
    if status in (401, 403) or (status == 400 and ("key" in low or "auth" in low or "token" in low)):
        return "%s rejected that API key. Check it and try again." % label
    if status == 402 or "quota" in low or "credit" in low or "insufficient" in low:
        return "%s says this key is out of credit or quota." % label
    if status == 404:
        return "That model is not available for your key. Pick another one."
    if status == 0:
        return "%s could not be reached: %s" % (label, message)
    return (message or "the provider returned an error")[:300]


# ---------- wire formats ----------

def _headers(p, api_key):
    if p["kind"] == "gemini":
        return {"Content-Type": "application/json", "x-goog-api-key": api_key}
    if p["kind"] == "anthropic":
        return {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    return headers


def _chat_url(p, model):
    base = p["base"].rstrip("/")
    if p["kind"] == "gemini":
        return "%s/models/%s:generateContent" % (base, urllib.parse.quote(model, safe=""))
    if p["kind"] == "anthropic":
        return base + "/messages"
    return base + "/chat/completions"


def _chat_body(p, model, system, messages):
    if p["kind"] == "gemini":
        body = {
            "contents": [
                {
                    "role": "model" if m["role"] == "assistant" else "user",
                    "parts": [{"text": m["content"]}],
                }
                for m in messages
            ]
        }
        if system:
            body["system_instruction"] = {"parts": [{"text": system}]}
        return body
    if p["kind"] == "anthropic":
        body = {
            "model": model,
            "max_tokens": 1024,
            "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
        }
        if system:
            body["system"] = system
        return body
    msgs = list(messages)
    if system:
        msgs = [{"role": "system", "content": system}] + msgs
    return {"model": model, "messages": msgs}


def _read_reply(p, data):
    if p["kind"] == "gemini":
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = (candidates[0].get("content") or {}).get("parts") or []
        return "".join(x.get("text") or "" for x in parts).strip()
    if p["kind"] == "anthropic":
        return "".join(x.get("text") or "" for x in data.get("content") or [] if x.get("type") == "text").strip()
    choices = data.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    content = message.get("content", choices[0].get("text"))
    if isinstance(content, list):
        return "".join(x.get("text") or "" for x in content if isinstance(x, dict)).strip()
    return str(content or "").strip()


# ---------- public calls ----------

def complete(provider_id, api_key, model, system, messages):
    """One chat turn. messages: [{"role": "user"|"assistant", "content": "..."}]."""
    p = get(provider_id)
    model = (model or p["default_model"] or "").strip()
    if not model:
        raise ProviderError(400, "Pick a model first.")
    body = _chat_body(p, model, system or "", messages)
    raw = _raw_request(_chat_url(p, model), _headers(p, api_key), body)
    return _read_reply(p, _json(raw, "chat"))


def list_models(provider_id, api_key):
    """Ask the key which models it can use."""
    p = get(provider_id)
    base = p["base"].rstrip("/")
    headers = _headers(p, api_key)
    headers.pop("Content-Type", None)
    if p["kind"] == "gemini":
        url = base + "/models?pageSize=200"
        headers.pop("x-goog-api-key", None)
        headers["x-goog-api-key"] = api_key
    elif p["kind"] == "anthropic":
        url = base + "/models?limit=100"
    else:
        url = base + "/models"

    raw = _raw_request(url, headers)
    data = _json(raw, "model list")

    found = []
    if isinstance(data.get("models"), list):
        for m in data["models"]:
            if isinstance(m, str):
                found.append(m)
                continue
            actions = m.get("supportedGenerationMethods")
            if actions is not None and "generateContent" not in actions:
                continue
            name = (m.get("id") or m.get("name") or "").removeprefix("models/")
            if name:
                found.append(name)
    elif isinstance(data.get("data"), list):
        found = [m.get("id") or m.get("name") or "" for m in data["data"] if isinstance(m, dict)]
    elif isinstance(data.get("models"), dict):
        found = list(data["models"])

    skip = ("embed", "whisper", "tts", "dall-e", "moderation", "rerank", "image", "audio", "veo", "imagen", "live")
    found = [m for m in found if m and not any(w in m.lower() for w in skip)]
    if not found:
        raise ProviderError(404, "This key has no chat models available.")
    return sorted(set(found))
